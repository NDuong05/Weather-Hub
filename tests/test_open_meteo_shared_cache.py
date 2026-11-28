"""Cross-account Open-Meteo reuse with real collections and fake HTTP responses."""
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from io import BytesIO
import json
from pathlib import Path
from threading import Barrier
from time import time
from urllib.parse import parse_qs, urlsplit

from fastapi.testclient import TestClient
import pytest

from backend.app.core.config import get_settings
from backend.app.core.user_settings import get_settings_for_user
from backend.app.domain import recent_weather
from backend.app.domain.recent_weather import VIETNAM_TIME, historical_date_bounds
from backend.app.domain.schemas import ClimatePoint, DownloadArtifact, DownloadRequest, Location
from backend.app.domain.sources import OPEN_METEO_DATASET
from backend.app.domain.time_utils import hourly_timestamps, to_utc_naive
from backend.app.main import create_app
from backend.app.providers import open_meteo
from backend.app.providers.dependencies import _get_shared_open_meteo_cache, get_provider_for_source
from backend.app.services import download_job_service, live_refresh_service
from backend.app.services.collection_service import CollectionService
from backend.app.services.dependencies import get_download_job_service_for_user
from backend.app.services.stored_climate_service import StoredClimateService
from backend.app.storage import shared_open_meteo_cache
from backend.app.storage.auth_repository import AuthRepository
from backend.app.storage.climate_repository import ClimateRepository
from backend.app.storage.collection_repository import consolidate_open_meteo_collections, current_collection, stamp
from backend.app.storage.job_repository import JobRepository


HANOI = Location(latitude=21.02776, longitude=105.83416)
GRID = Location(latitude=21.0, longitude=105.75)
VARIABLE = "2m_temperature"


