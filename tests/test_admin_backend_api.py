from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import UTC, datetime, timedelta
import json
import sqlite3
import time
from unittest.mock import MagicMock
from urllib.error import URLError

import pytest
from fastapi.testclient import TestClient

from backend.app.api import auth as auth_api
from backend.app.core.config import get_settings
from backend.app.core.user_settings import get_settings_for_user
from backend.app.domain.live_refresh import MAX_ACTIVE_LIVE_SCHEDULES
from backend.app.domain.schemas import ClimatePoint, DownloadRequest, Location
from backend.app.main import create_app
from backend.app.providers.dependencies import _get_shared_open_meteo_cache
from backend.app.services import live_refresh_service
from backend.app.services.dependencies import _get_auth_repository, get_auth_service
from backend.app.storage.collection_repository import CollectionRepository
from backend.app.storage.job_repository import JobRepository


AUTH = "/api/v1/auth"
ADMIN = f"{AUTH}/admin"
LIVE = f"{ADMIN}/live-schedules"
PASSWORD = "fixture secure password"
START = datetime(2025, 1, 1, tzinfo=UTC)
POINT = Location(latitude=21.0, longitude=105.8)
VARIABLE = "2m_temperature"


def credentials(username, password=PASSWORD):
    return {"username": username, "password": password}


def bearer(response):
    assert response.status_code in {200, 201}, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def register(client, username):
    headers = bearer(client.post(f"{AUTH}/register", json=credentials(username)))
    return client.get(f"{AUTH}/me", headers=headers).json()["id"], headers


@pytest.fixture
def admin_api(tmp_path, monkeypatch):
    for name, value in {
        "AUTH_ENABLED": "true",
        "ADMIN_USERNAME": "fixture_admin",
        "ADMIN_PASSWORD": PASSWORD,
        "AUTH_DB_PATH": str(tmp_path / "auth.sqlite3"),
        "DATA_DIR": str(tmp_path / "data"),
        "CLIMATE_PROVIDER": "mock",
        "ERA5_SYNC_ENABLED": "false",
    }.items():
        monkeypatch.setenv(name, value)
    get_settings.cache_clear()
    try:
        with TestClient(create_app()) as client:
            admin = bearer(client.post(f"{AUTH}/login", json=credentials("fixture_admin")))
            yield client, admin, get_auth_service()._repository
    finally:
        _get_auth_repository.cache_clear()
        get_settings.cache_clear()


def seed_job(user_id, job_id, *, status, collection_id=None, source="open_meteo"):
    settings = get_settings_for_user(user_id)
    request = DownloadRequest(
        source=source, variable=VARIABLE, location=POINT, selected_place=POINT, place_name="Hà Nội", frequency="hourly",
        start_date=START.date(), end_date=START.date(), requested_start=START,
        requested_end=START + timedelta(hours=1),
    )
    jobs = JobRepository(settings.job_metadata_db_path)
    variables = [VARIABLE, "total_precipitation"]
    dataset = "running-dataset" if status == "running" else "test-dataset"
    job = jobs.create(job_id, request, dataset=dataset, retrieval_variables=variables)
    assert job.job_id == job_id
    completed_at = START + timedelta(seconds=30.5) if status in {"completed", "failed"} else None
    with closing(sqlite3.connect(settings.job_metadata_db_path)) as connection, connection:
        connection.execute(
            "UPDATE download_jobs SET created_at=?, updated_at=?, completed_at=?, status=?, error=? WHERE job_id=?",
            (START.isoformat(), (completed_at or START).isoformat(), completed_at.isoformat() if completed_at else None,
             status, "provider error" if status == "failed" else None, job_id),
        )
    if collection_id is None:
        return
    collections = CollectionRepository(settings.climate_data_db_path)
    collections.create(job, request, VARIABLE)
    with collections._connect() as connection:
        connection.execute("UPDATE collections SET id=?, status=?, summary=? WHERE job_id=?", (
            collection_id, "complete" if status == "completed" else status,
            '{"expected_count": 2, "available_count": 1, "coverage": 0.5, "imported_values": 1}', job_id,
        ))
        connection.execute("UPDATE collection_variables SET collection_id=? WHERE collection_id=?", (collection_id, job_id))
        connection.execute("INSERT INTO collection_quality_issues VALUES (?, 0, '{}')", (collection_id,))
        connection.execute("INSERT INTO collection_observations VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (
            collection_id, job.dataset, VARIABLE, POINT.latitude, POINT.longitude, START.isoformat(), "K", 299.0,
        ))


