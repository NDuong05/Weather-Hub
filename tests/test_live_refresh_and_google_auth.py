from datetime import datetime, timezone
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr
import pytest

from backend.app.api import auth as auth_api
from backend.app.api import google_auth
from backend.app.core.config import Settings, get_settings
from backend.app.domain.schemas import ClimatePoint, Location
from backend.app.services import live_refresh_service
from backend.app.services.auth_service import InvalidSessionError
from backend.app.services.dependencies import get_auth_service


def _open_meteo_entry(status="complete", requested_end="2026-05-01T02:00:00+00:00"):
    return {
        "id": "col-om-1",
        "status": status,
        "grids": [{"latitude": 10.8, "longitude": 106.7}],
        "variables": [{"variable": "2m_temperature"}],
        "metadata": {
            "source": "open_meteo",
            "dataset": "open_meteo_gfs",
            "place_name": "HCMC",
            "location": {"latitude": 10.8, "longitude": 106.7},
            "requested_start_utc": "2026-05-01T00:00:00Z",
            "requested_end": requested_end,
        },
    }


def test_require_open_meteo_validation():
    missing_repo = SimpleNamespace(get=lambda cid: None)
    with pytest.raises(LookupError):
        live_refresh_service.require_open_meteo(missing_repo, "c1")

    era5_repo = SimpleNamespace(get=lambda cid: {"metadata": {"source": "era5"}})
    with pytest.raises(ValueError, match="Open-Meteo"):
        live_refresh_service.require_open_meteo(era5_repo, "c1")

    ok_entry = _open_meteo_entry()
    ok_repo = SimpleNamespace(get=lambda cid: ok_entry)
    assert live_refresh_service.require_open_meteo(ok_repo, "col-om-1") == ok_entry


def test_refresh_collection_not_due_running_up_to_date_and_updated(monkeypatch):
    entry = _open_meteo_entry()
    applied = []

    class FakeCollectionRepo:
        def __init__(self, path, read_only=False):
            self.read_only = read_only

        def get(self, cid):
            return entry

        def missing_refresh_hours(self, ent, latest):
            return [datetime(2026, 5, 1, 3, 0)]

        def apply_live_refresh(self, cid, latest, observations):
            applied.append((cid, observations))
            return "2026-05-01T03:00:00+00:00", len(observations)

    class FakeSchedules:
        def __init__(self):
            self.recorded = []

        def get_live_schedule(self, user_id, cid, checked_at):
            return {"enabled": True, "interval_minutes": 60, "last_refreshed_at": checked_at - 10}

        def record_live_refresh(self, user_id, cid, place_name, refreshed_at, *, automatic=False):
            self.recorded.append((user_id, cid, automatic))

    class FakeProvider:
        def fetch_refresh(self, location, start, end, latest, *, dataset):
            yield Location(latitude=10.8, longitude=106.7), {
                "2m_temperature": [ClimatePoint(time=datetime(2026, 5, 1, 3, 0), value=29.5)]
            }

    monkeypatch.setattr(live_refresh_service, "get_settings_for_user", lambda uid: SimpleNamespace(climate_data_db_path=":memory:"))
    monkeypatch.setattr(live_refresh_service, "CollectionRepository", FakeCollectionRepo)
    monkeypatch.setattr(live_refresh_service, "get_provider_for_source", lambda src, user_id=None: FakeProvider())

    schedules = FakeSchedules()

    # 1. Automatic refresh not yet due
    monkeypatch.setattr(live_refresh_service, "refresh_due", lambda row, now: False)
    res_not_due = live_refresh_service.refresh_collection(schedules, 1, "col-om-1", automatic=True, now=1700000000)
    assert res_not_due["status"] == "not_due"
    assert schedules.recorded == []

    # 2. Running collection is rejected
    entry["status"] = "running"
    with pytest.raises(ValueError, match="kết thúc"):
        live_refresh_service.refresh_collection(schedules, 1, "col-om-1", automatic=False, now=1700000000)

    # 3. Complete and already up to date
    entry["status"] = "complete"
    monkeypatch.setattr(live_refresh_service, "latest_weather_hour", lambda: datetime(2026, 5, 1, 2, 0, tzinfo=timezone.utc))
    res_ok = live_refresh_service.refresh_collection(schedules, 1, "col-om-1", automatic=False, now=1700000000)
    assert res_ok["status"] == "up_to_date"
    assert res_ok["added_hours"] == 0

    # 4. Missing hour fetched and written
    monkeypatch.setattr(live_refresh_service, "latest_weather_hour", lambda: datetime(2026, 5, 1, 3, 0, tzinfo=timezone.utc))
    res_updated = live_refresh_service.refresh_collection(schedules, 1, "col-om-1", automatic=False, now=1700000000)
    assert res_updated["status"] == "updated"
    assert res_updated["added_hours"] == 1
    assert len(applied) == 1
    assert len(schedules.recorded) == 1