@pytest.fixture
def base_settings(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AUTH_ENABLED", "true")
    monkeypatch.setenv("CLIMATE_PROVIDER", "open_meteo")
    get_settings.cache_clear()
    try:
        yield get_settings()
    finally:
        get_settings.cache_clear()


@pytest.fixture
def http_calls(monkeypatch):
    calls = []

    def urlopen(url, *, timeout):
        assert timeout == 30
        target = urlsplit(url)
        params = parse_qs(target.query)
        start, end = (date.fromisoformat(params[key][0]) for key in ("start_date", "end_date"))
        calls.append((target.netloc, start, end))
        hours = hourly_timestamps(datetime.combine(start, datetime.min.time()),
                                  datetime.combine(end, datetime.max.time()))
        hourly = {"time": [hour.isoformat(timespec="minutes") for hour in hours]}
        units = {"time": "iso8601"}
        for i, (field, unit, _) in enumerate(open_meteo.FIELDS.values()):
            hourly[field] = [hour.day + hour.hour / 24 + i for hour in hours]
            units[field] = unit
        payload = dict(**GRID.model_dump(), hourly=hourly, hourly_units=units)
        return BytesIO(json.dumps(payload).encode())

    monkeypatch.setattr(open_meteo, "urlopen", urlopen)
    return calls


@pytest.fixture
def month_start():
    _, latest = historical_date_bounds()
    return (latest.replace(day=1) - timedelta(days=1)).replace(day=1)


def collect(user_id, start_date, end_date, **kwargs):
    service = get_download_job_service_for_user(user_id)
    request = DownloadRequest(source="open_meteo", variable=VARIABLE, location=HANOI,
                              place_name="Hà Nội", start_date=start_date, end_date=end_date, **kwargs)
    job = service.create_job(request)
    service.run_job(job.job_id)
    finished = service.get_job(job.job_id)
    assert finished.status == "completed", finished
    assert finished.quality.status == "passed", finished.quality
    return service.collections.get(job.collection_id)


def collection_data(user_id, entry, **kwargs):
    settings = get_settings_for_user(user_id)
    repository = ClimateRepository(settings.climate_data_db_path, read_only=True)
    return CollectionService(StoredClimateService(repository, settings)).query(entry["id"], **kwargs)["data"]


def test_full_cache_hit_across_users(base_settings, http_calls, month_start):
    day4, day10 = (month_start.replace(day=day) for day in (4, 10))
    first = collect(1, month_start, day10)
    assert len(http_calls) == 1
    second = collect(2, day4, day10)
    assert len(http_calls) == 1
    data = collection_data(2, second)
    assert len(data) == 7 * 24
    assert data == collection_data(1, first)[3 * 24:]
    assert collection_data(2, second, variable="10m_u_component_of_wind") == (
        collection_data(1, first, variable="10m_u_component_of_wind")[3 * 24:]
    )
    artifact = Path(second["artifacts"][0]["path"])
    assert artifact.is_relative_to(get_settings_for_user(2).data_dir)
    assert json.loads(artifact.read_text(encoding="utf-8"))["cached"] is True
    assert (base_settings.data_dir / "cache" / "shared_open_meteo.sqlite3").is_file()
    cache = _get_shared_open_meteo_cache(base_settings.data_dir / "cache" / "shared_open_meteo.sqlite3")
    assert cache.metrics() == {
        "cache_hits": 1, "gap_fills": 0, "cache_misses": 1,
        "http_calls": 1, "singleflight_deduped": 0,
    }


@pytest.mark.parametrize("request_start, seeded_start, missing", [
    (4, 1, [(11, 12)]),
    (1, 4, [(1, 3), (11, 12)]),
])
def test_gap_filling_across_users(base_settings, http_calls, month_start, request_start, seeded_start, missing):
    first = collect(1, month_start.replace(day=seeded_start), month_start.replace(day=10))
    http_calls.clear()
    second = collect(2, month_start.replace(day=request_start), month_start.replace(day=12))
    archive_host = urlsplit(open_meteo.FORECAST_URL).netloc
    assert http_calls == [(archive_host, month_start.replace(day=a), month_start.replace(day=b)) for a, b in missing]
    data = collection_data(2, second)
    assert len(data) == (13 - request_start) * 24
    assert data[(4 - request_start) * 24:(11 - request_start) * 24] == collection_data(1, first)[(4 - seeded_start) * 24:]
    cache = _get_shared_open_meteo_cache(base_settings.data_dir / "cache" / "shared_open_meteo.sqlite3")
    assert cache.metrics() == {
        "cache_hits": 0, "gap_fills": 1, "cache_misses": 1,
        "http_calls": 1 + len(missing), "singleflight_deduped": 0,
    }


def test_seven_day_collection_after_vietnam_0700_merges_archive_and_live(base_settings, http_calls, monkeypatch):
    end = datetime(2026, 11, 28, 10, tzinfo=VIETNAM_TIME)
    start = (end - timedelta(days=6)).replace(hour=0)
    lower, cutoff = map(to_utc_naive, (start, end))
    archive_host = urlsplit(open_meteo.FORECAST_URL).netloc
    live_host = urlsplit(open_meteo.LIVE_FORECAST_URL).netloc

    class FrozenDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return end.astimezone(tz)

    monkeypatch.setattr(open_meteo, "datetime", FrozenDateTime)
    monkeypatch.setattr(recent_weather, "datetime", FrozenDateTime)
    seeded_day = lower.date() + timedelta(days=2)
    collect(1, seeded_day, seeded_day)
    http_calls.clear()

    def collect_preset(user_id):
        return collect(user_id, lower.date(), cutoff.date(), requested_start=start, requested_end=end,
                       request_timezone="UTC+7")

    entry = collect_preset(2)
    assert http_calls == [
        (archive_host, lower.date(), seeded_day - timedelta(days=1)),
        (archive_host, seeded_day + timedelta(days=1), cutoff.date() - timedelta(days=1)),
        (live_host, cutoff.date(), cutoff.date()),
    ]
    hours = hourly_timestamps(lower, cutoff)
    payload = json.loads(Path(entry["artifacts"][0]["path"]).read_text(encoding="utf-8"))
    assert payload["hourly"]["time"] == [hour.isoformat(timespec="minutes") for hour in hours]
    data = collection_data(2, entry)
    assert [point["value"] for point in data] == pytest.approx(
        [hour.day + hour.hour / 24 for hour in hours],
    )

    http_calls.clear()
    assert collection_data(3, collect_preset(3)) == data
    assert http_calls == []


def test_today_cache_expires_after_thirty_minutes(base_settings, http_calls, monkeypatch):
    end = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
    start = end.replace(hour=0)
    now = int(end.timestamp())
    monkeypatch.setattr(shared_open_meteo_cache, "time", lambda: now)
    providers = [get_provider_for_source("open_meteo", user_id=user_id) for user_id in (1, 2)]

    def fetch(provider):
        return provider._fetch(HANOI, start.date(), end.date(), live_interval=(start, end))

    first = fetch(providers[0])
    assert len(http_calls) == 1
    now += 1800
    hit = fetch(providers[1])
    assert len(http_calls) == 1
    assert hit[0]["cached"] is True
    assert hit[1:] == first[1:]
    now += 1
    refreshed = fetch(providers[1])
    assert len(http_calls) == 2
    assert refreshed[1:] == first[1:]


def test_concurrent_requests_share_one_http_call(base_settings, http_calls, month_start):
    providers = [get_provider_for_source("open_meteo", user_id=user_id) for user_id in (1, 2, 3, 4)]
    ready = Barrier(len(providers), timeout=10)
    end = month_start.replace(day=3)

    def download(provider):
        ready.wait()
        provider.download_point(VARIABLE, HANOI, month_start, end, "hourly")
        return provider.get_timeseries(VARIABLE, HANOI.latitude, HANOI.longitude,
                                       datetime.combine(month_start, datetime.min.time()),
                                       datetime.combine(end, datetime.max.time())).data

    with ThreadPoolExecutor(max_workers=len(providers)) as executor:
        results = list(executor.map(download, providers, timeout=30))
    assert len(http_calls) == 1
    assert len(results[0]) == 3 * 24
    assert results == [results[0]] * len(providers)
    metrics = providers[0]._shared_cache.metrics()
    assert metrics["http_calls"] == metrics["cache_misses"] == 1
    assert metrics["singleflight_deduped"] + metrics["cache_hits"] == len(providers) - 1


def test_live_schedules_share_fresh_observations(base_settings, http_calls, monkeypatch):
    latest = datetime.now(VIETNAM_TIME).replace(hour=10, minute=0, second=0, microsecond=0)
    previous = latest - timedelta(hours=1)
    monkeypatch.setattr(download_job_service, "latest_weather_hour", lambda: latest)
    monkeypatch.setattr(live_refresh_service, "latest_weather_hour", lambda: latest)
    day = to_utc_naive(previous).date()
    now = int(latest.timestamp())
    schedules = AuthRepository(base_settings.data_dir / "cache" / "auth.sqlite3")
    users = [schedules.create_user(f"fixture_{index}", "unused-hash", now) for index in (1, 2)]
    entries = [collect(user, day, day, requested_start=previous, requested_end=previous,
                       request_timezone="UTC+7") for user in users]
    for user, entry in zip(users, entries):
        schedules.enable_live_schedule(user, entry["id"], "Hà Nội", 1, now)
    http_calls.clear()

    for user, entry in zip(users, entries):
        result = live_refresh_service.refresh_collection(schedules, user, entry["id"], automatic=True, now=now)
        assert result["status"] == "updated"
        assert result["added_hours"] == 1
    assert http_calls == [(urlsplit(open_meteo.LIVE_FORECAST_URL).netloc, day, day)]
    first, second = [collection_data(user, entry) for user, entry in zip(users, entries)]
    assert first == second
    assert len(second) == 2


@pytest.fixture
def merge_account(base_settings, tmp_path, monkeypatch):
    password = 'collection fixture password'
    monkeypatch.setenv('AUTH_DB_PATH', str(tmp_path / 'auth.sqlite3'))
    monkeypatch.setenv('ADMIN_USERNAME', 'merge_admin')
    monkeypatch.setenv('ADMIN_PASSWORD', password)
    get_settings.cache_clear()
    with TestClient(create_app()) as client:
        registration = client.post('/api/v1/auth/register', json={'username': 'merge_user', 'password': password})
        assert registration.status_code == 201
        headers = {'Authorization': f"Bearer {registration.json()['access_token']}"}
        user_id = client.get('/api/v1/auth/me', headers=headers).json()['id']
        admin_login = client.post('/api/v1/auth/login', json={'username': 'merge_admin', 'password': password})
        assert admin_login.status_code == 200
        admin = {'Authorization': f"Bearer {admin_login.json()['access_token']}"}
        yield client, headers, user_id, admin


def merge_request(start, end, *, point=HANOI, place='Hà Nội'):
    return DownloadRequest(
        source='open_meteo', variable=VARIABLE, location=point, place_name=place,
        selected_place=point if place else None, requested_start=start, requested_end=end,
        start_date=to_utc_naive(start).date(), end_date=to_utc_naive(end).date(),
        request_timezone='UTC+7',
    )


def submit_merge_request(client, headers, request):
    response = client.post('/api/v1/downloads', headers=headers, json=request.model_dump(mode='json'))
    assert response.status_code == 202, response.text
    return response.json()


def only_collection(client, headers):
    entry, = client.get('/api/v1/collections', headers=headers).json()['collections']
    assert entry['status'] == 'complete'
    assert entry['summary']['missing_count'] == 0
    return entry


def freeze_merge_weather(monkeypatch, latest=None):
    latest = latest or datetime(2026, 11, 28, 10, tzinfo=VIETNAM_TIME)

    class FrozenDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return latest.astimezone(tz)

    monkeypatch.setattr(open_meteo, 'datetime', FrozenDateTime)
    monkeypatch.setattr(recent_weather, 'datetime', FrozenDateTime)
    return latest


def test_subset_merges_without_losing_job_history(merge_account, http_calls, monkeypatch):
    client, headers, user_id, admin = merge_account
    end = freeze_merge_weather(monkeypatch)
    start = (end - timedelta(days=6)).replace(hour=0)
    subset = end.replace(hour=0)
    first = submit_merge_request(client, headers, merge_request(start, end))
    original = only_collection(client, headers)
    service = get_download_job_service_for_user(user_id)
    second = service.create_job(merge_request(subset, end))
    assert second.merged and second.collection_id == first['collection_id']
    assert only_collection(client, headers)['id'] == first['collection_id']
    assert service.collections.get(second.job_id)['status'] == 'queued'
    assert client.delete(f"/api/v1/collections/{original['id']}", headers=headers).status_code == 409
    service.run_job(second.job_id)

    entry = only_collection(client, headers)
    assert entry['id'] == first['collection_id']
    assert entry['created_at'] >= original['created_at']
    assert entry['metadata']['collected_intervals'] == [[stamp(start), stamp(end)]]
    assert entry['metadata']['requested_start'] == start.isoformat()
    assert entry['metadata']['requested_end'] == end.isoformat()
    assert entry['summary']['available_count'] == entry['summary']['expected_count'] == 155
    assert service.collections.get(second.job_id) is None
    jobs = client.get('/api/v1/jobs', headers=headers).json()['jobs']
    second_job, first_job = jobs
    assert second_job['job_id'] == second.job_id and second_job['merged']
    assert first_job['job_id'] == first['job_id'] and not first_job['merged']
    assert second_job['collection_id'] == first_job['collection_id'] == entry['id']
    assert second_job['requested_start'] == subset.isoformat()
    history = client.get(f'/api/v1/auth/admin/collection-history?user_id={user_id}', headers=admin).json()['history']
    assert {row['job_id'] for row in history} == {first['job_id'], second.job_id}
    assert all(row['dataset'] == OPEN_METEO_DATASET and row['available_count'] == 155 for row in history)


def test_adjacent_ranges_coalesce_across_midnight(merge_account, http_calls, monkeypatch):
    client, headers, _, _ = merge_account
    freeze_merge_weather(monkeypatch)
    def hour(day, hour=0):
        return datetime(2026, 11, day, hour, tzinfo=VIETNAM_TIME)

    first = submit_merge_request(client, headers, merge_request(hour(1), hour(5, 23)))
    second = submit_merge_request(client, headers, merge_request(hour(6), hour(10, 23)))
    entry = only_collection(client, headers)
    assert second['merged'] and second['collection_id'] == first['collection_id'] == entry['id']
    assert entry['metadata']['collected_intervals'] == [[stamp(hour(1)), stamp(hour(10, 23))]]
    assert entry['summary']['available_count'] == entry['summary']['expected_count'] == 240


def test_disjoint_ranges_and_live_refresh(merge_account, http_calls, monkeypatch):
    client, headers, user_id, _ = merge_account
    october = [datetime(2026, 10, day, hour, tzinfo=VIETNAM_TIME) for day, hour in [(1, 0), (2, 23)]]
    november = [datetime(2026, 11, day, hour, tzinfo=VIETNAM_TIME) for day, hour in [(25, 0), (26, 23)]]
    freeze_merge_weather(monkeypatch, november[1])
    for interval in (october, november):
        submit_merge_request(client, headers, merge_request(*interval))
    entry = only_collection(client, headers)
    expected = [list(map(stamp, interval)) for interval in (october, november)]
    assert entry['metadata']['collected_intervals'] == expected
    assert entry['summary']['available_count'] == entry['summary']['expected_count'] == 96
    for start, end in (october, november):
        assert len(collection_data(user_id, entry, start=start.isoformat(), end=end.isoformat())) == 48

    latest = november[1] + timedelta(hours=3)
    monkeypatch.setattr(live_refresh_service, 'latest_weather_hour', lambda: latest)
    provider = get_provider_for_source('open_meteo', user_id=user_id)
    fetches = []

    def fetch(location, first, last, cutoff, *, dataset):
        fetches.append((first, last))
        assert location == HANOI and cutoff == latest and dataset == OPEN_METEO_DATASET
        yield GRID, {VARIABLE: [ClimatePoint(time=hour, value=300) for hour in hourly_timestamps(first, last)]}

    monkeypatch.setattr(provider, 'fetch_refresh', fetch)
    repository = get_download_job_service_for_user(user_id).collections
    # An incomplete earlier interval must not move the refresh search back to October.
    assert repository.missing_refresh_hours(dict(entry, status='partial'), latest) == hourly_timestamps(
        november[1] + timedelta(hours=1), latest,
    )
    refreshed = client.post(f"/api/v1/collections/{entry['id']}/refresh", headers=headers)
    assert refreshed.status_code == 200 and refreshed.json()['added_hours'] == 3, refreshed.text
    assert fetches == [(to_utc_naive(november[1] + timedelta(hours=1)), to_utc_naive(latest))]
    entry = only_collection(client, headers)
    expected[-1][1] = stamp(latest)
    assert entry['metadata']['collected_intervals'] == expected
    assert entry['summary']['available_count'] == entry['summary']['expected_count'] == 99


def test_same_grid_upgrades_manual_place_and_preserves_job_locations(merge_account, http_calls, monkeypatch):
    client, headers, user_id, admin = merge_account
    freeze_merge_weather(monkeypatch)
    start = datetime(2026, 11, 1, tzinfo=VIETNAM_TIME)
    first = submit_merge_request(client, headers, merge_request(start, start, point=GRID, place=None))
    assert only_collection(client, headers)['metadata']['place_name'] == 'Tọa độ nhập tay'
    second = submit_merge_request(client, headers, merge_request(start, start))
    metadata = only_collection(client, headers)['metadata']
    assert metadata['place_name'] == 'Hà Nội'
    assert metadata['location'] == metadata['selected_place'] == HANOI.model_dump()
    manual = submit_merge_request(client, headers, merge_request(start, start, point=GRID, place=None))
    assert manual['merged'] and manual['collection_id'] == first['collection_id']
    assert only_collection(client, headers)['metadata']['location'] == HANOI.model_dump()

    history = client.get(f'/api/v1/auth/admin/collection-history?user_id={user_id}', headers=admin).json()['history']
    by_id = {job['job_id']: job for job in history}
    assert by_id[second['job_id']]['place_name'] == 'Hà Nội'
    assert by_id[second['job_id']]['latitude'] == HANOI.latitude
    for raw_job in (first, manual):
        job = by_id[raw_job['job_id']]
        assert job['place_name'] == 'Tọa độ nhập tay'
        assert job['latitude'] == GRID.latitude and job['longitude'] == GRID.longitude


def test_delete_merged_collection_removes_all_jobs_and_issues(merge_account, http_calls, monkeypatch):
    client, headers, user_id, _ = merge_account
    freeze_merge_weather(monkeypatch)
    start = datetime(2026, 11, 1, tzinfo=VIETNAM_TIME)
    first, second = [submit_merge_request(client, headers, merge_request(start, start)) for _ in range(2)]
    settings = get_settings_for_user(user_id)
    jobs = JobRepository(settings.job_metadata_db_path)
    repository = get_download_job_service_for_user(user_id).collections
    assert repository.cleanup_candidates(settings.job_metadata_db_path) == []
    for job in (first, second):
        jobs.add_quality_issues(job['job_id'], [{'code': 'fixture'}])
    assert client.delete(f"/api/v1/collections/{first['collection_id']}", headers=headers).status_code == 200
    assert client.get('/api/v1/jobs', headers=headers).json()['jobs'] == []
    assert client.get('/api/v1/collections', headers=headers).json()['collections'] == []
    assert all(jobs.quality_issues(job['job_id'])['total'] == 0 for job in (first, second))


@pytest.mark.parametrize('status', ['cancelled', 'failed'])
def test_unfinished_updates_leave_existing_collection_intact(merge_account, http_calls, monkeypatch, status):
    client, headers, user_id, _ = merge_account
    freeze_merge_weather(monkeypatch)
    start = datetime(2026, 11, 1, tzinfo=VIETNAM_TIME)
    submit_merge_request(client, headers, merge_request(start, start))
    original = only_collection(client, headers)
    service = get_download_job_service_for_user(user_id)
    queued = service.create_job(merge_request(start, start + timedelta(hours=1)))
    assert queued.merged
    provider = get_provider_for_source('open_meteo', user_id=user_id)
    download = provider.download_point

    def download_then_stop(**kwargs):
        artifact = download(**kwargs)
        if status == 'failed':
            raise ValueError('fixture import failure')
        service.cancel_job(queued.job_id)
        return artifact

    monkeypatch.setattr(provider, 'download_point', download_then_stop)
    service.run_job(queued.job_id)
    finished = service.get_job(queued.job_id)
    assert finished.status == status and not finished.merged
    assert finished.collection_id == queued.job_id
    assert service.collections.get(original['id']) == original


def test_startup_consolidation_keeps_scheduled_survivor(merge_account, tmp_path):
    _, headers, user_id, admin = merge_account
    settings = get_settings_for_user(user_id)
    jobs = JobRepository(settings.job_metadata_db_path)
    repository = get_download_job_service_for_user(user_id).collections
    schedules = AuthRepository(get_settings().auth_db_path)
    now = int(time())
    start = datetime(2026, 11, 1, tzinfo=VIETNAM_TIME)
    for cid, label, value in [('oldest', 'Original', 291), ('scheduled', 'Scheduled', 292), ('newest', 'Newest', 293)]:
        request = merge_request(start, start, place=label)
        job = jobs.create(cid, request, dataset=OPEN_METEO_DATASET, retrieval_variables=[VARIABLE])
        repository.create(job, request, VARIABLE)
        repository.running(cid)
        token = current_collection.set((cid, OPEN_METEO_DATASET))
        try:
            repository.save(dataset=OPEN_METEO_DATASET, variable=VARIABLE, unit='K', requested_location=HANOI,
                            grid_location=GRID, points=[ClimatePoint(time=start, value=value)])
        finally:
            current_collection.reset(token)
        repository.finish(cid, [], None)
        jobs.mark_completed(cid, DownloadArtifact(file_path=tmp_path / cid, storage_path=cid,
                                                  dataset=OPEN_METEO_DATASET, variable=VARIABLE))
    schedules.update_live_schedule(user_id, 'oldest', 'Original', False, 1, now)
    schedules.enable_live_schedule(user_id, 'scheduled', 'Scheduled', 3, now)
    schedules.record_live_refresh(user_id, 'scheduled', 'Scheduled', now, automatic=False)
    assert len(repository.list()) == 3

    with TestClient(create_app()) as restarted:
        entry = only_collection(restarted, headers)
        assert entry['id'] == 'scheduled' and entry['metadata']['place_name'] == 'Newest'
        assert collection_data(user_id, entry)[0]['value'] == pytest.approx(19.85)
        state, = schedules.list_live_schedules(now)
        assert state['collection_id'] == 'scheduled' and state['enabled']
        assert state['place_name'] == 'Newest' and state['requested_interval_hours'] == 3
        assert state['last_refreshed_at'] == datetime.fromtimestamp(now, UTC).isoformat()
        history = restarted.get(f'/api/v1/auth/admin/collection-history?user_id={user_id}', headers=admin).json()['history']
        assert all(row['has_live_schedule'] for row in history)
    assert jobs.get('oldest').merged and jobs.get('oldest').collection_id == 'scheduled'
    assert jobs.get('newest').merged and jobs.get('newest').collection_id == 'scheduled'
    assert consolidate_open_meteo_collections(repository, jobs, auth_repo=schedules, user_id=user_id) == 0