def test_admin_overview_users_and_live_schedule_fields(admin_api):
    client, admin, repository = admin_api
    user_id, _ = register(client, "weather_user")
    idle_id, _ = register(client, "idle_user")
    now = int(time.time())
    seed_job(user_id, "weather_job", collection_id="weather_collection", status="completed")
    settings = get_settings_for_user(user_id)
    (settings.data_dir / "extra.bin").write_bytes(b"abc")
    with repository._connect() as connection:
        connection.execute("UPDATE users SET last_active_at=? WHERE id=?", (now - 8 * 86400, idle_id))
        connection.execute("UPDATE auth_sessions SET expires_at=? WHERE user_id=?", (now, idle_id))
    repository.enable_live_schedule(user_id, "weather_collection", "Hà Nội", 3, now)
    repository.enable_live_schedule(user_id, "not_refreshed", "Hà Nội", 1, now)
    repository.record_live_refresh(user_id, "weather_collection", "Hà Nội", now, automatic=True)

    schedules = {item["collection_id"]: item for item in client.get(LIVE, headers=admin).json()["schedules"]}
    current = schedules["weather_collection"]
    assert current["enabled"] and current["user_is_active"]
    assert current["idle_seconds"] >= 0 and current["last_active_at"] <= now
    assert current["user_active_live_count"] == 2
    assert datetime.fromisoformat(current["next_refresh_at"]) == datetime.fromtimestamp((now // 3600) * 3600 + 3 * 3600, UTC)
    immediately = datetime.fromisoformat(schedules["not_refreshed"]["next_refresh_at"])
    assert now <= immediately.timestamp() <= time.time()

    users = {item["id"]: item for item in client.get(f"{AUTH}/users", headers=admin).json()["users"]}
    assert users[user_id]["live_active_count"] == 2
    assert users[user_id]["live_schedules_count"] == 2
    assert {user["username"] for user in users.values() if user["is_fixed_admin"]} == {"fixture_admin"}
    assert users[user_id]["active_sessions"] == 1
    assert users[user_id]["collections_count"] == users[user_id]["observations_count"] == 1
    assert users[user_id]["storage_bytes"] >= 3 + settings.climate_data_db_path.stat().st_size
    assert users[idle_id]["active_sessions"] == users[idle_id]["collections_count"] == users[idle_id]["storage_bytes"] == 0
    assert users[idle_id]["idle_seconds"] >= 8 * 86400
    assert users[idle_id]["last_active_at"] == now - 8 * 86400
    assert not get_settings_for_user(idle_id).data_dir.exists()

    overview = client.get(f"{ADMIN}/overview", headers=admin).json()
    assert overview["total_users"] == overview["active_users"] == overview["new_today"] == 3
    assert overview["disabled_users"] == 0 and overview["admin_users"] == 1
    assert overview["active_7d_users"] == overview["active_sessions"] == 2
    assert overview["total_collections"] == overview["total_observations"] == 1
    assert overview["total_storage_bytes"] >= users[user_id]["storage_bytes"]
    assert overview["recent_audit_logs"] == []
    scheduler = overview["scheduler_status"]
    assert scheduler["running"] and scheduler["interval_seconds"] == 60
    assert datetime.fromisoformat(scheduler["started_at"]) < datetime.fromisoformat(scheduler["next_run_at"])


def test_admin_shared_cache_stats_prune_and_clear(admin_api):
    client, admin, repository = admin_api
    _, member = register(client, "cache_member")
    path = get_settings().data_dir / "cache" / "shared_open_meteo.sqlite3"
    cache = _get_shared_open_meteo_cache(path)
    now = int(time.time())
    cutoff = START.date() + timedelta(days=1)
    for hours, age in [(0, 5000), (24, 3600), (25, 600)]:
        cache.write_range(
            "gfs", POINT, POINT, {VARIABLE: [ClimatePoint(time=START + timedelta(hours=hours), value=299)]},
            {VARIABLE: "K"}, historical_cutoff_date=cutoff, now=now - age,
        )
    metrics = {"cache_hits": 2, "gap_fills": 1, "cache_misses": 1, "http_calls": 3, "singleflight_deduped": 1}
    for event, count in metrics.items():
        for _ in range(count):
            cache.record_event(event)

    shared_cache = f"{ADMIN}/shared-cache"
    assert client.post(f"{shared_cache}/prune", headers=member).status_code == 403
    assert client.delete(shared_cache, headers=member).status_code == 403
    stats = client.get(f"{ADMIN}/overview", headers=admin).json()["shared_cache"]
    assert stats == {"total_rows": 3, "unique_grids": 1, "db_bytes": path.stat().st_size,
                     "historical_rows": 1, "live_rows": 2, **metrics}

    pruned = client.post(f"{shared_cache}/prune", headers=admin).json()
    assert pruned == {"deleted": 1, "stats": {**stats, "total_rows": 2, "live_rows": 1}}
    assert cache.lookup_grid("gfs", POINT) == POINT
    assert client.post(f"{shared_cache}/prune", headers=admin).json()["deleted"] == 0

    cleared = client.delete(shared_cache, headers=admin).json()
    assert cleared == {"deleted": 2, "stats": {
        **dict.fromkeys(stats, 0), "db_bytes": path.stat().st_size,
    }}
    assert cache.lookup_grid("gfs", POINT) is None
    assert client.get(f"{ADMIN}/overview", headers=admin).json()["shared_cache"] == cleared["stats"]
    logs = repository.list_audit_logs()
    assert [row["action"] for row in logs] == ["clear_shared_cache", "prune_shared_cache", "prune_shared_cache"]
    assert [json.loads(row["detail"])["deleted"] for row in logs] == [2, 0, 1]


@pytest.mark.parametrize("reachable", [True, False])
def test_admin_ping_services(admin_api, monkeypatch, reachable):
    client, admin, _ = admin_api
    _, member = register(client, "ping_member")
    monkeypatch.setenv("AI_API_KEY", "fixture-ai-secret" if reachable else " ")
    response = MagicMock()
    response.__enter__.return_value.status = 200
    probe = MagicMock(return_value=response, side_effect=None if reachable else URLError("offline"))
    monkeypatch.setattr(auth_api, "urlopen", probe)
    path = f"{ADMIN}/health/ping"
    assert client.post(path, headers=member).status_code == 403
    probe.assert_not_called()

    result = client.post(path, headers=admin)
    assert result.status_code == 200
    probe.assert_called_once_with(
        "https://api.open-meteo.com/v1/forecast?latitude=21.02&longitude=105.84&hourly=temperature_2m&forecast_days=1",
        timeout=5,
    )
    payload = result.json()
    assert payload["open_meteo"]["ok"] is reachable
    assert payload["era_ai"]["ok"] is payload["era_ai"]["configured"] is reachable
    for service in payload.values():
        assert service["latency_ms"] >= 0
        assert service["detail"]
    assert "fixture-ai-secret" not in result.text


def test_admin_cleanup_failed_collections_across_users(admin_api):
    client, admin, repository = admin_api
    first, member = register(client, "cleanup_first")
    second, _ = register(client, "cleanup_second")
    legacy, _ = register(client, "cleanup_legacy")
    seed_job(first, "failed_job", status="failed", collection_id="failed_snapshot")
    seed_job(legacy, "orphan", status="cancelled")
    seed_job(second, "interrupted_job", status="interrupted", collection_id="interrupted_snapshot")
    seed_job(first, "only_snapshot", status="failed", collection_id="only_snapshot")
    seed_job(first, "complete", status="completed", collection_id="complete")
    for status in ("running", "queued", "cancelling"):
        seed_job(first, status, status=status, collection_id=status,
                 source="mock" if status == "cancelling" else "open_meteo")
    with CollectionRepository(get_settings_for_user(first).climate_data_db_path)._connect() as connection:
        connection.execute("UPDATE collections SET status='interrupted' WHERE id='running'")
    with closing(sqlite3.connect(get_settings_for_user(first).job_metadata_db_path)) as connection, connection:
        connection.execute("DELETE FROM download_jobs WHERE job_id='only_snapshot'")
    repository.enable_live_schedule(first, "failed_snapshot", "Hà Nội", 1, int(time.time()))
    repository.enable_live_schedule(first, "complete", "Hà Nội", 1, int(time.time()))

    path = f"{ADMIN}/collections/cleanup-failed"
    assert client.delete(path, headers=member).status_code == 403
    assert client.get(f"{ADMIN}/collection-history", headers=admin).json()["cleanup_available"] is True
    result = client.delete(path, headers=admin)
    assert result.status_code == 200, result.text
    assert result.json() == {"deleted": 4}
    assert client.delete(path, headers=admin).json() == {"deleted": 0}

    payload = client.get(f"{ADMIN}/collection-history", headers=admin).json()
    assert payload["cleanup_available"] is False
    assert {row["job_id"] for row in payload["history"]} == {"running", "queued", "cancelling", "complete"}
    for user_id, collection_id in [(first, "failed_snapshot"), (first, "only_snapshot"),
                                   (second, "interrupted_snapshot")]:
        settings = get_settings_for_user(user_id)
        assert CollectionRepository(settings.climate_data_db_path, read_only=True).get(collection_id) is None
    assert [row["collection_id"] for row in repository.list_live_schedules(int(time.time()))] == ["complete"]
    logs = repository.list_audit_logs()
    assert [row["action"] for row in logs] == ["cleanup_failed_collections", "cleanup_failed_collections"]
    assert [json.loads(row["detail"])["deleted"] for row in logs] == [0, 4]


def test_admin_collection_history_joins_scoped_snapshots_and_preserves_orphan_jobs(admin_api):
    client, admin, repository = admin_api
    user_id, _ = register(client, "history_user")
    other_id, _ = register(client, "other_user")
    seed_job(user_id, "shared_job", collection_id="distinct_collection", status="failed")
    seed_job(user_id, "job_only", status="queued")
    seed_job(other_id, "shared_job", status="completed")
    repository.enable_live_schedule(user_id, "distinct_collection", "Hà Nội", 1, int(time.time()))
    rows = client.get(f"{ADMIN}/collection-history", params={"user_id": user_id}, headers=admin).json()["history"]
    assert len(rows) == 2
    by_job = {row["job_id"]: row for row in rows}
    assert by_job["shared_job"] == {
        "user_id": user_id, "username": "history_user", "job_id": "shared_job", "source": "open_meteo",
        "variable": VARIABLE, "start_date": "2025-01-01", "end_date": "2025-01-01", "frequency": "hourly",
        "status": "failed", "progress": 0, "created_at": START.isoformat(),
        "completed_at": (START + timedelta(seconds=30.5)).isoformat(),
        "updated_at": (START + timedelta(seconds=30.5)).isoformat(), "error": "provider error",
        "place_name": "Hà Nội", "latitude": POINT.latitude, "longitude": POINT.longitude,
        "dataset": "test-dataset", "variables": [VARIABLE, "total_precipitation"], "variables_count": 2,
        "collection_status": "failed", "expected_count": 2, "available_count": 1, "coverage": 0.5,
        "imported_values": 1, "quality_issues_count": 1, "duration_seconds": 30.5, "has_live_schedule": True,
    }
    orphan = by_job["job_only"]
    assert orphan["place_name"] is orphan["coverage"] is orphan["duration_seconds"] is None
    assert orphan["variables"] == [] and not orphan["has_live_schedule"]
    assert orphan["variables_count"] == orphan["imported_values"] == orphan["quality_issues_count"] == 0
    all_rows = client.get(f"{ADMIN}/collection-history", headers=admin).json()["history"]
    assert len(all_rows) == 3
    assert next(row for row in all_rows if row["user_id"] == other_id)["has_live_schedule"] is False


def test_admin_collection_history_totals_count_jobs_beyond_both_history_limits(admin_api):
    client, admin, _ = admin_api
    user_ids = []
    for index in range(6):
        user_id, _ = register(client, f"totals_user_{index}")
        user_ids.append(user_id)
        db_path = get_settings_for_user(user_id).job_metadata_db_path
        JobRepository(db_path)
        statuses = ["running", "failed", "cancelled", "queued"] + ["completed"] * 197
        with closing(sqlite3.connect(db_path)) as connection, connection:
            connection.executemany(
                """INSERT INTO download_jobs (
                       job_id, status, created_at, updated_at, variable, start_date, end_date,
                       north, west, south, east, frequency, progress
                   ) VALUES (?, ?, ?, ?, ?, '2025-01-01', '2025-01-01', 0, 0, 0, 0, 'hourly', 0)""",
                [
                    (f"job_{job_index}", status, (START + timedelta(minutes=job_index)).isoformat(),
                     START.isoformat(), VARIABLE)
                    for job_index, status in enumerate(statuses)
                ],
            )

    response = client.get(f"{ADMIN}/collection-history", headers=admin)
    assert response.status_code == 200
    payload = response.json()
    assert len(payload["history"]) == 1000
    assert payload["totals"] == {
        "total_jobs": 1206, "completed_jobs": 1182, "running_jobs": 6,
        "failed_jobs": 6, "cancelled_jobs": 6,
    }

    scoped = client.get(f"{ADMIN}/collection-history", params={"user_id": user_ids[0]}, headers=admin).json()
    assert len(scoped["history"]) == 200
    assert all(row["user_id"] == user_ids[0] for row in scoped["history"])
    assert scoped["totals"] == {
        "total_jobs": 201, "completed_jobs": 197, "running_jobs": 1,
        "failed_jobs": 1, "cancelled_jobs": 1,
    }


@pytest.mark.parametrize("action", ["revoke-sessions", "reset-password", "disable", "update-password"])
def test_admin_handoff_is_invalidated_by_account_security_changes(admin_api, action):
    client, admin, _ = admin_api
    username = "handoff_admin"
    created = client.post(f"{AUTH}/users", json={**credentials(username), "is_admin": True}, headers=admin)
    assert created.status_code == 201
    user_path = f"{AUTH}/users/{created.json()['id']}"
    target = bearer(client.post(f"{AUTH}/login", json=credentials(username)))
    issued = client.post(f"{ADMIN}/handoff", headers=target)
    assert issued.status_code == 200
    ticket = issued.json()["ticket"]

    if action == "revoke-sessions":
        assert client.post(f"{user_path}/revoke-sessions", headers=admin).json() == {"revoked": 1}
    elif action == "reset-password":
        reset = client.post(
            f"{user_path}/reset-password",
            json={"password": "a different secure password", "revoke_sessions": False},
            headers=admin,
        )
        assert reset.status_code == 200
        assert reset.json()["revoked"] == 0
        assert client.get(f"{AUTH}/me", headers=target).status_code == 200
    elif action == "disable":
        assert client.patch(user_path, json={"is_active": False}, headers=admin).status_code == 200
        assert client.patch(user_path, json={"is_active": True}, headers=admin).status_code == 200
    else:
        get_auth_service().set_admin_password(username, "a different secure password")

    assert client.post(f"{ADMIN}/handoff/redeem", json={"ticket": ticket}).status_code == 401


def test_admin_account_actions_and_audit(admin_api):
    client, admin, repository = admin_api
    _, user_headers = register(client, "regular_user")
    payload = {**credentials("Another_Admin"), "is_admin": True}
    assert client.post(f"{AUTH}/users", json=payload, headers=user_headers).status_code == 403
    for username in ("FIXTURE_ADMIN", "REGULAR_USER"):
        assert client.post(f"{AUTH}/users", json=credentials(username), headers=admin).status_code == 409
    created = client.post(f"{AUTH}/users", json=payload, headers=admin)
    assert created.status_code == 201
    target = created.json()
    user_id = target["id"]
    assert target["username"] == "another_admin" and target["is_admin"] is True
    assert repository.count_active_sessions(int(time.time()), user_id) == 0
    login = client.post(f"{AUTH}/login", json=credentials(target["username"]))
    assert login.json()["is_admin"] is True
    original_session = bearer(login)
    reset = f"{AUTH}/users/{user_id}/reset-password"
    new_password = "a different secure password"
    assert client.post(reset, json={"password": "short"}, headers=admin).status_code == 422
    assert client.post(reset, json={"password": new_password, "revoke_sessions": False}, headers=admin).json()["revoked"] == 0
    assert client.get(f"{AUTH}/me", headers=original_session).status_code == 200
    assert client.post(f"{AUTH}/login", json=credentials(target["username"])).status_code == 401
    next_session = bearer(client.post(f"{AUTH}/login", json=credentials(target["username"], new_password)))
    old_hash = repository.get_user_by_username(target["username"])["password_hash"]
    assert client.post(reset, json={"password": PASSWORD}, headers=admin).json()["revoked"] == 2
    now = int(time.time())
    assert not repository.create_session("stale-login", user_id, now, now + 60, verified_password_hash=old_hash)
    for session in (original_session, next_session):
        assert client.get(f"{AUTH}/me", headers=session).status_code == 401
    renewed = bearer(client.post(f"{AUTH}/login", json=credentials(target["username"])))
    revoke = f"{AUTH}/users/{user_id}/revoke-sessions"
    assert client.post(revoke, headers=admin).json() == {"revoked": 1}
    assert client.post(revoke, headers=admin).json() == {"revoked": 0}
    assert client.get(f"{AUTH}/me", headers=renewed).status_code == 401
    assert client.patch(f"{AUTH}/users/{user_id}", json={"is_admin": False}, headers=admin).status_code == 200
    assert client.delete(f"{AUTH}/users/{user_id}", headers=admin).status_code == 200
    assert client.post(revoke, headers=admin).status_code == 404
    assert client.post(reset, json={"password": PASSWORD}, headers=admin).status_code == 404

    assert client.get(f"{ADMIN}/audit-logs", headers=user_headers).status_code == 403
    logs = client.get(f"{ADMIN}/audit-logs", headers=admin).json()["logs"]
    assert [row["action"] for row in logs] == [
        "delete_user", "update_user", "revoke_sessions", "revoke_sessions", "reset_password", "reset_password", "create_user",
    ]
    assert all(row["actor_username"] == "fixture_admin" and row["target_id"] == str(user_id) for row in logs)
    assert all(PASSWORD not in row["detail"] and new_password not in row["detail"] for row in logs)
    limited = client.get(f"{ADMIN}/audit-logs", params={"limit": 1}, headers=admin).json()["logs"]
    assert [row["action"] for row in limited] == ["list_audit_logs"]
    for index in range(16):
        repository.record_audit_log(None, "system", "test_event", "test", str(index), now=int(time.time()) + 60)
    overview = client.get(f"{ADMIN}/overview", headers=admin).json()
    assert [row["target_id"] for row in overview["recent_audit_logs"]] == [str(index) for index in range(15, 0, -1)]


def test_admin_cancels_jobs_and_deletes_collection_in_target_account(admin_api):
    client, admin, repository = admin_api
    user_id, user_headers = register(client, "target_user")
    other_id, _ = register(client, "other_user")
    seed_job(user_id, "queued_job", collection_id="queued_job", status="queued")
    seed_job(user_id, "running_job", collection_id="running_job", status="running")
    seed_job(other_id, "queued_job", status="queued")
    cancel = f"{ADMIN}/jobs/{user_id}/queued_job/cancel"
    delete = f"{ADMIN}/collections/{user_id}/queued_job"
    assert client.post(cancel, headers=user_headers).status_code == 403
    assert client.delete(delete, headers=admin).status_code == 409
    assert client.post(f"{ADMIN}/jobs/{user_id}/missing/cancel", headers=admin).status_code == 404
    assert client.post(cancel, headers=admin).json()["status"] == "cancelled"
    assert client.post(f"{ADMIN}/jobs/{user_id}/running_job/cancel", headers=admin).json()["status"] == "cancelling"
    repository.enable_live_schedule(user_id, "queued_job", "Hà Nội", 1, int(time.time()))
    deleted = client.delete(delete, headers=admin)
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["job_id"] == "queued_job"
    assert client.delete(delete, headers=admin).status_code == 404
    settings = get_settings_for_user(user_id)
    assert CollectionRepository(settings.climate_data_db_path, read_only=True).get("queued_job") is None
    assert JobRepository(settings.job_metadata_db_path).get("queued_job") is None
    assert JobRepository(get_settings_for_user(other_id).job_metadata_db_path).get("queued_job").status == "queued"
    assert repository.list_live_schedules(int(time.time()), user_id=user_id) == []
    assert [row["action"] for row in repository.list_audit_logs()] == ["delete_collection", "cancel_job", "cancel_job"]


def test_admin_live_actions_and_cleanup(admin_api, monkeypatch):
    client, admin, repository = admin_api
    user_id, user_headers = register(client, "live_user")
    other_id, _ = register(client, "other_user")
    seed_job(user_id, "weather_job", collection_id="weather_collection", status="completed")
    seed_job(user_id, "unsupported_job", collection_id="unsupported", source="mock", status="completed")
    enable = f"{LIVE}/{user_id}/weather_collection/enable"
    refresh = f"{LIVE}/{user_id}/weather_collection/refresh"
    assert client.post(enable, json={}, headers=user_headers).status_code == 403
    assert client.post(f"{LIVE}/{user_id}/unsupported/enable", json={}, headers=admin).status_code == 422
    assert client.post(f"{LIVE}/{user_id}/missing/enable", json={}, headers=admin).status_code == 404
    assert client.post(enable, json={"interval_hours": 2}, headers=admin).status_code == 422
    for index in range(MAX_ACTIVE_LIVE_SCHEDULES):
        repository.enable_live_schedule(user_id, f"other-{index}", "Hà Nội", 1, int(time.time()))
    assert client.post(enable, json={}, headers=admin).status_code == 409
    assert client.post(f"{LIVE}/{user_id}/other-0/disable", headers=admin).status_code == 200
    assert client.post(enable, json={"interval_hours": 6}, headers=admin).json()["effective_interval_hours"] == 6
    monkeypatch.setattr(live_refresh_service, "latest_weather_hour", lambda: START + timedelta(hours=1))
    activity_before = next(row["last_active_at"] for row in repository.list_users() if row["id"] == user_id)
    assert client.post(refresh, headers=admin).json()["status"] == "up_to_date"
    assert next(row["last_active_at"] for row in repository.list_users() if row["id"] == user_id) == activity_before

    now = int(time.time())
    repository.enable_live_schedule(other_id, "other_schedule", "Hà Nội", 1, now)
    repository.update_live_schedule(user_id, "manual", "Hà Nội", False, 1, now)
    disabled = client.post(f"{LIVE}/disable-all", params={"user_id": user_id}, headers=admin)
    assert disabled.json() == {"disabled": MAX_ACTIVE_LIVE_SCHEDULES}
    assert repository.get_live_schedule(other_id, "other_schedule", now)["enabled"]
    assert client.post(f"{LIVE}/disable-all", headers=admin).json() == {"disabled": 1}
    assert client.delete(f"{LIVE}/cleanup", headers=admin).json() == {"deleted": 1}
    schedules = client.get(LIVE, headers=admin).json()["schedules"]
    assert len(schedules) == MAX_ACTIVE_LIVE_SCHEDULES + 2
    assert all(row["disabled_reason"] == "disabled_by_admin" and row["next_refresh_at"] is None for row in schedules)
    assert [row["action"] for row in repository.list_audit_logs()] == [
        "cleanup_live_schedules", "disable_all_live_schedules", "disable_all_live_schedules",
        "refresh_live_schedule", "enable_live_schedule", "disable_live_schedule",
    ]


def test_scheduler_health_records_last_tick_and_recovers_after_error(admin_api, monkeypatch):
    client, admin, repository = admin_api
    user_id, _ = register(client, "scheduler_user")
    now = int(time.time())
    for collection in ("failed", "healthy"):
        repository.enable_live_schedule(user_id, collection, "Hà Nội", 1, now)

    def refresh(_repository, _user_id, collection, *, automatic, now):
        assert automatic
        if collection == "failed":
            raise RuntimeError("weather service unavailable")
        return {"status": "updated"}

    monkeypatch.setattr(live_refresh_service, "refresh_collection", refresh)
    live_refresh_service.run_live_schedules(repository, now=now)
    health = client.get(f"{ADMIN}/overview", headers=admin).json()["scheduler_status"]
    assert health["last_tick_at"] == datetime.fromtimestamp(now, UTC).isoformat()
    assert health["last_refreshed_count"] == 1
    assert health["last_error"] == "weather service unavailable"
    repository.disable_all_live_schedules(now)
    live_refresh_service.run_live_schedules(repository, now=now + 1)
    health = live_refresh_service.get_scheduler_health()
    assert health["last_tick_at"] == datetime.fromtimestamp(now + 1, UTC).isoformat()
    assert health["last_refreshed_count"] == 0 and health["last_error"] is None


def test_era_policy_limits_regular_users_logs_outcomes_and_allows_admin_testing(admin_api):
    from backend.app.api.agent import get_agent
    from fastapi import HTTPException

    client, admin, repository = admin_api
    user_id, user = register(client, "era_user")
    _, other = register(client, "other_era_user")
    control = f"{ADMIN}/era-control"
    agent = MagicMock()
    agent.run.side_effect = [
        {"completed": False, "stop_reason": "timeout"},
        {"completed": True},
        HTTPException(502, "provider failure"),
        {"completed": True},
    ]
    client.app.dependency_overrides[get_agent] = lambda: agent

    def chat(headers):
        return client.post("/api/v1/agent/chat", headers=headers, json={"message": "Xin chào ERA"})

    assert client.get(control, headers=admin).json()["policy"] == {"enabled": True, "hourly_limit": 20}
    assert client.get(control).status_code == 401
    assert client.get(control, headers=user).status_code == 403
    assert client.put(control, headers=user, json={"enabled": True, "hourly_limit": 1}).status_code == 403
    for invalid in (-1, 501):
        assert client.put(control, headers=admin, json={"enabled": True, "hourly_limit": invalid}).status_code == 422

    for enabled in (False, True):
        policy = {"enabled": enabled, "hourly_limit": 1}
        assert client.put(control, headers=admin, json=policy).json()["policy"] == policy
        status = client.get("/api/v1/agent/status", headers=user).json()
        assert status["era_enabled"] is enabled and status["hourly_limit"] == 1
        if not enabled:
            response = chat(admin)
            assert response.status_code == 503
            assert response.json()["detail"] == "Trợ lý ERA đang được quản trị viên tạm tắt để bảo trì."
            agent.run.assert_not_called()

    assert chat(user).json()["stop_reason"] == "timeout"
    blocked = chat(user)
    assert blocked.status_code == 429
    assert blocked.json()["detail"] == "Bạn đã đạt giới hạn 1 câu hỏi ERA trong 1 giờ. Vui lòng thử lại sau."
    assert chat(other).status_code == 200
    assert chat(admin).status_code == 502
    assert chat(admin).status_code == 200
    assert agent.run.call_count == 4
    assert repository.count_user_era_requests_since(user_id, int(time.time()) - 3600) == 1
    summary = client.get(control, headers=admin).json()["summary"]
    assert (summary["total_24h"], summary["total_7d"], summary["error_count_24h"]) == (4, 4, 2)
    assert summary["avg_latency_ms_24h"] >= 0
    assert {row["username"]: (row["count_24h"], row["error_count_24h"]) for row in summary["by_user"]} == {
        "fixture_admin": (2, 1), "era_user": (1, 1), "other_era_user": (1, 0),
    }
    with closing(sqlite3.connect(get_settings().auth_db_path)) as db:
        assert db.execute("SELECT error FROM era_usage_logs WHERE ok = 0 ORDER BY id").fetchall() == [
            ("timeout",), ("HTTPException",),
        ]

    unlimited = {"enabled": True, "hourly_limit": 0}
    assert client.put(control, headers=admin, json=unlimited).json()["policy"] == unlimited
    agent.run.side_effect = None
    agent.run.return_value = {"completed": True}
    assert [chat(user).status_code for _ in range(2)] == [200, 200]
    audit = next(row for row in repository.list_audit_logs(10) if row["action"] == "update_era_policy")
    assert json.loads(audit["detail"]) == unlimited


def test_era_training_overrides_apply_in_chat_and_reset_to_defaults(admin_api, monkeypatch):
    from backend.app.ai.agent import INSTRUCTIONS
    from backend.app.ai.db_tools import GUIDES
    from backend.app.ai.responses_client import ResponsesClient

    client, admin, repository = admin_api
    control = f"{ADMIN}/era-control"
    legacy = {"enabled": True, "hourly_limit": 20}
    defaults = client.get(control, headers=admin).json()
    assert defaults["defaults"] == {"system_prompt": INSTRUCTIONS, "guides": GUIDES}
    assert defaults["policy"] == legacy

    for invalid in (
        {"system_prompt_override": "a" * 12001},
        {"guides_override": {"unknown": "a"}},
        {"guides_override": {"collect": "a" * 2001}},
    ):
        assert client.put(control, headers=admin, json={**legacy, **invalid}).status_code == 422

    prompt = "Trả lời câu hỏi bằng tiếng Việt."
    guide = "Mở trang Biểu đồ để xem dữ liệu đã lưu."
    saved = client.put(control, headers=admin, json={
        **legacy, "system_prompt_override": f"  {prompt}  ",
        "guides_override": {"charts": f"  {guide}  ", "collect": GUIDES["collect"], "quality": "  "},
    })
    assert saved.status_code == 200
    assert saved.json()["policy"]["system_prompt_override"] == prompt
    assert saved.json()["policy"]["guides_override"] == {"charts": guide}

    seen = []

    def respond(provider, **request):
        seen.append(request["instructions"])
        return {"output": [{
            "type": "function_call", "call_id": "guide", "name": "usage_guide", "arguments": '{"topic":"charts"}',
        }]}

    monkeypatch.setattr(ResponsesClient, "create", respond)

    def chat():
        response = client.post("/api/v1/agent/chat", headers=admin, json={"message": "Cách mở biểu đồ?"})
        assert response.status_code == 200
        return response.json()["answer"]

    assert chat() == guide
    assert seen[-1] == prompt

    restored = client.put(control, headers=admin, json={
        **legacy, "system_prompt_override": INSTRUCTIONS, "guides_override": {"charts": ""},
    })
    assert restored.json()["policy"] == legacy
    assert repository.get_effective_era_overrides()["system_prompt_override"] == ""
    assert repository.get_effective_era_overrides()["guides_override"] == {}
    assert chat() == GUIDES["charts"]
    assert seen[-1] == INSTRUCTIONS


def test_era_knowledge_card_lifecycle_and_chat_grounding(admin_api, monkeypatch):
    from backend.app.ai.project_knowledge import CARDS, search_project_knowledge
    from backend.app.ai.responses_client import ResponsesClient

    client, admin, repository = admin_api
    _, member = register(client, "knowledge_member")
    endpoint = f"{ADMIN}/era-knowledge"
    payload = {"title": "  Quy trình Zircon  ", "keywords": "zircon", "summary": "Mở mục quản lý Zircon."}
    assert client.get(endpoint).status_code == 401
    for method, path, kwargs in (
        ("GET", endpoint, {}), ("POST", endpoint, {"json": payload}),
        ("PUT", f"{endpoint}/architecture", {"json": payload}), ("DELETE", f"{endpoint}/architecture", {}),
    ):
        assert client.request(method, path, headers=member, **kwargs).status_code == 403
    assert client.post(endpoint, headers=admin, json={**payload, "summary": " "}).status_code == 422

    def cards():
        return client.get(endpoint, headers=admin).json()["cards"]

    builtin = cards()
    assert [card["id"] for card in builtin] == [card["id"] for card in CARDS]
    assert all(card["is_builtin"] and card["is_active"] and not card["customized"] for card in builtin)

    created = client.post(endpoint, headers=admin, json=payload)
    assert created.status_code == 201
    card = created.json()
    card_id = card["id"]
    assert card_id.startswith("custom_") and len(card_id) == 15
    assert card["title"] == "Quy trình Zircon" and card["references"] == []
    assert card["customized"] and not card["is_builtin"]
    assert cards()[0] == card

    ref = {"path": "Kiến thức quản trị · Quy trình Zircon", "line": 0}
    matches = search_project_knowledge("zircon", cards=repository.get_active_era_knowledge_cards())["data"]
    assert matches[0]["sources"] == [{**ref, "excerpt": payload["summary"]}]

    calls = iter([
        ("project_knowledge", {"query": "zircon"}),
        ("answer_question", {"category": "project", "answer": payload["summary"], "source_ids": [card_id]}),
    ])

    def respond(provider, **request):
        assert "PHẢI gọi project_knowledge" in request["instructions"]
        assert request["instructions"].endswith(card["title"])
        name, arguments = next(calls)
        return {"output": [{
            "type": "function_call", "call_id": name, "name": name, "arguments": json.dumps(arguments),
        }]}

    monkeypatch.setattr(ResponsesClient, "create", respond)
    chat = client.post("/api/v1/agent/chat", headers=member, json={"message": "Giải thích Zircon"})
    assert chat.status_code == 200
    answer = chat.json()
    assert answer["answer"] == payload["summary"] and answer["grounding"] == "project_sources"
    assert answer["evidence"][-1]["result"]["data"]["sources"][0]["references"] == [ref]

    custom_path = f"{endpoint}/{card_id}"
    updated = client.put(custom_path, headers=admin, json={**payload, "title": "Zircon cập nhật", "is_active": False})
    assert updated.status_code == 200
    assert updated.json()["title"] == "Zircon cập nhật" and not updated.json()["is_active"]
    assert search_project_knowledge("zircon", cards=repository.get_active_era_knowledge_cards())["data"] == []
    assert card_id not in {card["id"] for card in repository.get_active_era_knowledge_cards()}
    assert client.delete(custom_path, headers=admin).status_code == 200
    assert client.put(custom_path, headers=admin, json=payload).status_code == 404
    assert client.delete(custom_path, headers=admin).status_code == 404

    builtin_path = f"{endpoint}/{builtin[0]['id']}"
    assert client.delete(builtin_path, headers=admin).status_code == 404
    overridden = client.put(builtin_path, headers=admin, json={**payload, "is_active": False})
    assert overridden.status_code == 200
    assert overridden.json()["is_builtin"] and overridden.json()["customized"]
    assert overridden.json()["references"] == builtin[0]["references"]
    assert not overridden.json()["is_active"]
    assert client.delete(builtin_path, headers=admin).status_code == 200
    assert cards() == builtin
    assert {row["action"] for row in repository.list_audit_logs(30)} >= {
        "list_era_knowledge", "create_era_knowledge", "update_era_knowledge", "delete_or_reset_era_knowledge",
    }


def test_era_runtime_settings_are_applied_and_credentials_stay_private(admin_api, monkeypatch):
    import httpx

    from backend.app.ai.responses_client import ResponsesClient
    from backend.app.api import agent as agent_api

    client, admin, repository = admin_api
    _, member = register(client, "runtime_era_user")
    monkeypatch.setenv("AI_API_KEY", "fixture-environment-key")
    monkeypatch.setenv("AI_MODEL", "env-model")
    monkeypatch.setenv("AI_BASE_URL", "https://environment.example/v1")
    monkeypatch.setenv("AI_MAX_OUTPUT_TOKENS", "512")
    monkeypatch.setenv("AI_TIMEOUT_SECONDS", "95")
    monkeypatch.setenv("AI_REASONING_EFFORT", "medium")
    build_tools = MagicMock(side_effect=AssertionError("SQLite tools must stay disabled"))
    monkeypatch.setattr(agent_api, "build_database_tools", build_tools)
    control = f"{ADMIN}/era-control"
    secret = "sk-fixture-private-8Sdk"
    payload = {
        "enabled": True, "hourly_limit": 0, "provider_preset": "openrouter",
        "model": "openai/test-model", "reasoning_effort": "high", "api_key_override": secret,
        "allow_db_tools": False, "allow_ui_actions": False, "admin_note": "Hãy trả lời ngắn gọn.",
    }
    saved = client.put(control, headers=admin, json=payload)
    assert saved.status_code == 200 and secret not in saved.text
    policy = saved.json()["policy"]
    assert policy["has_api_key_override"] is True and policy["api_key_masked"] == "sk-...8Sdk"
    assert "api_key_override" not in policy
    assert saved.json()["effective"] == {
        "base_url": "https://openrouter.ai/api/v1", "model": "openai/test-model",
        "reasoning_effort": "high", "max_output_tokens": 1024, "timeout_seconds": 25,
        "configured": True, "key_source": "admin_override",
    }
    assert client.get(control, headers=admin).json()["policy"] == policy
    assert secret not in json.dumps(repository.list_audit_logs(10))
    assert repository.get_effective_era_overrides()["api_key_override"] == secret

    updated = client.put(control, headers=admin, json={**payload, "max_output_tokens": 4096, "timeout_seconds": 45})
    assert updated.status_code == 200
    assert updated.json()["effective"]["max_output_tokens"] == 4096
    assert updated.json()["effective"]["timeout_seconds"] == 45

    agent_status = client.get("/api/v1/agent/status", headers=member)
    assert secret not in agent_status.text
    status = agent_status.json()
    assert status["model"] == "openai/test-model" and status["api_key_masked"] == "sk-...8Sdk"
    assert status["allow_db_tools"] is status["allow_ui_actions"] is False
    assert "stored_climate_data" not in status["capabilities"]

    def respond(provider, **request):
        assert provider.settings.api_key.get_secret_value() == secret
        assert provider.settings.reasoning_effort == "high"
        assert provider.settings.max_output_tokens == 4096
        assert provider.settings.timeout_seconds == 45
        assert provider.provider_preset == "openrouter"
        assert request["instructions"].endswith(payload["admin_note"])
        assert {tool["name"] for tool in request["tools"]} == {"project_knowledge", "answer_question"}
        assert json.loads(request["input_items"][-1]["content"])["selected_collection_id"] is None
        return {"model": provider.settings.model, "output": [{
            "type": "function_call", "call_id": "call_1", "name": "answer_question",
            "arguments": '{"category":"general","answer":"Xin chào!","source_ids":[]}',
        }]}

    monkeypatch.setattr(ResponsesClient, "create", respond)
    chat = client.post("/api/v1/agent/chat", headers=member,
                       json={"message": "Xin chào ERA", "selected_collection_id": "private-collection"})
    assert chat.status_code == 200
    assert chat.json()["answer"] == "Xin chào!" and chat.json()["actions"] == []
    assert chat.json()["allow_ui_actions"] is False
    stored_data_chat = client.post("/api/v1/agent/chat", headers=member, json={"message": "Dữ liệu của tôi"})
    assert stored_data_chat.json()["request_count"] == 0
    assert "đã tắt truy vấn" in stored_data_chat.json()["answer"]
    build_tools.assert_not_called()

    probe = f"{control}/test"
    assert client.post(probe).status_code == 401
    assert client.post(probe, headers=member).status_code == 403
    requests = []

    def provider_models(request):
        requests.append(request)
        assert request.method == "GET" and request.url == "https://openrouter.ai/api/v1/models"
        assert request.headers["Authorization"] == f"Bearer {secret}"
        assert request.extensions["timeout"]["read"] == 5
        return httpx.Response(200 if len(requests) == 1 else 401, text=secret)

    http_client = httpx.Client
    monkeypatch.setattr(auth_api.httpx, "Client",
                        lambda **options: http_client(transport=httpx.MockTransport(provider_models), **options))
    for code in (200, 401):
        response = client.post(probe, headers=admin)
        assert response.status_code == 200 and secret not in response.text
        result = response.json()
        assert result["ok"] is (code == 200) and result["detail"].startswith(f"HTTP {code}")
        assert result["model"] == "openai/test-model" and isinstance(result["latency_ms"], int)

    legacy = {"enabled": True, "hourly_limit": 5}
    kept = client.put(control, headers=admin, json={**legacy, "api_key_override": None}).json()
    assert kept["policy"]["allow_db_tools"] is False and kept["has_api_key_override"] is True
    cleared = client.put(control, headers=admin, json={
        **legacy, "provider_preset": "default", "model": "", "reasoning_effort": "",
        "api_key_override": "", "clear_api_key": True,
    }).json()
    assert cleared["api_key_masked"] == "" and cleared["has_api_key_override"] is False
    assert cleared["effective"]["key_source"] == "environment"
    assert cleared["effective"]["model"] == "gpt-6-luna"
    assert cleared["effective"]["reasoning_effort"] == "low"
    assert cleared["effective"]["base_url"] == "https://modelapi.vn/v1"
    assert repository.get_effective_era_overrides()["api_key_override"] == ""
    monkeypatch.setenv("AI_API_KEY", "")
    missing_key = client.post(probe, headers=admin).json()
    assert missing_key["ok"] is False and "API Key" in missing_key["detail"]
    assert len(requests) == 2

    for invalid in ({"base_url": "http://plain.example/v1"}, {"admin_note": "x" * 501},
                    {"reasoning_effort": "maximum"}, {"provider_preset": "unknown"},
                    {"max_output_tokens": 255}, {"max_output_tokens": 4097}):
        response = client.put(control, headers=admin, json={**legacy, "api_key_override": secret, **invalid})
        assert response.status_code == 422 and secret not in response.text


def test_gemini_transport_preserves_tool_continuation():
    import httpx

    from backend.app.ai.config import AISettings, PROVIDER_BASE_URLS
    from backend.app.ai.responses_client import ResponsesClient

    requests = []
    call = {"id": "call_1", "type": "function", "function": {"name": "project_knowledge", "arguments": "{}"},
            "extra_content": {"google": {"thought_signature": "signature"}}}

    def provider(request):
        assert request.url == PROVIDER_BASE_URLS["gemini"] + "/chat/completions"
        requests.append(json.loads(request.content))
        return httpx.Response(200, json={
            "model": "gemini-2.5-flash", "choices": [{"message": {"role": "assistant", "tool_calls": [call]}}],
            "usage": {"prompt_tokens": 9, "completion_tokens": 3, "total_tokens": 12},
        })

    settings = AISettings(base_url=PROVIDER_BASE_URLS["gemini"], model="gemini-2.5-flash",
                          api_key="fixture-key", reasoning_effort="medium")
    client = ResponsesClient(settings, transport=httpx.MockTransport(provider), provider_preset="gemini")
    tools = [{"type": "function", "name": "project_knowledge", "description": "Search",
              "parameters": {"type": "object"}}]
    items = [{"role": "user", "content": "Xin chào"}]
    first = client.create(input_items=items, tools=tools, tool_choice="required", instructions="Instructions")
    assert first["output"][1] == {
        "type": "function_call", "call_id": "call_1", "name": "project_knowledge", "arguments": "{}",
    }
    assert first["usage"]["input_tokens"] == 9
    client.create(input_items=items + first["output"] + [
        {"type": "function_call_output", "call_id": "call_1", "output": "source"},
    ], tools=tools, tool_choice="required", instructions="Instructions")
    assert requests[0]["reasoning_effort"] == "medium"
    assert requests[1]["messages"][-2:] == [
        {"role": "assistant", "tool_calls": [call]},
        {"role": "tool", "tool_call_id": "call_1", "content": "source"},
    ]


def test_era_quota_reserves_a_single_slot_under_concurrent_writes(admin_api):
    client, _, repository = admin_api
    user_id, _ = register(client, "concurrent_user")
    now = int(time.time())

    def reserve(_):
        return repository.reserve_era_request(user_id, "concurrent_user", hourly_limit=1, now=now)

    with ThreadPoolExecutor(max_workers=4) as pool:
        slots = [slot for slot in pool.map(reserve, range(4)) if slot is not None]
    assert len(slots) == 1
    assert repository.get_era_usage_summary(now)["total_24h"] == 0
    repository.finish_era_request(slots[0], latency_ms=90, ok=True, error=None)
    repository.record_era_usage(user_id, "concurrent_user", latency_ms=30, ok=False, now=now - 86400)
    repository.record_era_usage(None, "Guest", latency_ms=120, ok=True, now=now - 7 * 86400)
    repository.record_era_usage(None, "Guest", latency_ms=120, ok=True, now=now - 7 * 86400 - 1)
    summary = repository.get_era_usage_summary(now)
    assert (summary["total_24h"], summary["total_7d"], summary["avg_latency_ms_24h"]) == (2, 3, 60)
    assert summary["error_count_24h"] == 1
    assert reserve(None) is None
    assert repository.reserve_era_request(user_id, "concurrent_user", hourly_limit=1, now=now + 3601) is not None


def test_system_announcement_public_read_admin_write_and_safe_fallback(admin_api, monkeypatch):
    from backend.app.api import routes

    client, admin, repository = admin_api
    _, user = register(client, "broadcast_user")
    public = "/api/v1/system/announcement"
    update = f"{ADMIN}/announcement"
    default = {"enabled": False, "level": "info", "message": ""}
    assert client.get(public).json() == default
    payload = {"enabled": True, "level": "maintenance", "message": "Bảo trì lúc 22:00"}
    assert client.put(update, json=payload).status_code == 401
    assert client.put(update, headers=user, json=payload).status_code == 403
    assert client.put(update, headers=admin, json={**payload, "level": "invalid"}).status_code == 422
    updated = client.put(update, headers=admin, json=payload)
    assert updated.status_code == 200
    assert updated.json() == {**payload, "updated_at": updated.json()["updated_at"]}
    assert isinstance(updated.json()["updated_at"], int)
    assert client.get(public).json() == updated.json()
    assert client.get(public, headers=user).json() == updated.json()
    assert json.loads(repository.get_system_setting("system_announcement")) == updated.json()
    audit = next(row for row in repository.list_audit_logs(10) if row["action"] == "update_system_announcement")
    assert json.loads(audit["detail"]) == payload
    assert client.put(update, headers=admin, json={**payload, "enabled": False}).status_code == 200
    assert client.get(public).json()["enabled"] is False

    monkeypatch.setattr(routes, "get_auth_service", MagicMock(side_effect=sqlite3.OperationalError("unavailable")))
    assert client.get(public).json() == default
    monkeypatch.setenv("AUTH_ENABLED", "false")
    get_settings.cache_clear()
    assert client.get(public).json() == default
    status = client.get("/api/v1/agent/status").json()
    assert status["era_enabled"] is True and status["hourly_limit"] == 20


def test_admin_notification_lifecycle_and_audit(admin_api):
    client, admin, repository = admin_api
    _, user = register(client, "notification_reader")
    endpoint = f"{ADMIN}/notifications"
    public = "/api/v1/system/notifications"
    payload = {"title": " Bảo trì ", "message": " Hệ thống sẽ cập nhật lúc 22:00. ",
               "level": "maintenance", "category": "announcement", "pinned": True}
    assert client.get(endpoint).status_code == 401
    assert client.get(endpoint, headers=user).status_code == 403
    assert client.post(endpoint, headers=user, json=payload).status_code == 403
    for invalid in ({"title": " "}, {"message": ""}, {"level": "urgent"}, {"category": "unknown"}):
        assert client.post(endpoint, headers=admin, json={**payload, **invalid}).status_code == 422

    response = client.post(endpoint, headers=admin, json=payload)
    assert response.status_code == 201
    created = response.json()
    assert created == {
        **payload, "title": "Bảo trì", "message": "Hệ thống sẽ cập nhật lúc 22:00.",
        "id": created["id"], "created_at": created["created_at"], "author_username": "fixture_admin",
        "is_active": True,
    }
    assert isinstance(created["created_at"], int)
    assert client.get(endpoint, headers=admin).json() == {"notifications": [{**created, "read_count": 0}]}
    assert client.get(public).json() == {"notifications": [created], "unread_count": 1}

    item = f"{endpoint}/{created['id']}"
    assert client.patch(item, headers=user, json={"is_active": False}).status_code == 403
    assert client.delete(item, headers=user).status_code == 403
    hidden = client.patch(item, headers=admin, json={"is_active": False, "pinned": False})
    assert hidden.status_code == 200
    assert hidden.json() == {**created, "is_active": False, "pinned": False}
    assert client.get(public).json() == {"notifications": [], "unread_count": 0}
    assert client.get(endpoint, headers=admin).json() == {"notifications": [{**hidden.json(), "read_count": 0}]}
    assert client.patch(item, headers=admin, json={"is_active": True}).json()["is_active"] is True
    assert client.delete(item, headers=admin).json() == {"status": "deleted"}
    assert client.delete(item, headers=admin).status_code == 404
    assert client.patch(item, headers=admin, json={"pinned": True}).status_code == 404
    assert client.get(endpoint, headers=admin).json() == {"notifications": []}

    logs = [row for row in repository.list_audit_logs(10) if row["target_type"] == "system_notification"]
    assert [row["action"] for row in logs] == [
        "delete_notification", "update_notification", "update_notification", "create_notification",
    ]
    assert {row["target_id"] for row in logs} == {str(created["id"])}
    assert {row["actor_username"] for row in logs} == {"fixture_admin"}
    assert json.loads(logs[2]["detail"]) == {"is_active": False, "pinned": False}


def test_notification_reads_are_per_user_idempotent_and_cascade(admin_api):
    client, admin, repository = admin_api
    user_id, user = register(client, "notification_reader")
    _, other = register(client, "other_reader")
    public = "/api/v1/system/notifications"
    mark = f"{public}/read"
    first = repository.create_notification(title="Đầu tiên", message="Nội dung", pinned=True, now=100)
    second = repository.create_notification(title="Thứ hai", message="Nội dung", category="changelog", now=200)
    third = repository.create_notification(title="Thứ ba", message="Nội dung", now=200)
    hidden = repository.create_notification(title="Đã ẩn", message="Nội dung", now=300)
    repository.update_notification(hidden["id"], is_active=False)

    guest = client.get(public).json()
    assert guest == {"notifications": [first, third, second], "unread_count": 2}
    assert client.post(mark, json={}).status_code == 401
    assert client.get(public, headers={"Authorization": "Bearer wrong-token"}).status_code == 401
    feed = client.get(public, headers=user)
    assert feed.headers["Cache-Control"] == "private, no-store"
    assert feed.json() == {
        "notifications": [{**notice, "is_read": False} for notice in guest["notifications"]], "unread_count": 3,
    }
    selection = {"notification_ids": [first["id"], first["id"], hidden["id"], 999]}
    assert client.post(mark, headers=user, json={"notification_ids": [2**63]}).status_code == 422
    assert client.post(mark, headers=user, json={"notification_ids": []}).json() == {"marked": 0}
    assert client.post(mark, headers=user, json=selection).json() == {"marked": 1}
    assert client.post(mark, headers=user, json=selection).json() == {"marked": 0}
    updated = client.get(public, headers=user).json()
    assert updated["unread_count"] == 2
    assert [row["is_read"] for row in updated["notifications"]] == [True, False, False]
    assert client.get(public, headers=other).json()["unread_count"] == 3
    assert client.post(mark, headers=user, json={}).json() == {"marked": 2}
    assert client.post(mark, headers=user, json={"notification_ids": None}).json() == {"marked": 0}
    assert client.get(public, headers=user).json()["unread_count"] == 0
    assert client.get(public).json() == guest
    assert client.post(mark, headers=other, json={"notification_ids": [first["id"]]}).json() == {"marked": 1}

    def read_counts():
        return {row["id"]: row["read_count"] for row in client.get(
            f"{ADMIN}/notifications", headers=admin,
        ).json()["notifications"]}

    assert read_counts() == {first["id"]: 2, second["id"]: 1, third["id"]: 1, hidden["id"]: 0}
    assert client.delete(f"{ADMIN}/notifications/{first['id']}", headers=admin).status_code == 200
    assert client.delete(f"{AUTH}/users/{user_id}", headers=admin).status_code == 200
    assert read_counts() == {second["id"]: 0, third["id"]: 0, hidden["id"]: 0}
    with repository._connect() as connection:
        assert connection.execute("SELECT COUNT(*) FROM notification_reads").fetchone()[0] == 0


def test_notification_badge_counts_active_items_beyond_the_feed_limit(admin_api):
    client, admin, repository = admin_api
    for index in range(52):
        repository.create_notification(title=f"Thông báo {index}", message="Nội dung", now=index)
    endpoint = "/api/v1/system/notifications"
    feed = client.get(endpoint, headers=admin).json()
    assert len(repository.list_notifications()) == len(feed["notifications"]) == 50
    assert feed["unread_count"] == client.get(endpoint).json()["unread_count"] == 52
    assert len(client.get(f"{ADMIN}/notifications", headers=admin).json()["notifications"]) == 52
    assert client.post(f"{endpoint}/read", headers=admin, json={}).json() == {"marked": 52}
    assert client.get(endpoint, headers=admin).json()["unread_count"] == 0