def test_run_live_schedules_deletes_orphan_schedule_and_updates_health(monkeypatch):
    deleted = []

    class FakeSchedules:
        def list_live_schedules(self, checked_at, active_only=True):
            return [
                {"user_id": 1, "collection_id": "ok-col"},
                {"user_id": 2, "collection_id": "gone-col"},
            ]

        def delete_live_schedule(self, user_id, cid):
            deleted.append((user_id, cid))

    def fake_refresh(schedules, user_id, cid, *, automatic=False, now=None):
        if cid == "gone-col":
            raise LookupError("Collection removed")
        return {"status": "updated"}

    monkeypatch.setattr(live_refresh_service, "refresh_due", lambda row, now: True)
    monkeypatch.setattr(live_refresh_service, "refresh_collection", fake_refresh)

    live_refresh_service.run_live_schedules(FakeSchedules(), now=1700001000)
    assert deleted == [(2, "gone-col")]
    health = live_refresh_service.get_scheduler_health()
    assert health["last_refreshed_count"] == 1
    assert health["last_error"] == "Collection removed"


def _make_google_client(settings_obj, auth_service_obj):
    app = FastAPI()
    app.include_router(auth_api.router)
    app.dependency_overrides[get_settings] = lambda: settings_obj
    app.dependency_overrides[get_auth_service] = lambda: auth_service_obj
    return TestClient(app)


def _google_enabled_settings():
    return SimpleNamespace(
        auth_enabled=True,
        google_client_id="client-id-123",
        google_client_secret=SecretStr("secret-xyz"),
        google_redirect_uri="https://weather.example/api/v1/auth/google/callback",
        google_app_url="https://weather.example",
    )


def test_google_auth_returns_404_when_unconfigured():
    disabled = SimpleNamespace(auth_enabled=True, google_client_id="", google_client_secret=None)
    client = _make_google_client(disabled, SimpleNamespace())
    resp = client.get("/api/v1/auth/google/start?challenge=" + "a" * 64, follow_redirects=False)
    assert resp.status_code == 404


def test_google_start_validates_challenge_and_sets_state_cookie():
    client = _make_google_client(_google_enabled_settings(), SimpleNamespace())

    bad = client.get("/api/v1/auth/google/start?challenge=short", follow_redirects=False)
    assert bad.status_code == 400

    challenge = "a" * 64
    ok = client.get(f"/api/v1/auth/google/start?challenge={challenge}", follow_redirects=False)
    assert ok.status_code == 303
    assert ok.headers["cache-control"] == "no-store"
    assert ok.headers["location"].startswith("https://accounts.google.com/o/oauth2/v2/auth?")
    cookie_header = ok.headers.get("set-cookie", "")
    assert "weatherhub_google_state=" in cookie_header
    assert "HttpOnly" in cookie_header


def test_google_callback_state_mismatch_and_success(monkeypatch):
    class FakeGoogleSvc:
        def issue_google_login_ticket(self, **kwargs):
            assert kwargs["subject"] == "sub-123"
            assert kwargs["display_name"] == "Nguyễn Dương"
            return "T" * 43

    client = _make_google_client(_google_enabled_settings(), FakeGoogleSvc())
    challenge = "b" * 64

    # Mismatched state -> error redirect
    client.cookies.set("weatherhub_google_state", f"expected-state.{challenge}")
    bad = client.get("/api/v1/auth/google/callback?code=abc&state=wrong-state", follow_redirects=False)
    assert bad.status_code == 303
    assert parse_qs(urlsplit(bad.headers["location"]).query) == {"google_error": ["1"]}

    # Matching state -> issues ticket and redirects cleanly
    monkeypatch.setattr(
        google_auth,
        "_google_identity",
        lambda settings, code, nonce: google_auth.GoogleIdentity(
            subject="sub-123",
            email="duong@example.com",
            display_name="Nguyễn Dương",
            avatar_url="https://lh3.googleusercontent.com/a/avatar",
        ),
    )
    client.cookies.set("weatherhub_google_state", f"good-state.{challenge}")
    ok = client.get("/api/v1/auth/google/callback?code=abc&state=good-state", follow_redirects=False)
    assert ok.status_code == 303
    assert parse_qs(urlsplit(ok.headers["location"]).query) == {"google_ticket": ["T" * 43]}


def test_google_redeem_success_and_expired():
    class FakeAuthService:
        def redeem_google_ticket(self, ticket, verifier):
            if ticket.startswith("Z"):
                raise InvalidSessionError
            return {
                "access_token": "tok-1",
                "token_type": "bearer",
                "username": "google_user1",
                "expires_at": 4102444800,
                "is_admin": False,
            }

    client = _make_google_client(_google_enabled_settings(), FakeAuthService())
    valid_verifier = "f" * 64

    ok = client.post("/api/v1/auth/google/redeem", json={"ticket": "A" * 43, "verifier": valid_verifier})
    assert ok.status_code == 200
    assert ok.json()["username"] == "google_user1"

    expired = client.post("/api/v1/auth/google/redeem", json={"ticket": "Z" * 43, "verifier": valid_verifier})
    assert expired.status_code == 401

    invalid_shape = client.post("/api/v1/auth/google/redeem", json={"ticket": "too-short", "verifier": "bad"})
    assert invalid_shape.status_code == 422
