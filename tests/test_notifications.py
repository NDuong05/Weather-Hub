"""Tests for global, targeted (manual), and automatic system notifications."""
import time

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from backend.app.api import auth as auth_api
from backend.app.api import auth_dependencies
from backend.app.api import routes as system_routes
from backend.app.core.config import Settings, get_settings
from backend.app.domain.live_refresh import INACTIVE_AFTER_SECONDS
from backend.app.services import live_refresh_service
from backend.app.services.auth_service import AuthService
from backend.app.services.dependencies import get_auth_service
from backend.app.storage import postgres
from backend.app.storage.auth_repository import AuthRepository


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(postgres, "configured", lambda: False)
    repo = AuthRepository(tmp_path / "auth.sqlite3")
    service = AuthService(repo)
    monkeypatch.setattr(auth_dependencies, "get_auth_service", lambda: service)
    settings = Settings(auth_enabled=True, admin_username="admin")
    app = FastAPI()
    app.include_router(system_routes.router)
    app.include_router(auth_api.router)
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_auth_service] = lambda: service

    service.admin_create_user("admin", "AdminPass123!", is_admin=True)
    admin_token = service.login("admin", "AdminPass123!")["access_token"]
    alice_token = service.register("alice", "AlicePass123!")["access_token"]
    bob_token = service.register("bob", "BobPass123!")["access_token"]
    users = {u["username"]: u["id"] for u in repo.list_users()}

    with TestClient(app) as client:
        yield client, service, repo, {
            "admin": (users["admin"], admin_token),
            "alice": (users["alice"], alice_token),
            "bob": (users["bob"], bob_token),
        }


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_global_and_personal_notification_privacy_and_counts(env):
    client, _service, _repo, actors = env
    _admin_id, admin_token = actors["admin"]
    alice_id, alice_token = actors["alice"]
    bob_id, bob_token = actors["bob"]

    # 1. Admin posts a global notification
    res_global = client.post(
        "/api/v1/auth/admin/notifications",
        headers=_headers(admin_token),
        json={"title": "Bảo trì định kỳ", "message": "Hệ thống bảo trì 22h.", "level": "maintenance"},
    )
    assert res_global.status_code == 201
    global_id = res_global.json()["id"]
    assert res_global.json()["scope"] == "global"
    assert res_global.json()["source"] == "manual"

    # 2. Admin sends a private notification to Alice only
    res_private = client.post(
        "/api/v1/auth/admin/notifications",
        headers=_headers(admin_token),
        json={
            "title": "Thông báo riêng cho Alice",
            "message": "Dữ liệu của bạn đã sẵn sàng.",
            "level": "info",
            "recipient_user_ids": [alice_id],
        },
    )
    assert res_private.status_code == 201
    alice_private_id = res_private.json()["id"]
    assert res_private.json()["scope"] == "personal"
    assert res_private.json()["recipient_user_id"] == alice_id
    assert res_private.json()["recipient_username"] == "alice"

    # 3. Anonymous feed MUST NOT see Alice's private notification
    anon_feed = client.get("/api/v1/system/notifications").json()
    assert [n["id"] for n in anon_feed["notifications"]] == [global_id]
    assert anon_feed["unread_personal_count"] == 0
    assert anon_feed["unread_global_count"] == 1

    # 4. Alice sees global + her personal notification
    alice_feed = client.get("/api/v1/system/notifications", headers=_headers(alice_token)).json()
    assert {n["id"] for n in alice_feed["notifications"]} == {global_id, alice_private_id}
    assert alice_feed["unread_count"] == 2
    assert alice_feed["unread_personal_count"] == 1
    assert alice_feed["unread_global_count"] == 1

    # 5. Bob sees ONLY global, and cannot mark Alice's private notification read
    bob_feed = client.get("/api/v1/system/notifications", headers=_headers(bob_token)).json()
    assert [n["id"] for n in bob_feed["notifications"]] == [global_id]
    assert bob_feed["unread_personal_count"] == 0
    assert bob_feed["unread_global_count"] == 1

    cross_read = client.post(
        "/api/v1/system/notifications/read",
        headers=_headers(bob_token),
        json={"notification_ids": [alice_private_id]},
    )
    assert cross_read.status_code == 200
    assert cross_read.json()["marked"] == 0

    # 6. Alice marks her personal notification read -> personal count drops to 0, global stays 1
    mark_alice = client.post(
        "/api/v1/system/notifications/read",
        headers=_headers(alice_token),
        json={"notification_ids": [alice_private_id]},
    )
    assert mark_alice.json()["marked"] == 1
    alice_feed_after = client.get("/api/v1/system/notifications", headers=_headers(alice_token)).json()
    assert alice_feed_after["unread_count"] == 1
    assert alice_feed_after["unread_personal_count"] == 0
    assert alice_feed_after["unread_global_count"] == 1

    # 7. Admin sends to multiple users at once (Alice & Bob) + validates unknown user ID
    multi = client.post(
        "/api/v1/auth/admin/notifications",
        headers=_headers(admin_token),
        json={
            "title": "Nhắc nhở nhóm thử nghiệm",
            "message": "Cảm ơn bạn đã tham gia.",
            "recipient_user_ids": [alice_id, bob_id, alice_id],
        },
    )
    assert multi.status_code == 201
    assert multi.json()["created_count"] == 2

    missing = client.post(
        "/api/v1/auth/admin/notifications",
        headers=_headers(admin_token),
        json={"title": "Test", "message": "Body", "recipient_user_ids": [999999]},
    )
    assert missing.status_code == 404

    # 8. Admin listing supports scope & source filters
    only_global = client.get("/api/v1/auth/admin/notifications?scope=global", headers=_headers(admin_token)).json()
    assert all(item["scope"] == "global" for item in only_global["notifications"])
    only_personal = client.get("/api/v1/auth/admin/notifications?scope=personal", headers=_headers(admin_token)).json()
    assert len(only_personal["notifications"]) == 3
    assert all(item["scope"] == "personal" for item in only_personal["notifications"])


