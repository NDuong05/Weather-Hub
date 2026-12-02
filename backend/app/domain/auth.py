from typing import Annotated, Literal

from pydantic import BaseModel, Field, SecretStr, StringConstraints, field_validator

from backend.app.ai.config import (
    AISettings, DEFAULT_MAX_OUTPUT_TOKENS, DEFAULT_TIMEOUT_SECONDS, MIN_OUTPUT_TOKENS,
)
from backend.app.ai.db_tools import GUIDES


NotificationId = Annotated[int, Field(gt=0, le=2**63 - 1)]
NotificationLevel = Literal["info", "warning", "maintenance"]


class AdminEraPolicyRequest(BaseModel):
    enabled: bool
    hourly_limit: int = Field(ge=0, le=500)
    provider_preset: Literal["default", "modelapi", "gemini", "groq", "openrouter", "mistral", "openai", "custom"] = "default"
    base_url: Annotated[str, StringConstraints(strip_whitespace=True)] = ""
    model: Annotated[str, StringConstraints(strip_whitespace=True)] = ""
    reasoning_effort: Literal["", "low", "medium", "high"] = ""
    max_output_tokens: int | None = Field(default=DEFAULT_MAX_OUTPUT_TOKENS, ge=MIN_OUTPUT_TOKENS, le=4096)
    timeout_seconds: int | None = Field(default=DEFAULT_TIMEOUT_SECONDS, ge=10, le=120)
    api_key_override: SecretStr | None = None
    clear_api_key: bool = False
    allow_db_tools: bool = True
    allow_ui_actions: bool = True
    admin_note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] = ""
    system_prompt_override: Annotated[str, StringConstraints(strip_whitespace=True, max_length=12000)] | None = None
    guides_override: dict[str, Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]] | None = None

    @field_validator("guides_override")
    @classmethod
    def validate_guide_topics(cls, value: dict[str, str] | None) -> dict[str, str] | None:
        if value is not None and value.keys() - GUIDES.keys():
            raise ValueError("Chủ đề hướng dẫn ERA không hợp lệ.")
        return value

    @field_validator("base_url")
    @classmethod
    def validate_base_url(cls, value: str) -> str:
        return AISettings.validate_base_url(value) if value else ""


class AdminEraKnowledgeCardRequest(BaseModel):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
    keywords: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
    summary: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
    is_active: bool = True


class AdminTestEraConnectionRequest(BaseModel):
    provider_preset: Literal["default", "modelapi", "gemini", "groq", "openrouter", "mistral", "openai", "custom"] | None = None
    base_url: Annotated[str, StringConstraints(strip_whitespace=True)] | None = None
    model: Annotated[str, StringConstraints(strip_whitespace=True)] | None = None
    api_key_override: SecretStr | None = None
    clear_api_key: bool = False

    @field_validator("base_url")
    @classmethod
    def validate_base_url(cls, value: str | None) -> str | None:
        return AISettings.validate_base_url(value) if value else value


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
