"""End-to-end offline tests for Google OAuth sign-in, account linking/switching, and Profile API."""
from hashlib import sha256
from urllib.parse import parse_qs, urlsplit

from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr
import pytest

from backend.app.api import auth as auth_api
from backend.app.api import auth_dependencies
from backend.app.api import google_auth
from backend.app.core.config import Settings, get_settings
from backend.app.services.auth_service import AuthService
from backend.app.services.dependencies import get_auth_service
from backend.app.storage import postgres
from backend.app.storage.auth_repository import AuthRepository, derive_username_base


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(postgres, "configured", lambda: False)
    repo = AuthRepository(tmp_path / "auth.sqlite3")
    service = AuthService(repo)
    monkeypatch.setattr(auth_dependencies, "get_auth_service", lambda: service)
    settings = Settings(
        auth_enabled=True,
        public_app_url="https://weatherhub.example",
        google_client_id="client-prod-123",
        google_client_secret=SecretStr("secret-prod-xyz"),
        google_redirect_uri="",
        admin_username="admin",
    )
    app = FastAPI()
    app.include_router(auth_api.router)
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_auth_service] = lambda: service
    with TestClient(app, base_url="https://weatherhub.example") as client:
        yield client, service, settings


def test_one_step_public_app_url_derives_google_callback():
    local = Settings(public_app_url="http://localhost:8501", google_redirect_uri="")
    assert local.effective_google_app_url == "http://localhost:8501"
    assert local.effective_google_redirect_uri == "http://localhost:8501/api/v1/auth/google/callback"

    prod = Settings(public_app_url="https://weather.vn/", google_redirect_uri="")
    assert prod.effective_google_app_url == "https://weather.vn"
    assert prod.effective_google_redirect_uri == "https://weather.vn/api/v1/auth/google/callback"


def test_derive_username_base_handles_vietnamese_and_reserved_admin():
    assert derive_username_base("Nguyễn Dương", "duong@gmail.com") == "nguyenduong"
    assert derive_username_base("Đặng Quốc Đạt", None) == "dangquocdat"
    assert derive_username_base("admin", "admin@gmail.com", reserved="admin") == "user"
    assert derive_username_base("", "weather.pro@gmail.com") == "weather.pro"


def test_google_signup_sets_display_name_username_and_allows_password_creation(env, monkeypatch):
    client, _service, _settings = env
    assert client.get("/api/v1/auth/google/status").json() == {"enabled": True}

    verifier = "a" * 64
    challenge = sha256(verifier.encode()).hexdigest()

    start = client.get(f"/api/v1/auth/google/start?challenge={challenge}", follow_redirects=False)
    assert start.status_code == 303
    auth_query = parse_qs(urlsplit(start.headers["location"]).query)
    assert auth_query["scope"] == ["openid email profile"]
    assert auth_query["redirect_uri"] == ["https://weatherhub.example/api/v1/auth/google/callback"]
    state = auth_query["state"][0]

    monkeypatch.setattr(
        google_auth,
        "_google_identity",
        lambda settings, code, nonce: google_auth.GoogleIdentity(
            subject="sub-google-1",
            email="nguyenduong@gmail.com",
            display_name="Nguyễn Dương",
            avatar_url="https://lh3.googleusercontent.com/a/pic1",
        ),
    )

    cb = client.get(f"/api/v1/auth/google/callback?code=code1&state={state}", follow_redirects=False)
    assert cb.status_code == 303
    ticket = parse_qs(urlsplit(cb.headers["location"]).query)["google_ticket"][0]

    redeem = client.post("/api/v1/auth/google/redeem", json={"ticket": ticket, "verifier": verifier})
    assert redeem.status_code == 200
    token = redeem.json()["access_token"]
    assert redeem.json()["username"] == "nguyenduong"

    headers = {"Authorization": f"Bearer {token}"}
    profile = client.get("/api/v1/auth/profile", headers=headers).json()
    assert profile["display_name"] == "Nguyễn Dương"
    assert profile["username"] == "nguyenduong"
    assert profile["google_linked"] is True
    assert profile["google_email"] == "nguyenduong@gmail.com"
    assert profile["has_password"] is False

    # Cannot unlink Google before creating a password
    unlink_blocked = client.post(
        "/api/v1/auth/profile/google/unlink",
        headers=headers,
        json={"current_password": "any-password"},
    )
    assert unlink_blocked.status_code == 400

    # Can set initial password, then edit display_name & username
    set_pw = client.post(
        "/api/v1/auth/profile/password",
        headers=headers,
        json={"new_password": "MyNewPassword123!"},
    )
    assert set_pw.status_code == 200

    updated = client.patch(
        "/api/v1/auth/profile",
        headers=headers,
        json={"display_name": "Dương Nguyễn", "username": "duong.dev"},
    )
    assert updated.status_code == 200
    assert updated.json()["display_name"] == "Dương Nguyễn"
    assert updated.json()["username"] == "duong.dev"
    assert updated.json()["has_password"] is True

    # Can now log in using the new username + password
    pw_login = client.post("/api/v1/auth/login", json={"username": "duong.dev", "password": "MyNewPassword123!"})
    assert pw_login.status_code == 200


