from datetime import date, datetime, timezone
from types import SimpleNamespace
import pytest

from backend.app.domain.schemas import (
    DownloadArea,
    DownloadJobStatus,
    SynchronizationRequest,
    SynchronizationState,
    SynchronizationStatus,
)
from backend.app.services.synchronization_service import (
    LatestAvailableDateProvider,
    SynchronizationError,
    SynchronizationService,
)


class FakeSyncRepository:
    def __init__(self, initial: SynchronizationState | None = None):
        self.states: dict[str, SynchronizationState] = {}
        if initial is not None:
            self.states[initial.sync_id] = initial
        self.marked_up_to_date = 0

    def get(self, sync_id: str):
        return self.states.get(sync_id)

    def mark_up_to_date(self, *, sync_id, request, latest_available_date, last_synced_date):
        self.marked_up_to_date += 1
        state = SynchronizationState(
            sync_id=sync_id,
            variable=request.variable,
            frequency=request.frequency,
            area=request.area,
            start_date=request.start_date,
            last_synced_date=last_synced_date,
            latest_available_date=latest_available_date,
            status=SynchronizationStatus.UP_TO_DATE,
            created_at=datetime.now(timezone.utc),
            updated_at=datetime.now(timezone.utc),
        )
        self.states[sync_id] = state
        return state

    def upsert_queued(self, *, sync_id, request, latest_available_date, job_start_date, job_end_date, job_id):
        state = SynchronizationState(
            sync_id=sync_id,
            variable=request.variable,
            frequency=request.frequency,
            area=request.area,
            start_date=request.start_date,
            last_synced_date=self.states[sync_id].last_synced_date if sync_id in self.states else None,
            latest_available_date=latest_available_date,
            job_start_date=job_start_date,
            job_end_date=job_end_date,
            job_id=job_id,
            status=SynchronizationStatus.QUEUED,
            created_at=datetime.now(timezone.utc),
            updated_at=datetime.now(timezone.utc),
        )
        self.states[sync_id] = state
        return state

    def mark_running(self, sync_id: str):
        self.states[sync_id] = self.states[sync_id].model_copy(update={"status": SynchronizationStatus.RUNNING})
        return self.states[sync_id]

    def mark_completed(self, *, sync_id: str, last_synced_date: date):
        self.states[sync_id] = self.states[sync_id].model_copy(
            update={"status": SynchronizationStatus.COMPLETED, "last_synced_date": last_synced_date}
        )
        return self.states[sync_id]

    def mark_failed(self, *, sync_id: str, error: str):
        self.states[sync_id] = self.states[sync_id].model_copy(
            update={"status": SynchronizationStatus.FAILED, "error": error}
        )
        return self.states[sync_id]


class FakeDownloadService:
    def __init__(self, job_outcome=None):
        self.created_requests = []
        self.ran_job_ids = []
        self.job_outcome = job_outcome

    def create_job(self, req):
        self.created_requests.append(req)
        return SimpleNamespace(job_id=f"job-{len(self.created_requests)}")

    def run_job(self, job_id):
        self.ran_job_ids.append(job_id)

    def get_job(self, job_id):
        return self.job_outcome


def _request(start: date, latest: date | None = None):
    return SynchronizationRequest(
        variable="2m_temperature",
        start_date=start,
        latest_available_date=latest,
        area=DownloadArea(north=11.0, west=106.0, south=10.5, east=107.0),
        frequency="hourly",
    )


def test_synchronize_rejects_latest_date_before_start_date():
    with pytest.raises(ValueError, match="greater than or equal to start_date"):
        _request(start=date(2026, 5, 10), latest=date(2026, 5, 5))

    provider = SimpleNamespace(latest_available_date=lambda: date(2026, 5, 5))
    service = SynchronizationService(
        download_service=FakeDownloadService(),
        repository=FakeSyncRepository(),
        latest_available_provider=provider,
    )
    with pytest.raises(SynchronizationError, match="earlier than the requested sync start date"):
        service.synchronize(_request(start=date(2026, 5, 10), latest=None))


