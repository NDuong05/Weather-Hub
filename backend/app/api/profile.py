"""Authenticated user profile, password, session, and Google unlinking routes."""
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from backend.app.api.auth_dependencies import require_current_user
from backend.app.core.config import get_settings
from backend.app.domain.auth import (
    ChangePasswordRequest,
    GoogleUnlinkRequest,
    ProfileResponse,
    UpdateProfileRequest,
)
from backend.app.services.auth_service import (
    AuthService,
    InvalidCredentialsError,
    InvalidSessionError,
)
from backend.app.services.dependencies import get_auth_service
from backend.app.storage.auth_repository import (
    GoogleAccountLinkError,
    UsernameAlreadyExistsError,
)

router = APIRouter()
_bearer_scheme = HTTPBearer(auto_error=False)


def _require_user(user: dict | None) -> dict:
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Cần đăng nhập.")
    return user


@router.get("/profile", response_model=ProfileResponse)
def get_profile(
    user: dict | None = Depends(require_current_user),
    service: AuthService = Depends(get_auth_service),
) -> dict:
    current = _require_user(user)
    try:
        return service.get_profile(int(current["id"]))
    except InvalidSessionError as exc:
        raise HTTPException(status_code=401, detail="Phiên đăng nhập không hợp lệ.") from exc


@router.patch("/profile", response_model=ProfileResponse)
def update_profile(
    body: UpdateProfileRequest,
    user: dict | None = Depends(require_current_user),
    service: AuthService = Depends(get_auth_service),
) -> dict:
    current = _require_user(user)
    settings = get_settings()
    try:
        return service.update_profile(
            int(current["id"]),
            display_name=body.display_name,
            username=body.username,
            reserved_admin_username=settings.admin_username,
        )
    except UsernameAlreadyExistsError as exc:
        raise HTTPException(status_code=409, detail="Tên đăng nhập này đã được sử dụng.") from exc
    except GoogleAccountLinkError as exc:
        raise HTTPException(status_code=400, detail=exc.message) from exc
    except InvalidSessionError as exc:
        raise HTTPException(status_code=401, detail="Phiên đăng nhập không hợp lệ.") from exc


@router.post("/profile/password")
def change_password(
    body: ChangePasswordRequest,
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    user: dict | None = Depends(require_current_user),
    service: AuthService = Depends(get_auth_service),
) -> dict:
    current = _require_user(user)
    if credentials is None:
        raise HTTPException(status_code=401, detail="Cần đăng nhập để đổi mật khẩu.")
    try:
        revoked = service.change_or_set_password(
            int(current["id"]),
            current_password=body.current_password,
            new_password=body.new_password,
            current_access_token=credentials.credentials,
            revoke_other_sessions=body.revoke_other_sessions,
        )
    except InvalidCredentialsError as exc:
        raise HTTPException(status_code=401, detail="Mật khẩu hiện tại không đúng.") from exc
    except InvalidSessionError as exc:
        raise HTTPException(status_code=401, detail="Phiên đăng nhập không hợp lệ.") from exc
    return {"status": "ok", "revoked_sessions": revoked}


@router.post("/profile/sessions/revoke-others")
def revoke_other_sessions(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    user: dict | None = Depends(require_current_user),
    service: AuthService = Depends(get_auth_service),
) -> dict:
    current = _require_user(user)
    if credentials is None:
        raise HTTPException(status_code=401, detail="Cần đăng nhập.")
    revoked = service.revoke_other_sessions(int(current["id"]), credentials.credentials)
    return {"status": "ok", "revoked_sessions": revoked}


@router.post("/profile/google/unlink", response_model=ProfileResponse)
def unlink_google(
    body: GoogleUnlinkRequest,
    user: dict | None = Depends(require_current_user),
    service: AuthService = Depends(get_auth_service),
) -> dict:
    current = _require_user(user)
    try:
        return service.unlink_google(int(current["id"]), current_password=body.current_password)
    except InvalidCredentialsError as exc:
        raise HTTPException(status_code=401, detail="Mật khẩu hiện tại không đúng.") from exc
    except GoogleAccountLinkError as exc:
        status_code = 403 if exc.code == "admin_not_allowed" else 400
        raise HTTPException(status_code, exc.message) from exc
    except InvalidSessionError as exc:
        raise HTTPException(status_code=401, detail="Phiên đăng nhập không hợp lệ.") from exc