def test_password_user_links_changes_and_unlinks_google_preserving_user_id(env, monkeypatch):
    client, _service, _settings = env

    # Register normal user + second user
    reg = client.post("/api/v1/auth/register", json={"username": "classic_user", "password": "Password123!"})
    assert reg.status_code == 201
    token = reg.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    original_id = client.get("/api/v1/auth/profile", headers=headers).json()["id"]

    # 1. Link first Google account
    prep = client.post("/api/v1/auth/google/link/prepare", headers=headers, json={"mode": "link"})
    assert prep.status_code == 200
    intent = prep.json()["intent"]

    start = client.get(f"/api/v1/auth/google/link/start?intent={intent}", follow_redirects=False)
    assert start.status_code == 303
    state = parse_qs(urlsplit(start.headers["location"]).query)["state"][0]

    monkeypatch.setattr(
        google_auth,
        "_google_identity",
        lambda settings, code, nonce: google_auth.GoogleIdentity(
            subject="sub-first",
            email="first@gmail.com",
            display_name="Classic One",
            avatar_url="https://lh3.googleusercontent.com/a/first",
        ),
    )
    cb = client.get(f"/api/v1/auth/google/callback?code=c1&state={state}", follow_redirects=False)
    assert parse_qs(urlsplit(cb.headers["location"]).query) == {"google_linked": ["linked"]}

    prof1 = client.get("/api/v1/auth/profile", headers=headers).json()
    assert prof1["id"] == original_id
    assert prof1["google_linked"] is True
    assert prof1["google_email"] == "first@gmail.com"

    # 2. Changing Google requires current password when user has one
    wrong_pw = client.post(
        "/api/v1/auth/google/link/prepare",
        headers=headers,
        json={"mode": "change", "current_password": "WrongPassword!"},
    )
    assert wrong_pw.status_code == 401

    prep_change = client.post(
        "/api/v1/auth/google/link/prepare",
        headers=headers,
        json={"mode": "change", "current_password": "Password123!"},
    )
    assert prep_change.status_code == 200
    start2 = client.get(
        f"/api/v1/auth/google/link/start?intent={prep_change.json()['intent']}",
        follow_redirects=False,
    )
    state2 = parse_qs(urlsplit(start2.headers["location"]).query)["state"][0]

    monkeypatch.setattr(
        google_auth,
        "_google_identity",
        lambda settings, code, nonce: google_auth.GoogleIdentity(
            subject="sub-second",
            email="second@gmail.com",
            display_name="Classic Two",
            avatar_url="https://lh3.googleusercontent.com/a/second",
        ),
    )
    cb2 = client.get(f"/api/v1/auth/google/callback?code=c2&state={state2}", follow_redirects=False)
    assert parse_qs(urlsplit(cb2.headers["location"]).query) == {"google_linked": ["changed"]}

    prof2 = client.get("/api/v1/auth/profile", headers=headers).json()
    assert prof2["id"] == original_id  # Same internal user_id -> zero data loss!
    assert prof2["google_email"] == "second@gmail.com"

    # 3. Another user cannot hijack sub-second
    reg2 = client.post("/api/v1/auth/register", json={"username": "other_user", "password": "Password456!"})
    headers2 = {"Authorization": f"Bearer {reg2.json()['access_token']}"}
    prep_other = client.post("/api/v1/auth/google/link/prepare", headers=headers2, json={"mode": "link"})
    start3 = client.get(
        f"/api/v1/auth/google/link/start?intent={prep_other.json()['intent']}",
        follow_redirects=False,
    )
    state3 = parse_qs(urlsplit(start3.headers["location"]).query)["state"][0]
    cb3 = client.get(f"/api/v1/auth/google/callback?code=c3&state={state3}", follow_redirects=False)
    assert parse_qs(urlsplit(cb3.headers["location"]).query) == {"google_link_error": ["already_linked"]}

    # 4. Unlink with password succeeds and preserves user
    unlinked = client.post(
        "/api/v1/auth/profile/google/unlink",
        headers=headers,
        json={"current_password": "Password123!"},
    )
    assert unlinked.status_code == 200
    assert unlinked.json()["id"] == original_id
    assert unlinked.json()["google_linked"] is False


def test_admin_blocked_from_google_linking_and_revoke_other_sessions(env):
    client, service, _settings = env
    service.provision_admin("admin", "AdminSecret123!")
    admin_login = client.post("/api/v1/auth/login", json={"username": "admin", "password": "AdminSecret123!"})
    admin_headers = {"Authorization": f"Bearer {admin_login.json()['access_token']}"}

    blocked = client.post("/api/v1/auth/google/link/prepare", headers=admin_headers, json={"mode": "link"})
    assert blocked.status_code == 403

    # Second login creates 2 active sessions; revoking others keeps current alive
    second = client.post("/api/v1/auth/login", json={"username": "admin", "password": "AdminSecret123!"})
    second_headers = {"Authorization": f"Bearer {second.json()['access_token']}"}
    assert client.get("/api/v1/auth/profile", headers=second_headers).json()["active_sessions"] == 2

    revoked = client.post("/api/v1/auth/profile/sessions/revoke-others", headers=second_headers)
    assert revoked.status_code == 200
    assert revoked.json()["revoked_sessions"] == 1
    assert client.get("/api/v1/auth/me", headers=admin_headers).status_code == 401
    assert client.get("/api/v1/auth/me", headers=second_headers).status_code == 200