def test_synchronize_caps_window_to_max_days_per_run_and_queues_job():
    downloads = FakeDownloadService()
    repo = FakeSyncRepository()
    service = SynchronizationService(
        download_service=downloads,
        repository=repo,
        latest_available_provider=LatestAvailableDateProvider(lag_days=5),
        max_days_per_run=7,
    )

    state = service.synchronize(_request(start=date(2026, 5, 1), latest=date(2026, 5, 20)))
    assert state.status == SynchronizationStatus.QUEUED
    assert state.job_id == "job-1"
    assert len(downloads.created_requests) == 1
    assert downloads.created_requests[0].start_date == date(2026, 5, 1)
    assert downloads.created_requests[0].end_date == date(2026, 5, 7)


def test_synchronize_marks_up_to_date_when_already_synced():
    req = _request(start=date(2026, 5, 1), latest=date(2026, 5, 10))
    downloads = FakeDownloadService()
    repo = FakeSyncRepository()
    service = SynchronizationService(
        download_service=downloads,
        repository=repo,
        latest_available_provider=LatestAvailableDateProvider(lag_days=5),
    )
    sync_id = service._sync_id(req)
    repo.states[sync_id] = SynchronizationState(
        sync_id=sync_id,
        variable=req.variable,
        frequency=req.frequency,
        area=req.area,
        start_date=req.start_date,
        last_synced_date=date(2026, 5, 10),
        latest_available_date=date(2026, 5, 10),
        status=SynchronizationStatus.COMPLETED,
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
    )

    state = service.synchronize(req)
    assert state.status == SynchronizationStatus.UP_TO_DATE
    assert repo.marked_up_to_date == 1
    assert downloads.created_requests == []


def test_run_synchronization_advances_only_on_complete_quality():
    req = _request(start=date(2026, 5, 1), latest=date(2026, 5, 3))

    # Case 1: complete quality -> advances last_synced_date
    downloads_ok = FakeDownloadService(
        job_outcome=SimpleNamespace(
            status=DownloadJobStatus.COMPLETED,
            end_date=date(2026, 5, 3),
            quality=SimpleNamespace(complete=True),
            error=None,
        )
    )
    repo_ok = FakeSyncRepository()
    service_ok = SynchronizationService(downloads_ok, repo_ok, LatestAvailableDateProvider(5))
    queued = service_ok.synchronize(req)
    done = service_ok.run_synchronization(queued.sync_id)
    assert done.status == SynchronizationStatus.COMPLETED
    assert done.last_synced_date == date(2026, 5, 3)

    # Case 2: incomplete quality -> fails and does NOT advance coverage
    downloads_warn = FakeDownloadService(
        job_outcome=SimpleNamespace(
            status=DownloadJobStatus.COMPLETED,
            end_date=date(2026, 5, 3),
            quality=SimpleNamespace(complete=False),
            error=None,
        )
    )
    repo_warn = FakeSyncRepository()
    service_warn = SynchronizationService(downloads_warn, repo_warn, LatestAvailableDateProvider(5))
    queued_warn = service_warn.synchronize(req)
    failed = service_warn.run_synchronization(queued_warn.sync_id)
    assert failed.status == SynchronizationStatus.FAILED
    assert failed.last_synced_date is None

    # Case 3: job failed -> sync failed with job error
    downloads_err = FakeDownloadService(
        job_outcome=SimpleNamespace(
            status=DownloadJobStatus.FAILED,
            end_date=date(2026, 5, 3),
            quality=None,
            error="CDS timeout",
        )
    )
    repo_err = FakeSyncRepository()
    service_err = SynchronizationService(downloads_err, repo_err, LatestAvailableDateProvider(5))
    queued_err = service_err.synchronize(req)
    errored = service_err.run_synchronization(queued_err.sync_id)
    assert errored.status == SynchronizationStatus.FAILED
    assert errored.error == "CDS timeout"
