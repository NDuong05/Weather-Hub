"""Google OpenID Connect sign-in, account linking, and account switching."""
from dataclasses import dataclass
from hmac import compare_digest
import re
import secrets
from urllib.parse import urlencode, urlsplit

import httpx
from fastapi import Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field

from backend.app.api.auth import router
from backend.app.api.auth_dependencies import require_current_user
from backend.app.core.config import Settings, get_settings
from backend.app.domain.auth import AuthResponse, GoogleLinkPrepareRequest
from backend.app.services.auth_service import (
    AuthService,
    InvalidCredentialsError,
    InvalidSessionError,
)
from backend.app.services.dependencies import get_auth_service
from backend.app.storage.auth_repository import (
    GoogleAccountLinkError,
    GoogleIdentityAlreadyLinkedError,
)


_COOKIE = "weatherhub_google_state"
_LINK_COOKIE = "weatherhub_google_link"
_PATH = "/api/v1/auth/google"
_SCOPES = "openid email profile"


class GoogleTicket(BaseModel):
    ticket: str = Field(min_length=43, max_length=43, pattern=r"^[A-Za-z0-9_-]+$")
    verifier: str = Field(min_length=64, max_length=64, pattern=r"^[0-9a-f]+$")


@dataclass(frozen=True)
class GoogleIdentity:
    subject: str
    email: str | None = None
    display_name: str | None = None
    avatar_url: str | None = None


def _is_google_configured(settings: Settings) -> bool:
    return bool(settings.auth_enabled and settings.google_client_id and settings.google_client_secret)


def _effective_app_url(settings: Settings) -> str:
    if hasattr(settings, "effective_google_app_url"):
        return settings.effective_google_app_url
    return str(getattr(settings, "google_app_url", "http://localhost:8501")).rstrip("/")


def _effective_redirect_uri(settings: Settings) -> str:
    if hasattr(settings, "effective_google_redirect_uri"):
        return settings.effective_google_redirect_uri
    explicit = str(getattr(settings, "google_redirect_uri", "") or "").strip()
    return explicit or f"{_effective_app_url(settings)}/api/v1/auth/google/callback"


def google_settings(settings: Settings = Depends(get_settings)) -> Settings:
    if not _is_google_configured(settings):
        raise HTTPException(404, "Đăng nhập Google chưa được cấu hình.")
    return settings


def _redirect(url: str) -> RedirectResponse:
    return RedirectResponse(
        url,
        status_code=303,
        headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"},
    )


def _google_authorize_url(settings: Settings, state: str) -> str:
    return "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode({
        "client_id": settings.google_client_id,
        "redirect_uri": _effective_redirect_uri(settings),
        "response_type": "code",
        "scope": _SCOPES,
        "state": state,
        "nonce": state,
        "prompt": "select_account",
    })


def _sanitize_display_name(raw: object) -> str | None:
    if not isinstance(raw, str):
        return None
    cleaned = re.sub(r"\s+", " ", raw).strip()
    return cleaned[:80] if cleaned else None


def _sanitize_avatar_url(raw: object) -> str | None:
    if not isinstance(raw, str):
        return None
    cleaned = raw.strip()
    if not cleaned or len(cleaned) > 500:
        return None
    parsed = urlsplit(cleaned)
    if parsed.scheme != "https" or not parsed.netloc:
        return None
    return cleaned


@router.get("/google/status")
def google_status(settings: Settings = Depends(get_settings)) -> dict[str, bool]:
    return {"enabled": _is_google_configured(settings)}


@router.get("/google/start")
def google_start(challenge: str = "", settings: Settings = Depends(google_settings)):
    if len(challenge) != 64 or any(c not in "0123456789abcdef" for c in challenge):
        raise HTTPException(400, "Vui lòng mở đăng nhập Google từ Weather Hub.")
    state = secrets.token_urlsafe(32)
    redirect_uri = _effective_redirect_uri(settings)
    response = _redirect(_google_authorize_url(settings, state))
    response.delete_cookie(_LINK_COOKIE, path=_PATH)
    response.set_cookie(
        _COOKIE,
        f"{state}.{challenge}",
        max_age=600,
        httponly=True,
        samesite="lax",
        secure=urlsplit(redirect_uri).scheme == "https",
        path=_PATH,
    )
    return response


@router.post("/google/link/prepare")
def prepare_google_link(
    body: GoogleLinkPrepareRequest,
    user: dict = Depends(require_current_user),
    _: Settings = Depends(google_settings),
    service: AuthService = Depends(get_auth_service),
) -> dict[str, str]:
    if user is None:
        raise HTTPException(401, "Cần đăng nhập để liên kết tài khoản Google.")
    try:
        intent = service.prepare_google_link(
            int(user["id"]),
            mode=body.mode,
            current_password=body.current_password,
        )
    except InvalidCredentialsError as exc:
        raise HTTPException(401, "Mật khẩu hiện tại không đúng.") from exc
    except InvalidSessionError as exc:
        raise HTTPException(401, "Phiên đăng nhập không hợp lệ.") from exc
    except GoogleAccountLinkError as exc:
        status_code = 403 if exc.code == "admin_not_allowed" else 400
        raise HTTPException(status_code, exc.message) from exc
    return {"intent": intent}


