"""Google OpenID Connect for the Weather Hub user app."""
from hashlib import sha256
from hmac import compare_digest
import secrets
import time
from urllib.parse import urlencode, urlsplit

import httpx
from fastapi import Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field

from backend.app.api.auth import router
from backend.app.core.config import Settings, get_settings
from backend.app.domain.auth import AuthResponse
from backend.app.services.auth_service import AuthService, InvalidSessionError
from backend.app.services.dependencies import get_auth_service


_COOKIE = "weatherhub_google_state"
_PATH = "/api/v1/auth/google"


class GoogleTicket(BaseModel):
    ticket: str = Field(min_length=43, max_length=43, pattern=r"^[A-Za-z0-9_-]+$")
    verifier: str = Field(min_length=64, max_length=64, pattern=r"^[0-9a-f]+$")


def google_settings(settings: Settings = Depends(get_settings)) -> Settings:
    if not settings.auth_enabled or not settings.google_client_id or not settings.google_client_secret:
        raise HTTPException(404, "Đăng nhập Google chưa được cấu hình.")
    return settings


def _redirect(url: str) -> RedirectResponse:
    return RedirectResponse(url, status_code=303,
                            headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})


@router.get("/google/start")
def google_start(challenge: str = "", settings: Settings = Depends(google_settings)):
    if len(challenge) != 64 or any(c not in "0123456789abcdef" for c in challenge):
        raise HTTPException(400, "Vui lòng mở đăng nhập Google từ Weather Hub.")
    state = secrets.token_urlsafe(32)
    url = "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode({
        "client_id": settings.google_client_id, "redirect_uri": settings.google_redirect_uri,
        "response_type": "code", "scope": "openid", "state": state, "nonce": state,
    })
    response = _redirect(url)
    response.set_cookie(_COOKIE, f"{state}.{challenge}", max_age=600, httponly=True, samesite="lax",
                        secure=urlsplit(settings.google_redirect_uri).scheme == "https", path=_PATH)
    return response


def _google_subject(settings: Settings, code: str, nonce: str) -> str:
    from google.auth import exceptions as google_errors
    from google.auth.transport.requests import Request as GoogleRequest
    from google.oauth2.id_token import verify_oauth2_token

    class BoundedRequest(GoogleRequest):
        def __call__(self, url, method="GET", body=None, headers=None, timeout=8, **kwargs):
            return super().__call__(url, method, body, headers, timeout=8, **kwargs)

    try:
        response = httpx.post("https://oauth2.googleapis.com/token", timeout=8, data={
            "code": code, "client_id": settings.google_client_id,
            "client_secret": settings.google_client_secret.get_secret_value(),
            "redirect_uri": settings.google_redirect_uri, "grant_type": "authorization_code",
        })
        response.raise_for_status()
        claims = verify_oauth2_token(response.json()["id_token"], BoundedRequest(), settings.google_client_id)
        subject = claims["sub"]
        if claims.get("nonce") != nonce or not isinstance(subject, str) or not 1 <= len(subject) <= 255:
            raise ValueError("Invalid Google identity")
        return subject
    except (httpx.HTTPError, google_errors.GoogleAuthError, KeyError, TypeError, ValueError) as exc:
        raise InvalidSessionError from exc


def _issue_ticket(service: AuthService, subject: str, challenge: str) -> str:
    now = int(time.time())
    ticket = secrets.token_urlsafe(32)
    with service._repository._connect() as connection:
        connection.execute("SELECT pg_advisory_xact_lock(72201, hashtext(?))", (subject,))
        user = connection.execute(
            """SELECT users.id, is_active, is_admin FROM google_identities
               JOIN users ON users.id=google_identities.user_id WHERE subject=?""", (subject,),
        ).fetchone()
        if user is None:
            while True:
                username = "google_" + secrets.token_hex(8)
                created = connection.execute(
                    """INSERT INTO users(username,password_hash,created_at) VALUES (?,'',?)
                       ON CONFLICT(username) DO NOTHING RETURNING id""", (username, now),
                ).fetchone()
                if created:
                    break
            user_id = created[0]
            connection.execute("INSERT INTO google_identities(subject,user_id) VALUES (?,?)", (subject,user_id))
        else:
            if not user["is_active"] or user["is_admin"]:
                raise InvalidSessionError
            user_id = user["id"]
        connection.execute("DELETE FROM google_login_tickets WHERE expires_at<=?", (now,))
        connection.execute("INSERT INTO google_login_tickets VALUES (?,?,?,?)",
                           (sha256(ticket.encode()).hexdigest(), user_id, now + 60, challenge))
    return ticket


@router.get("/google/callback")
def google_callback(request: Request, code: str = "", state: str = "",
                    settings: Settings = Depends(google_settings), service: AuthService = Depends(get_auth_service)):
    origin = settings.google_app_url.rstrip("/")
    saved, _, challenge = request.cookies.get(_COOKIE, "").partition(".")
    result = {"google_error": "1"}
    if code and state and saved and challenge and compare_digest(state.encode(), saved.encode()):
        try:
            subject = _google_subject(settings, code, state)
            result = {"google_ticket": _issue_ticket(service, subject, challenge)}
        except InvalidSessionError:
            pass
    response = _redirect(origin + "/?" + urlencode(result))
    response.delete_cookie(_COOKIE, path=_PATH)
    return response


@router.post("/google/redeem", response_model=AuthResponse)
def redeem_google(body: GoogleTicket, _: Settings = Depends(google_settings),
                  service: AuthService = Depends(get_auth_service)):
    try:
        return service.redeem_google_ticket(body.ticket, body.verifier)
    except InvalidSessionError as exc:
        raise HTTPException(401, "Phiên đăng nhập Google đã hết hạn. Hãy thử lại.") from exc
