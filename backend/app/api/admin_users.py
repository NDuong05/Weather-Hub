"""Admin user management HTTP routes."""
from collections import Counter
import shutil
import time

from fastapi import APIRouter, Depends, HTTPException, status

from backend.app.api.admin_common import activity_at, record_audit, require_admin, user_storage_stats
from backend.app.core.config import get_settings
from backend.app.core.user_settings import get_settings_for_user
from backend.app.domain.auth import (
    AdminCreateUserRequest,
    AdminResetPasswordRequest,
    UserAccessRequest,
)
from backend.app.services.auth_service import AuthService
from backend.app.services.dependencies import get_auth_service
from backend.app.storage.auth_repository import UsernameAlreadyExistsError

router = APIRouter()


@router.get("/users")
def list_users(_: dict = Depends(require_admin), service: AuthService = Depends(get_auth_service)):
    repository = service.repository
    now = int(time.time())
    settings = get_settings()
    sessions = repository.active_sessions_by_user(now)
    schedules = repository.list_live_schedules(now)
    live_counts = Counter(row["user_id"] for row in schedules if row["enabled"])
    schedule_counts = Counter(row["user_id"] for row in schedules)
    return {"users": [
        {
            **user,
            "idle_seconds": max(0, now - activity_at(user)),
            "active_sessions": sessions.get(user["id"], 0),
            "live_active_count": live_counts[user["id"]],
            "live_schedules_count": schedule_counts[user["id"]],
            "is_fixed_admin": user["username"] == settings.admin_username.casefold(),
            **user_storage_stats(user["id"], settings),
        }
        for user in repository.list_users()
    ]}


@router.post("/users", status_code=status.HTTP_201_CREATED)
def admin_create_user(
    body: AdminCreateUserRequest,
    admin: dict = Depends(require_admin),
    service: AuthService = Depends(get_auth_service),
):
    if body.username.casefold() == get_settings().admin_username.casefold():
        raise HTTPException(409, "Tên tài khoản này đã được dành riêng cho quản trị viên.")
    try:
        user = service.admin_create_user(body.username, body.password, is_admin=body.is_admin)
    except UsernameAlreadyExistsError as exc:
        raise HTTPException(409, "Tên đăng nhập này đã được sử dụng.") from exc
    record_audit(service, admin, "create_user", "user", user["id"], username=user["username"], is_admin=body.is_admin)
    return user


@router.post("/users/{user_id}/reset-password")
def admin_reset_password(
    user_id: int,
    body: AdminResetPasswordRequest,
    admin: dict = Depends(require_admin),
    service: AuthService = Depends(get_auth_service),
):
    revoked = service.admin_reset_password(user_id, body.password, revoke_sessions=body.revoke_sessions)
    if revoked is None:
        raise HTTPException(404, "Không tìm thấy tài khoản.")
    record_audit(service, admin, "reset_password", "user", user_id, revoke_sessions=body.revoke_sessions, revoked=revoked)
    return {"status": "ok", "revoked": revoked}


@router.post("/users/{user_id}/revoke-sessions")
def admin_revoke_sessions(
    user_id: int,
    admin: dict = Depends(require_admin),
    service: AuthService = Depends(get_auth_service),
):
    if user_id not in service.repository.list_user_ids():
        raise HTTPException(404, "Không tìm thấy tài khoản.")
    revoked = service.repository.revoke_user_sessions(user_id, int(time.time()))
    record_audit(service, admin, "revoke_sessions", "user", user_id, revoked=revoked)
    return {"revoked": revoked}


@router.delete("/users/{user_id}")
def delete_user(
    user_id: int,
    admin: dict = Depends(require_admin),
    service: AuthService = Depends(get_auth_service),
):
    target = next((u for u in service.repository.list_users() if u["id"] == user_id), None)
    if target is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy tài khoản.")
    if target["username"] == get_settings().admin_username.casefold() or target["id"] == admin["id"]:
        raise HTTPException(status_code=400, detail="Không thể xóa tài khoản admin cố định hoặc tài khoản đang đăng nhập.")
    user_settings = get_settings_for_user(user_id)
    user_data_dir = user_settings.data_dir
    if user_data_dir.exists():
        shutil.rmtree(user_data_dir)
    deleted = service.repository.delete_user(user_id)
    if deleted is None:
        raise HTTPException(404, "Không tìm thấy tài khoản.")
    record_audit(service, admin, "delete_user", "user", user_id, username=deleted["username"])
    return {"status": "deleted", "username": deleted["username"]}


@router.patch("/users/{user_id}")
def update_user(
    user_id: int,
    access: UserAccessRequest,
    admin: dict = Depends(require_admin),
    service: AuthService = Depends(get_auth_service),
):
    target = next((u for u in service.repository.list_users() if u["id"] == user_id), None)
    if target is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy tài khoản.")
    if target["username"] == get_settings().admin_username.casefold() and (access.is_admin is False or access.is_active is False):
        raise HTTPException(status_code=400, detail="Không thể thu hồi quyền hoặc khóa tài khoản admin cố định.")
    if target["id"] == admin["id"] and access.is_admin is False:
        raise HTTPException(status_code=400, detail="Không thể tự thu hồi quyền quản trị.")
    service.repository.set_user_access(user_id, is_admin=access.is_admin, is_active=access.is_active)
    record_audit(service, admin, "update_user", "user", user_id, **access.model_dump(exclude_none=True))
    return next(u for u in service.repository.list_users() if u["id"] == user_id)