@router.get("/google/link/start")
def google_link_start(
    intent: str = "",
    settings: Settings = Depends(google_settings),
    service: AuthService = Depends(get_auth_service),
):
    origin = _effective_app_url(settings)
    if not intent or len(intent) < 32 or len(intent) > 128:
        return _redirect(f"{origin}/profile?" + urlencode({"google_link_error": "expired"}))
    state = secrets.token_urlsafe(32)
    if not service.start_google_link(intent, state):
        return _redirect(f"{origin}/profile?" + urlencode({"google_link_error": "expired"}))
    redirect_uri = _effective_redirect_uri(settings)
    response = _redirect(_google_authorize_url(settings, state))
    response.delete_cookie(_COOKIE, path=_PATH)
    response.set_cookie(
        _LINK_COOKIE,
        state,
        max_age=600,
        httponly=True,
        samesite="lax",
        secure=urlsplit(redirect_uri).scheme == "https",
        path=_PATH,
    )
    return response


def _google_identity(settings: Settings, code: str, nonce: str) -> GoogleIdentity:
    from google.auth import exceptions as google_errors
    from google.auth.transport.requests import Request as GoogleRequest
    from google.oauth2.id_token import verify_oauth2_token

    class BoundedRequest(GoogleRequest):
        def __call__(self, url, method="GET", body=None, headers=None, timeout=8, **kwargs):
            return super().__call__(url, method, body, headers, timeout=8, **kwargs)

    try:
        response = httpx.post(
            "https://oauth2.googleapis.com/token",
            timeout=8,
            data={
                "code": code,
                "client_id": settings.google_client_id,
                "client_secret": settings.google_client_secret.get_secret_value(),
                "redirect_uri": _effective_redirect_uri(settings),
                "grant_type": "authorization_code",
            },
        )
        response.raise_for_status()
        claims = verify_oauth2_token(
            response.json()["id_token"],
            BoundedRequest(),
            settings.google_client_id,
        )
        subject = claims["sub"]
        claim_nonce = claims.get("nonce")
        if (
            not isinstance(claim_nonce, str)
            or not compare_digest(claim_nonce.encode(), nonce.encode())
            or not isinstance(subject, str)
            or not 1 <= len(subject) <= 255
        ):
            raise ValueError("Invalid Google identity")
        raw_email = claims.get("email")
        email = (
            raw_email.strip().lower()[:254]
            if claims.get("email_verified") is True and isinstance(raw_email, str) and "@" in raw_email
            else None
        )
        return GoogleIdentity(
            subject=subject,
            email=email,
            display_name=_sanitize_display_name(claims.get("name")),
            avatar_url=_sanitize_avatar_url(claims.get("picture")),
        )
    except (httpx.HTTPError, google_errors.GoogleAuthError, KeyError, TypeError, ValueError) as exc:
        raise InvalidSessionError from exc


@router.get("/google/callback")
def google_callback(
    request: Request,
    code: str = "",
    state: str = "",
    error: str = "",
    settings: Settings = Depends(google_settings),
    service: AuthService = Depends(get_auth_service),
):
    origin = _effective_app_url(settings)
    link_state = request.cookies.get(_LINK_COOKIE, "")
    saved_login, _, challenge = request.cookies.get(_COOKIE, "").partition(".")

    # 1. Authenticated Link / Change Google Account flow
    if link_state:
        if error:
            target = f"{origin}/profile?" + urlencode({"google_link_error": "cancelled" if error == "access_denied" else "failed"})
        elif code and state and compare_digest(state.encode(), link_state.encode()):
            try:
                identity = _google_identity(settings, code, state)
                outcome = service.complete_google_link(
                    state,
                    subject=identity.subject,
                    email=identity.email,
                    display_name=identity.display_name,
                    avatar_url=identity.avatar_url,
                )
                target = f"{origin}/profile?" + urlencode({"google_linked": outcome})
            except GoogleIdentityAlreadyLinkedError:
                target = f"{origin}/profile?" + urlencode({"google_link_error": "already_linked"})
            except GoogleAccountLinkError as exc:
                target = f"{origin}/profile?" + urlencode({"google_link_error": exc.code})
            except InvalidSessionError:
                target = f"{origin}/profile?" + urlencode({"google_link_error": "failed"})
        else:
            target = f"{origin}/profile?" + urlencode({"google_link_error": "expired"})
        response = _redirect(target)
        response.delete_cookie(_LINK_COOKIE, path=_PATH)
        response.delete_cookie(_COOKIE, path=_PATH)
        return response

    # 2. Standard Sign-In / Sign-Up flow
    result = {"google_error": "cancelled" if error == "access_denied" else "1"}
    if not error and code and state and saved_login and challenge and compare_digest(state.encode(), saved_login.encode()):
        try:
            identity = _google_identity(settings, code, state)
            ticket = service.issue_google_login_ticket(
                subject=identity.subject,
                email=identity.email,
                display_name=identity.display_name,
                avatar_url=identity.avatar_url,
                challenge=challenge,
                reserved_admin_username=getattr(settings, "admin_username", "admin"),
            )
            result = {"google_ticket": ticket}
        except GoogleAccountLinkError as exc:
            result = {"google_error": exc.code}
        except InvalidSessionError:
            result = {"google_error": "1"}
    response = _redirect(origin + "/?" + urlencode(result))
    response.delete_cookie(_COOKIE, path=_PATH)
    response.delete_cookie(_LINK_COOKIE, path=_PATH)
    return response


@router.post("/google/redeem", response_model=AuthResponse)
def redeem_google(
    body: GoogleTicket,
    _: Settings = Depends(google_settings),
    service: AuthService = Depends(get_auth_service),
):
    try:
        return service.redeem_google_ticket(body.ticket, body.verifier)
    except InvalidSessionError as exc:
        raise HTTPException(401, "Phiên đăng nhập Google đã hết hạn. Hãy thử lại.") from exc
