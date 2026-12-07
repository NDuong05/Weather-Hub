"""Public authentication HTTP routes and composed admin sub-routers."""
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from backend.app.api.admin_common import require_admin
from backend.app.api.admin_operations import router as admin_operations_router
from backend.app.api.admin_system import router as admin_system_router
from backend.app.api.admin_users import router as admin_users_router
from backend.app.api.auth_dependencies import require_current_user
from backend.app.api.profile import router as profile_router
from backend.app.core.config import get_settings
from backend.app.domain.auth import (
    AdminHandoffRequest,
    AuthResponse,
    CredentialsRequest,
    LoginRequest,
    UserResponse,
)
from backend.app.services.auth_service import (
    AuthService,
    InvalidCredentialsError,
    InvalidSessionError,
)
from backend.app.services.dependencies import get_auth_service
from backend.app.storage.auth_repository import UsernameAlreadyExistsError

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])
_bearer_scheme = HTTPBearer(auto_error=False)


@router.post(
    "/register",
    response_model=AuthResponse,
    status_code=status.HTTP_201_CREATED,
)
def register(
    credentials: CredentialsRequest,
    service: AuthService = Depends(get_auth_service),
) -> dict:
    settings = get_settings()
    if credentials.username.casefold() == settings.admin_username.casefold():
        raise HTTPException(status_code=409, detail="Tên tài khoản này đã được dành riêng cho quản trị viên.")
    try:
        return service.register(credentials.username, credentials.password)
    except UsernameAlreadyExistsError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Tên đăng nhập này đã được sử dụng.",
        ) from exc


@router.post("/login", response_model=AuthResponse)
def login(
    credentials: LoginRequest,
    service: AuthService = Depends(get_auth_service),
) -> dict:
    try:
        return service.login(credentials.username, credentials.password)
    except InvalidCredentialsError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Tên đăng nhập hoặc mật khẩu không đúng.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc


@router.get("/me", response_model=UserResponse)
def current_user(user: dict = Depends(require_current_user)) -> dict:
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Đăng nhập đang bị tắt.",
        )
    return {**user, "is_admin": bool(user.get("is_admin", False))}


@router.post("/admin/handoff")
def create_admin_handoff(admin: dict = Depends(require_admin), service: AuthService = Depends(get_auth_service)):
    return {"ticket": service.create_admin_handoff(admin["id"])}


@router.post("/admin/handoff/redeem", response_model=AuthResponse)
def redeem_admin_handoff(request: AdminHandoffRequest, service: AuthService = Depends(get_auth_service)):
    try:
        return service.redeem_admin_handoff(request.ticket)
    except InvalidSessionError as exc:
        raise HTTPException(status_code=401, detail="Mã chuyển trang đã hết hạn hoặc đã được sử dụng.") from exc


@router.post("/logout")
def logout(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    _: dict | None = Depends(require_current_user),
    service: AuthService = Depends(get_auth_service),
) -> dict[str, str]:
    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Cần đăng nhập để đăng xuất.",
        )
    service.logout(credentials.credentials)
    return {"status": "ok"}


router.include_router(profile_router)
router.include_router(admin_users_router)
router.include_router(admin_system_router)
router.include_router(admin_operations_router)

__all__ = ["require_admin", "router"]
