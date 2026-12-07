"""User profile and Google OAuth identity/linking persistence mixin."""
from __future__ import annotations

import re
import secrets
import sqlite3
import unicodedata

from psycopg.errors import UniqueViolation

from backend.app.storage import postgres


class GoogleIdentityAlreadyLinkedError(Exception):
    """Raised when a Google subject is already attached to a different user."""


class GoogleAccountLinkError(Exception):
    """Raised for invalid Google link/change/unlink state transitions."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def derive_username_base(
    display_name: str | None,
    email: str | None = None,
    *,
    reserved: str = "admin",
) -> str:
    """Turn a Google display name or email local-part into a clean ASCII username base."""
    candidates = []
    if display_name and display_name.strip():
        candidates.append(display_name.strip())
    if email and "@" in email:
        candidates.append(email.split("@", 1)[0].strip())

    reserved_cf = (reserved or "admin").casefold()
    for raw in candidates:
        mapped = raw.replace("đ", "d").replace("Đ", "D")
        ascii_text = unicodedata.normalize("NFKD", mapped).encode("ascii", "ignore").decode("ascii")
        ascii_text = ascii_text.lower()
        slug = re.sub(r"[^a-z0-9._-]+", "", ascii_text)
        slug = re.sub(r"[._-]{2,}", ".", slug).strip("._-")
        if len(slug) > 24:
            slug = slug[:24].rstrip("._-")
        if len(slug) >= 3 and slug.casefold() != reserved_cf:
            return slug
    return "user"


def _is_postgres_active() -> bool:
    try:
        return bool(postgres.configured())
    except ValueError:
        return False


class GoogleProfileRepositoryMixin:
    def _advisory_lock_subject(self, connection, subject: str) -> None:
        if _is_postgres_active():
            connection.execute("SELECT pg_advisory_xact_lock(72201, hashtext(?))", (subject,))

    def get_user_profile(self, user_id: int, now: int) -> dict | None:
        with self._connect() as connection:
            row = connection.execute(
                """SELECT u.id, u.username, u.display_name, u.avatar_url,
                          u.password_hash, u.is_admin, u.is_active,
                          u.created_at, u.last_login_at,
                          g.subject AS google_subject,
                          g.email AS google_email,
                          g.linked_at AS google_linked_at
                   FROM users u
                   LEFT JOIN google_identities g ON g.user_id = u.id
                   WHERE u.id = ?""",
                (user_id,),
            ).fetchone()
            if row is None:
                return None
            sessions_row = connection.execute(
                """SELECT COUNT(*) FROM auth_sessions
                   WHERE user_id = ? AND revoked_at IS NULL AND expires_at > ?""",
                (user_id, now),
            ).fetchone()
        data = dict(row)
        return {
            "id": int(data["id"]),
            "username": data["username"],
            "display_name": data["display_name"] or data["username"],
            "avatar_url": data["avatar_url"],
            "is_admin": bool(data["is_admin"]),
            "is_active": bool(data["is_active"]),
            "has_password": bool(data["password_hash"]),
            "google_linked": data["google_subject"] is not None,
            "google_email": data["google_email"],
            "google_linked_at": int(data["google_linked_at"]) if data["google_linked_at"] is not None else None,
            "created_at": int(data["created_at"]) if data["created_at"] is not None else None,
            "last_login_at": int(data["last_login_at"]) if data["last_login_at"] is not None else None,
            "active_sessions": int(sessions_row[0]) if sessions_row else 0,
        }

    def get_user_security_record(self, user_id: int) -> dict | None:
        with self._connect() as connection:
            row = connection.execute(
                """SELECT u.id, u.username, u.password_hash, u.is_admin, u.is_active,
                          u.display_name, u.avatar_url,
                          g.subject AS google_subject, g.email AS google_email, g.linked_at AS google_linked_at
                   FROM users u
                   LEFT JOIN google_identities g ON g.user_id = u.id
                   WHERE u.id = ?""",
                (user_id,),
            ).fetchone()
        return dict(row) if row else None

    def update_user_profile(
        self,
        user_id: int,
        *,
        display_name: str | None = None,
        username: str | None = None,
    ) -> bool:
        from backend.app.storage.auth_repository import UsernameAlreadyExistsError

        fields: list[str] = []
        values: list[object] = []
        if display_name is not None:
            fields.append("display_name = ?")
            values.append(display_name)
        if username is not None:
            fields.append("username = ?")
            values.append(username)
        if not fields:
            return False
        try:
            with self._connect() as connection:
                cursor = connection.execute(
                    f"UPDATE users SET {', '.join(fields)} WHERE id = ?",
                    (*values, user_id),
                )
                return cursor.rowcount > 0
        except (sqlite3.IntegrityError, UniqueViolation) as exc:
            raise UsernameAlreadyExistsError from exc

    def update_password_by_user_id(
        self,
        user_id: int,
        password_hash: str,
        now: int,
        *,
        keep_token_hash: str | None = None,
        revoke_other_sessions: bool = True,
    ) -> int:
        with self._connect() as connection:
            cursor = connection.execute(
                "UPDATE users SET password_hash = ? WHERE id = ?",
                (password_hash, user_id),
            )
            if not cursor.rowcount:
                return 0
            self._revoke_user_handoffs(connection, user_id, now)
            if not revoke_other_sessions:
                return 0
            if keep_token_hash:
                return connection.execute(
                    """UPDATE auth_sessions SET revoked_at = ?
                       WHERE user_id = ? AND revoked_at IS NULL AND token_hash != ?""",
                    (now, user_id, keep_token_hash),
                ).rowcount
            return self._revoke_user_sessions(connection, user_id, now)

    def revoke_other_sessions(self, user_id: int, keep_token_hash: str, now: int) -> int:
        with self._connect() as connection:
            return connection.execute(
                """UPDATE auth_sessions SET revoked_at = ?
                   WHERE user_id = ? AND revoked_at IS NULL AND token_hash != ?""",
                (now, user_id, keep_token_hash),
            ).rowcount

    def find_or_create_google_user_and_issue_ticket(
        self,
        subject: str,
        *,
        email: str | None,
        display_name: str | None,
        avatar_url: str | None,
        challenge: str,
        ticket_hash: str,
        now: int,
        reserved_admin_username: str = "admin",
    ) -> tuple[int, bool]:
        with self._connect() as connection:
            self._advisory_lock_subject(connection, subject)
            user = connection.execute(
                """SELECT u.id, u.is_active, u.is_admin, u.display_name, u.avatar_url, g.email
                   FROM google_identities g
                   JOIN users u ON u.id = g.user_id
                   WHERE g.subject = ?""",
                (subject,),
            ).fetchone()
            created_new = False
            if user is None:
                base = derive_username_base(display_name, email, reserved=reserved_admin_username)
                user_id = self._insert_unique_google_user(
                    connection,
                    base=base,
                    display_name=display_name,
                    avatar_url=avatar_url,
                    now=now,
                    reserved_admin_username=reserved_admin_username,
                )
                connection.execute(
                    "INSERT INTO google_identities(subject, user_id, email, linked_at) VALUES (?, ?, ?, ?)",
                    (subject, user_id, email, now),
                )
                created_new = True
            else:
                if not user["is_active"]:
                    raise GoogleAccountLinkError("account_disabled", "Tài khoản này đã bị vô hiệu hóa.")
                if user["is_admin"]:
                    raise GoogleAccountLinkError("admin_not_allowed", "Tài khoản quản trị viên không dùng đăng nhập Google.")
                user_id = int(user["id"])
                if email and email != user["email"]:
                    connection.execute(
                        "UPDATE google_identities SET email = ? WHERE subject = ?",
                        (email, subject),
                    )
                if avatar_url and not user["avatar_url"]:
                    connection.execute(
                        "UPDATE users SET avatar_url = ? WHERE id = ?",
                        (avatar_url, user_id),
                    )
                if display_name and not user["display_name"]:
                    connection.execute(
                        "UPDATE users SET display_name = ? WHERE id = ?",
                        (display_name, user_id),
                    )
            connection.execute("DELETE FROM google_login_tickets WHERE expires_at <= ?", (now,))
            connection.execute(
                "INSERT INTO google_login_tickets(ticket_hash, user_id, expires_at, browser_challenge) VALUES (?, ?, ?, ?)",
                (ticket_hash, user_id, now + 60, challenge),
            )
        return user_id, created_new

    @staticmethod
    def _insert_unique_google_user(
        connection,
        *,
        base: str,
        display_name: str | None,
        avatar_url: str | None,
        now: int,
        reserved_admin_username: str,
    ) -> int:
        reserved_cf = (reserved_admin_username or "admin").casefold()
        candidates = [base] + [f"{base}{idx}" for idx in range(2, 20)]
        for candidate in candidates:
            if candidate.casefold() == reserved_cf or len(candidate) > 32:
                continue
            created = connection.execute(
                """INSERT INTO users(username, password_hash, created_at, display_name, avatar_url)
                   VALUES (?, '', ?, ?, ?)
                   ON CONFLICT(username) DO NOTHING RETURNING id""",
                (candidate, now, display_name or candidate, avatar_url),
            ).fetchone()
            if created:
                return int(created[0])
        while True:
            fallback = f"{base[:22]}_{secrets.token_hex(4)}"
            created = connection.execute(
                """INSERT INTO users(username, password_hash, created_at, display_name, avatar_url)
                   VALUES (?, '', ?, ?, ?)
                   ON CONFLICT(username) DO NOTHING RETURNING id""",
                (fallback, now, display_name or fallback, avatar_url),
            ).fetchone()
            if created:
                return int(created[0])

    def consume_google_login_ticket(self, ticket_hash: str, challenge_hash: str, now: int) -> dict | None:
        with self._connect() as connection:
            result = connection.execute(
                """DELETE FROM google_login_tickets
                   WHERE ticket_hash = ? AND expires_at > ? AND browser_challenge = ?
                   RETURNING user_id""",
                (ticket_hash, now, challenge_hash),
            ).fetchone()
            if not result:
                return None
            user = connection.execute(
                "SELECT id, username FROM users WHERE id = ? AND is_active = 1 AND is_admin = 0",
                (result[0],),
            ).fetchone()
        return dict(user) if user else None

    def create_google_link_intent(
        self, intent_hash: str, user_id: int, mode: str, expires_at: int, now: int
    ) -> None:
        with self._connect() as connection:
            connection.execute("DELETE FROM google_link_intents WHERE expires_at <= ?", (now,))
            connection.execute(
                "DELETE FROM google_link_intents WHERE user_id = ? AND state_hash IS NULL",
                (user_id,),
            )
            connection.execute(
                "INSERT INTO google_link_intents(intent_hash, user_id, mode, state_hash, expires_at) VALUES (?, ?, ?, NULL, ?)",
                (intent_hash, user_id, mode, expires_at),
            )

    def activate_google_link_intent(
        self, intent_hash: str, state_hash: str, expires_at: int, now: int
    ) -> dict | None:
        with self._connect() as connection:
            connection.execute("DELETE FROM google_link_intents WHERE expires_at <= ?", (now,))
            row = connection.execute(
                """UPDATE google_link_intents
                   SET state_hash = ?, expires_at = ?
                   WHERE intent_hash = ? AND state_hash IS NULL AND expires_at > ?
                   RETURNING user_id, mode""",
                (state_hash, expires_at, intent_hash, now),
            ).fetchone()
        return dict(row) if row else None

    def complete_google_link(
        self,
        state_hash: str,
        subject: str,
        *,
        email: str | None,
        display_name: str | None,
        avatar_url: str | None,
        now: int,
    ) -> tuple[str, int]:
        with self._connect() as connection:
            self._advisory_lock_subject(connection, subject)
            intent = connection.execute(
                """DELETE FROM google_link_intents
                   WHERE state_hash = ? AND expires_at > ?
                   RETURNING user_id, mode""",
                (state_hash, now),
            ).fetchone()
            if intent is None:
                raise GoogleAccountLinkError("expired", "Phiên liên kết Google đã hết hạn. Hãy thử lại.")
            user_id = int(intent["user_id"])
            mode = str(intent["mode"])

            user = connection.execute(
                "SELECT id, is_active, is_admin, display_name, avatar_url FROM users WHERE id = ?",
                (user_id,),
            ).fetchone()
            if user is None or not user["is_active"]:
                raise GoogleAccountLinkError("account_disabled", "Tài khoản không còn hoạt động.")
            if user["is_admin"]:
                raise GoogleAccountLinkError("admin_not_allowed", "Tài khoản quản trị viên không thể liên kết Google.")

            existing_subject = connection.execute(
                "SELECT user_id FROM google_identities WHERE subject = ?",
                (subject,),
            ).fetchone()
            if existing_subject is not None:
                if int(existing_subject["user_id"]) != user_id:
                    raise GoogleIdentityAlreadyLinkedError("Tài khoản Google này đã được liên kết với một tài khoản khác.")
                connection.execute(
                    "UPDATE google_identities SET email = COALESCE(?, email), linked_at = COALESCE(linked_at, ?) WHERE subject = ?",
                    (email, now, subject),
                )
                if avatar_url:
                    connection.execute("UPDATE users SET avatar_url = ? WHERE id = ?", (avatar_url, user_id))
                return "same", user_id

            current_link = connection.execute(
                "SELECT subject FROM google_identities WHERE user_id = ?",
                (user_id,),
            ).fetchone()
            if mode == "link":
                if current_link is not None:
                    raise GoogleAccountLinkError("already_has_google", "Tài khoản này đã liên kết Google. Hãy dùng chức năng Đổi tài khoản Google.")
                connection.execute(
                    "INSERT INTO google_identities(subject, user_id, email, linked_at) VALUES (?, ?, ?, ?)",
                    (subject, user_id, email, now),
                )
                if display_name and not user["display_name"]:
                    connection.execute("UPDATE users SET display_name = ? WHERE id = ?", (display_name, user_id))
                if avatar_url and not user["avatar_url"]:
                    connection.execute("UPDATE users SET avatar_url = ? WHERE id = ?", (avatar_url, user_id))
                return "linked", user_id

            # mode == "change": atomically swap Google identity while preserving user_id & all data
            if current_link is None:
                raise GoogleAccountLinkError("not_linked", "Tài khoản chưa liên kết Google để thay đổi.")
            connection.execute("DELETE FROM google_identities WHERE user_id = ?", (user_id,))
            connection.execute(
                "INSERT INTO google_identities(subject, user_id, email, linked_at) VALUES (?, ?, ?, ?)",
                (subject, user_id, email, now),
            )
            if avatar_url:
                connection.execute("UPDATE users SET avatar_url = ? WHERE id = ?", (avatar_url, user_id))
            return "changed", user_id

    def unlink_google_identity(self, user_id: int) -> bool:
        with self._connect() as connection:
            cursor = connection.execute(
                "DELETE FROM google_identities WHERE user_id = ?",
                (user_id,),
            )
            return cursor.rowcount > 0
