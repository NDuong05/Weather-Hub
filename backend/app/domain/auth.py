from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

NotificationId = Annotated[int, Field(gt=0, le=2**63 - 1)]
NotificationLevel = Literal["info", "warning", "maintenance"]


class AdminAnnouncementRequest(BaseModel):
    enabled: bool
    level: NotificationLevel
    message: str


class AdminCreateNotificationRequest(BaseModel):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
    level: NotificationLevel = "info"
    category: Literal["announcement", "changelog"] = "announcement"
    pinned: bool = False


class AdminUpdateNotificationRequest(BaseModel):
    is_active: bool | None = None
    pinned: bool | None = None


class NotificationReadRequest(BaseModel):
    notification_ids: list[NotificationId] | None = None


class LoginRequest(BaseModel):
    username: str = Field(min_length=3, max_length=32, pattern=r"^[A-Za-z0-9_.-]+$")
    password: str = Field(min_length=1, max_length=128)


class CredentialsRequest(LoginRequest):
    password: str = Field(min_length=8, max_length=128)


class AdminCreateUserRequest(CredentialsRequest):
    is_admin: bool = False


class AdminResetPasswordRequest(BaseModel):
    password: str = Field(min_length=8, max_length=128)
    revoke_sessions: bool = True


class AdminEnableLiveRequest(BaseModel):
    interval_hours: Literal[1, 3, 6, 24] = 1


class AuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    username: str
    expires_at: int
    is_admin: bool


class UserResponse(BaseModel):
    id: int
    username: str
    is_admin: bool = False


class AdminUserResponse(UserResponse):
    is_active: bool
    created_at: int
    last_login_at: int | None = None


class UserAccessRequest(BaseModel):
    is_admin: bool | None = None
    is_active: bool | None = None


class AdminHandoffRequest(BaseModel):
    ticket: str = Field(min_length=32, max_length=128)
