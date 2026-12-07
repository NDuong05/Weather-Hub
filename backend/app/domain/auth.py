from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

NotificationId = Annotated[int, Field(gt=0, le=2**63 - 1)]
UserId = Annotated[int, Field(gt=0, le=2**63 - 1)]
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
    recipient_user_id: UserId | None = None
    recipient_user_ids: list[UserId] | None = Field(default=None, max_length=200)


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
    display_name: str | None = None
    avatar_url: str | None = None
    has_password: bool = True
    google_linked: bool = False
    google_email: str | None = None
    google_linked_at: int | None = None


class ProfileResponse(UserResponse):
    created_at: int | None = None
    last_login_at: int | None = None
    active_sessions: int = 0


class UpdateProfileRequest(BaseModel):
    display_name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)] | None = None
    username: str | None = Field(default=None, min_length=3, max_length=32, pattern=r"^[A-Za-z0-9_.-]+$")


class ChangePasswordRequest(BaseModel):
    current_password: str | None = Field(default=None, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)
    revoke_other_sessions: bool = True


class GoogleLinkPrepareRequest(BaseModel):
    mode: Literal["link", "change"]
    current_password: str | None = Field(default=None, max_length=128)


class GoogleUnlinkRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)


class AdminUserResponse(UserResponse):
    is_active: bool
    created_at: int
    last_login_at: int | None = None


class UserAccessRequest(BaseModel):
    is_admin: bool | None = None
    is_active: bool | None = None


class AdminHandoffRequest(BaseModel):
    ticket: str = Field(min_length=32, max_length=128)
