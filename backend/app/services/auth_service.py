from hashlib import sha256
import secrets
import time

from pwdlib import PasswordHash

from backend.app.storage.auth_repository import (
    AuthRepository,
    GoogleAccountLinkError,
    GoogleIdentityAlreadyLinkedError,
    UsernameAlreadyExistsError,
)


SESSION_LIFETIME_SECONDS = 12 * 60 * 60
_password_hasher = PasswordHash.recommended()


class InvalidCredentialsError(Exception):
    pass


class InvalidSessionError(Exception):
    pass


class AuthService:
    def __init__(self, repository: AuthRepository) -> None:
        self._repository = repository

    @property
    def repository(self) -> AuthRepository:
        """Expose the persistence boundary without leaking the private field name."""
        return self._repository

    def provision_admin(self, username: str, password: str) -> None:
        normalized = username.casefold()
        user = self._repository.get_user_by_username(normalized)
        if user is None:
            self._repository.ensure_admin(normalized, _password_hasher.hash(password), int(time.time()))
        else:
            self._repository.ensure_admin(normalized, user["password_hash"], int(time.time()))

    def set_admin_password(self, username: str, password: str) -> None:
        normalized = username.casefold()
        user = self._repository.get_user_by_username(normalized)
        password_hash = _password_hasher.hash(password)
        if user is None:
            self._repository.ensure_admin(normalized, password_hash, int(time.time()))
        else:
            self._repository.update_user_password(normalized, password_hash)
            self._repository.ensure_admin(normalized, password_hash, int(time.time()))

    def create_admin_handoff(self, user_id: int) -> str:
        ticket = secrets.token_urlsafe(32)
        self._repository.create_admin_handoff(self._token_hash(ticket), user_id, int(time.time()) + 300)
        return ticket

    def redeem_admin_handoff(self, ticket: str) -> dict:
        user = self._repository.consume_admin_handoff(self._token_hash(ticket), int(time.time()))
        if user is None:
            raise InvalidSessionError
        return self._create_session(int(user["id"]), user["username"], int(time.time()))

    def register(self, username: str, password: str) -> dict:
        now = int(time.time())
        normalized_username = username.casefold()
        password_hash = _password_hasher.hash(password)
        user_id = self._repository.create_user(
            normalized_username, password_hash, now
        )
        return self._create_session(user_id, normalized_username, now)

    def admin_create_user(self, username: str, password: str, *, is_admin: bool = False) -> dict:
        now = int(time.time())
        username = username.casefold()
        user_id = self._repository.create_user(username, _password_hasher.hash(password), now, is_admin=is_admin)
        return dict(id=user_id, username=username, is_admin=is_admin, is_active=True,
                    created_at=now, last_login_at=None, last_active_at=None)

    def admin_reset_password(self, user_id: int, password: str, *, revoke_sessions: bool = True) -> int | None:
        return self._repository.reset_user_password(
            user_id, _password_hasher.hash(password), int(time.time()), revoke_sessions=revoke_sessions,
        )

    def login(self, username: str, password: str) -> dict:
        user = self._repository.get_user_by_username(username.casefold())
        if user is None or not user["is_active"] or not user["password_hash"] or not _password_hasher.verify(password, user["password_hash"]):
            raise InvalidCredentialsError
        try:
            return self._create_session(
                int(user["id"]), user["username"], int(time.time()),
                record_login=True, verified_password_hash=user["password_hash"],
            )
        except InvalidSessionError as exc:
            raise InvalidCredentialsError from exc

    def authenticate(self, access_token: str) -> dict:
        now = int(time.time())
        user = self._repository.get_user_for_session(
            self._token_hash(access_token), now
        )
        if user is None:
            raise InvalidSessionError
        return user

    def redeem_google_ticket(self, ticket: str, verifier: str) -> dict:
        now = int(time.time())
        user = self._repository.consume_google_login_ticket(
            self._token_hash(ticket), self._token_hash(verifier), now
        )
        if user is None:
            raise InvalidSessionError
        return self._create_session(int(user["id"]), user["username"], now, record_login=True)

    def issue_google_login_ticket(
        self,
        *,
        subject: str,
        email: str | None,
        display_name: str | None,
        avatar_url: str | None,
        challenge: str,
        reserved_admin_username: str = "admin",
    ) -> str:
        now = int(time.time())
        ticket = secrets.token_urlsafe(32)
        self._repository.find_or_create_google_user_and_issue_ticket(
            subject,
            email=email,
            display_name=display_name,
            avatar_url=avatar_url,
            challenge=challenge,
            ticket_hash=self._token_hash(ticket),
            now=now,
            reserved_admin_username=reserved_admin_username,
        )
        return ticket

    def get_profile(self, user_id: int) -> dict:
        profile = self._repository.get_user_profile(user_id, int(time.time()))
        if profile is None:
            raise InvalidSessionError
        return profile

    def update_profile(
        self,
        user_id: int,
        *,
        display_name: str | None = None,
        username: str | None = None,
        reserved_admin_username: str = "admin",
    ) -> dict:
        record = self._repository.get_user_security_record(user_id)
        if record is None or not record["is_active"]:
            raise InvalidSessionError
        next_username: str | None = None
        if username is not None:
            normalized = username.casefold()
            if normalized != record["username"].casefold():
                if record["is_admin"]:
                    raise GoogleAccountLinkError("admin_username_locked", "Không thể đổi tên đăng nhập của tài khoản quản trị viên.")
                if normalized == (reserved_admin_username or "admin").casefold():
                    raise UsernameAlreadyExistsError
                next_username = normalized
        next_display = display_name.strip() if display_name is not None else None
        if next_display is not None or next_username is not None:
            self._repository.update_user_profile(
                user_id,
                display_name=next_display,
                username=next_username,
            )
        return self.get_profile(user_id)

    def change_or_set_password(
        self,
        user_id: int,
        *,
        current_password: str | None,
        new_password: str,
        current_access_token: str,
        revoke_other_sessions: bool = True,
    ) -> int:
        record = self._repository.get_user_security_record(user_id)
        if record is None or not record["is_active"]:
            raise InvalidSessionError
        had_password = bool(record["password_hash"])
        if had_password:
            if not current_password or not _password_hasher.verify(current_password, record["password_hash"]):
                raise InvalidCredentialsError
        new_hash = _password_hasher.hash(new_password)
        now = int(time.time())
        revoked = self._repository.update_password_by_user_id(
            user_id,
            new_hash,
            now,
            keep_token_hash=self._token_hash(current_access_token),
            revoke_other_sessions=revoke_other_sessions,
        )
        suffix = f" Đồng thời đã đăng xuất {revoked} phiên trên thiết bị khác." if revoked > 0 else ""
        self._repository.create_system_notification(
            user_id,
            title="Mật khẩu tài khoản đã được thay đổi" if had_password else "Đã thiết lập mật khẩu đăng nhập",
            message=(
                f"Mật khẩu đăng nhập trên tài khoản của bạn vừa được {'thay đổi' if had_password else 'thiết lập'}."
                f"{suffix} Nếu không phải bạn thực hiện, hãy đổi mật khẩu ngay."
            ),
            level="info",
            event_type="security_password_changed",
            now=now,
        )
        return revoked

    def revoke_other_sessions(self, user_id: int, current_access_token: str) -> int:
        now = int(time.time())
        revoked = self._repository.revoke_other_sessions(
            user_id, self._token_hash(current_access_token), now
        )
        if revoked > 0:
            self._repository.create_system_notification(
                user_id,
                title="Đã đăng xuất các thiết bị khác",
                message=f"Bạn đã thu hồi {revoked} phiên đăng nhập trên các thiết bị khác.",
                level="info",
                event_type="security_sessions_revoked",
                now=now,
            )
        return revoked

    def prepare_google_link(
        self,
        user_id: int,
        *,
        mode: str,
        current_password: str | None = None,
    ) -> str:
        record = self._repository.get_user_security_record(user_id)
        if record is None or not record["is_active"]:
            raise InvalidSessionError
        if record["is_admin"]:
            raise GoogleAccountLinkError("admin_not_allowed", "Tài khoản quản trị viên không dùng liên kết Google.")
        has_google = record["google_subject"] is not None
        if mode == "link" and has_google:
            raise GoogleAccountLinkError("already_has_google", "Tài khoản này đã liên kết Google. Hãy dùng chức năng Đổi tài khoản Google.")
        if mode == "change" and not has_google:
            raise GoogleAccountLinkError("not_linked", "Tài khoản chưa có liên kết Google để thay đổi.")
        if mode == "change" and record["password_hash"]:
            if not current_password or not _password_hasher.verify(current_password, record["password_hash"]):
                raise InvalidCredentialsError
        now = int(time.time())
        intent = secrets.token_urlsafe(32)
        self._repository.create_google_link_intent(
            self._token_hash(intent), user_id, mode, now + 120, now
        )
        return intent

    def start_google_link(self, intent: str, state: str) -> bool:
        now = int(time.time())
        row = self._repository.activate_google_link_intent(
            self._token_hash(intent), self._token_hash(state), now + 600, now
        )
        return row is not None

    def complete_google_link(
        self,
        state: str,
        *,
        subject: str,
        email: str | None,
        display_name: str | None,
        avatar_url: str | None,
    ) -> str:
        now = int(time.time())
        outcome, user_id = self._repository.complete_google_link(
            self._token_hash(state),
            subject,
            email=email,
            display_name=display_name,
            avatar_url=avatar_url,
            now=now,
        )
        account_label = f" ({email})" if email else ""
        if outcome == "linked":
            self._repository.create_system_notification(
                user_id,
                title="Đã liên kết tài khoản Google",
                message=f"Tài khoản Google{account_label} vừa được liên kết với tài khoản Weather Hub của bạn.",
                level="info",
                event_type="security_google_linked",
                now=now,
            )
        elif outcome == "changed":
            self._repository.create_system_notification(
                user_id,
                title="Đã đổi tài khoản Google liên kết",
                message=f"Liên kết Google trên tài khoản của bạn đã được chuyển sang tài khoản Google mới{account_label}. Toàn bộ dữ liệu của bạn được giữ nguyên.",
                level="info",
                event_type="security_google_changed",
                now=now,
            )
        return outcome

    def unlink_google(self, user_id: int, *, current_password: str) -> dict:
        record = self._repository.get_user_security_record(user_id)
        if record is None or not record["is_active"]:
            raise InvalidSessionError
        if record["is_admin"]:
            raise GoogleAccountLinkError("admin_not_allowed", "Tài khoản quản trị viên không dùng liên kết Google.")
        if record["google_subject"] is None:
            raise GoogleAccountLinkError("not_linked", "Tài khoản này hiện chưa liên kết Google.")
        if not record["password_hash"]:
            raise GoogleAccountLinkError(
                "password_required",
                "Hãy tạo mật khẩu đăng nhập trước khi gỡ liên kết Google để tránh mất quyền truy cập tài khoản.",
            )
        if not _password_hasher.verify(current_password, record["password_hash"]):
            raise InvalidCredentialsError
        old_email = record.get("google_email")
        self._repository.unlink_google_identity(user_id)
        email_label = f" ({old_email})" if old_email else ""
        self._repository.create_system_notification(
            user_id,
            title="Đã gỡ liên kết tài khoản Google",
            message=f"Tài khoản Google{email_label} đã được gỡ khỏi tài khoản Weather Hub của bạn. Bạn vẫn đăng nhập bình thường bằng tên đăng nhập và mật khẩu.",
            level="warning",
            event_type="security_google_unlinked",
        )
        return self.get_profile(user_id)

    def logout(self, access_token: str) -> None:
        self._repository.revoke_session(
            self._token_hash(access_token), int(time.time())
        )

    def get_system_announcement(self) -> dict:
        return self._repository.get_system_announcement()

    def get_notification_feed(self, *, user_id: int | None = None) -> dict:
        return self._repository.get_notification_feed(user_id=user_id)

    def mark_notifications_read(self, user_id: int, notification_ids: list[int] | None = None) -> int:
        return self._repository.mark_notifications_read(user_id, notification_ids)

    def list_live_schedules(self, now: int | None = None, *, active_only: bool = False, user_id: int | None = None) -> list[dict]:
        return self._repository.list_live_schedules(
            int(time.time()) if now is None else now, active_only=active_only, user_id=user_id,
        )

    def get_live_schedule(self, user_id: int, collection_id: str, now: int | None = None) -> dict:
        return self._repository.get_live_schedule(
            user_id, collection_id, int(time.time()) if now is None else now,
        )

    def update_live_schedule(
        self, user_id: int, collection_id: str, place_name: str,
        enabled: bool, interval_hours: int, now: int | None = None,
    ) -> dict:
        return self._repository.update_live_schedule(
            user_id, collection_id, place_name, enabled, interval_hours,
            int(time.time()) if now is None else now,
        )

    def delete_live_schedule(self, user_id: int, collection_id: str) -> None:
        self._repository.delete_live_schedule(user_id, collection_id)

    def _create_session(self, user_id: int, username: str, now: int, *, record_login: bool = False,
                        verified_password_hash: str | None = None) -> dict:
        access_token = secrets.token_urlsafe(32)
        expires_at = now + SESSION_LIFETIME_SECONDS
        created = self._repository.create_session(
            self._token_hash(access_token), user_id, now, expires_at,
            record_login=record_login, verified_password_hash=verified_password_hash,
        )
        if not created:
            raise InvalidSessionError
        return {
            "access_token": access_token,
            "token_type": "bearer",
            "username": username,
            "expires_at": expires_at,
            "is_admin": bool((self._repository.get_user_by_username(username) or {}).get("is_admin", False)),
        }

    @staticmethod
    def _token_hash(access_token: str) -> str:
        return sha256(access_token.encode("utf-8")).hexdigest()
