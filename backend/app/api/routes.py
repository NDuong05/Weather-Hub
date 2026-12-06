import sqlite3

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from backend.app.api.auth_dependencies import require_current_user
from backend.app.core.config import Settings, get_settings
from backend.app.domain.auth import NotificationReadRequest
from backend.app.services.auth_service import AuthService, InvalidSessionError
from backend.app.services.dependencies import get_auth_service
from backend.app.storage.auth_repository import DEFAULT_SYSTEM_ANNOUNCEMENT

router = APIRouter()
_optional_bearer = HTTPBearer(auto_error=False)


@router.get("/health", tags=["health"])
def health_check() -> dict[str, str]:
    """Return a lightweight application health status."""
    return {"status": "ok"}


@router.get("/api/v1/system/announcement", tags=["system"])
def system_announcement(
    settings: Settings = Depends(get_settings),
    service: AuthService = Depends(get_auth_service),
) -> dict:
    if settings.auth_enabled:
        try:
            return service.get_system_announcement()
        except (OSError, sqlite3.Error):
            pass
    return DEFAULT_SYSTEM_ANNOUNCEMENT.copy()


@router.get("/api/v1/system/notifications", tags=["system"])
def system_notifications(
    response: Response,
    credentials: HTTPAuthorizationCredentials | None = Depends(_optional_bearer),
    settings: Settings = Depends(get_settings),
    service: AuthService = Depends(get_auth_service),
) -> dict:
    user_id = None
    if settings.auth_enabled and credentials is not None:
        try:
            user_id = service.authenticate(credentials.credentials)["id"]
        except InvalidSessionError as exc:
            raise HTTPException(
                status_code=401, detail="Phiên đăng nhập không hợp lệ hoặc đã hết hạn.",
                headers={"WWW-Authenticate": "Bearer"},
            ) from exc
    response.headers["Cache-Control"] = "private, no-store"
    return service.get_notification_feed(user_id=user_id)


@router.post("/api/v1/system/notifications/read", tags=["system"])
def read_system_notifications(
    body: NotificationReadRequest,
    user: dict | None = Depends(require_current_user),
    service: AuthService = Depends(get_auth_service),
) -> dict:
    if user is None:
        raise HTTPException(status_code=401, detail="Cần đăng nhập để sử dụng API này.")
    return {"marked": service.mark_notifications_read(user["id"], body.notification_ids)}