def test_automatic_security_and_admin_action_notifications(env):
    client, service, _repo, actors = env
    _admin_id, admin_token = actors["admin"]
    alice_id, alice_token = actors["alice"]

    # User self-service: change password + revoke second session
    second_session = service.login("alice", "AlicePass123!")["access_token"]
    assert second_session
    change_res = client.post(
        "/api/v1/auth/profile/password",
        headers=_headers(alice_token),
        json={
            "current_password": "AlicePass123!",
            "new_password": "AliceNewPass456!",
            "revoke_other_sessions": True,
        },
    )
    assert change_res.status_code == 200

    # Admin actions on Alice: reset password + update role
    reset_res = client.post(
        f"/api/v1/auth/users/{alice_id}/reset-password",
        headers=_headers(admin_token),
        json={"password": "AdminResetPass789!", "revoke_sessions": False},
    )
    assert reset_res.status_code == 200

    role_res = client.patch(
        f"/api/v1/auth/users/{alice_id}",
        headers=_headers(admin_token),
        json={"is_admin": True},
    )
    assert role_res.status_code == 200

    feed = client.get("/api/v1/system/notifications", headers=_headers(alice_token)).json()
    events = {n["event_type"] for n in feed["notifications"]}
    assert "security_password_changed" in events
    assert "admin_reset_password" in events
    assert "admin_update_access" in events
    assert all(n["source"] == "system" and n["scope"] == "personal" for n in feed["notifications"])

    # Admin filter source=system finds them
    admin_sys = client.get("/api/v1/auth/admin/notifications?source=system", headers=_headers(admin_token)).json()
    assert len(admin_sys["notifications"]) >= 3
    assert all(n["source"] == "system" for n in admin_sys["notifications"])


def test_automatic_live_refresh_inactive_and_error_notifications_with_cooldown(env, monkeypatch):
    _client, _service, repo, actors = env
    alice_id, _alice_token = actors["alice"]
    now = int(time.time())

    # 1. Create active live schedule for Alice, then simulate 7+ days inactivity -> auto notice fires once
    repo.update_live_schedule(alice_id, "col-hcm", "TP. Hồ Chí Minh (10.8230, 106.6296)", True, 1, now)
    expired_now = now + INACTIVE_AFTER_SECONDS + 120
    repo.list_live_schedules(expired_now, active_only=True)
    # Calling again must not duplicate the inactivity notification
    repo.list_live_schedules(expired_now + 60, active_only=True)

    feed = repo.get_notification_feed(user_id=alice_id)
    inactive_notices = [n for n in feed["notifications"] if n["event_type"] == "live_inactive_7d"]
    assert len(inactive_notices) == 1
    assert "TP. Hồ Chí Minh" in inactive_notices[0]["message"]
    assert inactive_notices[0]["source"] == "system"

    # 2. Re-enable and simulate automatic refresh failure -> auto error notice with 6h cooldown
    repo.update_live_schedule(alice_id, "col-hcm", "TP. Hồ Chí Minh (10.8230, 106.6296)", True, 1, expired_now + 100)

    def failing_refresh(*_args, **_kwargs):
        raise RuntimeError("Open-Meteo timeout")

    monkeypatch.setattr(live_refresh_service, "refresh_collection", failing_refresh)
    live_refresh_service.run_live_schedules(repo, now=expired_now + 200)
    # Second tick 1 minute later should be deduplicated by cooldown
    live_refresh_service.run_live_schedules(repo, now=expired_now + 260)

    feed_after = repo.get_notification_feed(user_id=alice_id)
    error_notices = [n for n in feed_after["notifications"] if n["event_type"] == "live_refresh_error"]
    assert len(error_notices) == 1
    assert "Open-Meteo timeout" in error_notices[0]["message"]
