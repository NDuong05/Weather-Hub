"""Core user, session, and admin-handoff repository composed with domain storage mixins."""
from contextlib import closing, contextmanager
from pathlib import Path
import sqlite3
import time

from psycopg.errors import UniqueViolation

from backend.app.storage import postgres
from backend.app.storage.audit_repository import AuditRepositoryMixin
from backend.app.storage.google_profile_repository import (
    GoogleAccountLinkError,
    GoogleIdentityAlreadyLinkedError,
    GoogleProfileRepositoryMixin,
    derive_username_base,
)
from backend.app.storage.live_schedule_repository import (
    LiveScheduleLimitError,
    LiveScheduleRepositoryMixin,
)
from backend.app.storage.system_settings_repository import (
    DEFAULT_SYSTEM_ANNOUNCEMENT,
    SystemSettingsRepositoryMixin,
)


class UsernameAlreadyExistsError(Exception):
    pass


class AuthRepository(
    SystemSettingsRepositoryMixin,
    LiveScheduleRepositoryMixin,
    AuditRepositoryMixin,
    GoogleProfileRepositoryMixin,
):
    def __init__(self, db_path: Path) -> None:
        self._db_path = Path(db_path)
        if postgres.configured():
            postgres.pool()
            return
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT NOT NULL COLLATE NOCASE UNIQUE,
                    password_hash TEXT NOT NULL,
                    is_admin INTEGER NOT NULL DEFAULT 0,
                    is_active INTEGER NOT NULL DEFAULT 1,
                    created_at INTEGER NOT NULL,
                    last_login_at INTEGER,
                    last_active_at INTEGER,
                    display_name TEXT,
                    avatar_url TEXT
                );
                CREATE TABLE IF NOT EXISTS google_identities (
                    subject TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL UNIQUE REFERENCES users(id) ON DELETE CASCADE,
                    email TEXT,
                    linked_at INTEGER
                );
                CREATE TABLE IF NOT EXISTS google_login_tickets (
                    ticket_hash TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    expires_at INTEGER NOT NULL,
                    browser_challenge TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS google_link_intents (
                    intent_hash TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    mode TEXT NOT NULL CHECK (mode IN ('link', 'change')),
                    state_hash TEXT,
                    expires_at INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS auth_sessions (
                    token_hash TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    created_at INTEGER NOT NULL,
                    expires_at INTEGER NOT NULL,
                    revoked_at INTEGER
                );
                CREATE INDEX IF NOT EXISTS ix_auth_sessions_user_id
                    ON auth_sessions(user_id);
                CREATE TABLE IF NOT EXISTS admin_handoffs (
                    ticket_hash TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    expires_at INTEGER NOT NULL,
                    consumed_at INTEGER
                );
                CREATE TABLE IF NOT EXISTS admin_audit_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    actor_user_id INTEGER,
                    actor_username TEXT NOT NULL,
                    action TEXT NOT NULL,
                    target_type TEXT NOT NULL,
                    target_id TEXT NOT NULL,
                    detail TEXT NOT NULL DEFAULT '',
                    created_at INTEGER NOT NULL
                );
                CREATE INDEX IF NOT EXISTS ix_admin_audit_logs_created_at
                    ON admin_audit_logs(created_at DESC);
                CREATE TABLE IF NOT EXISTS system_settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated_at INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS system_notifications (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    message TEXT NOT NULL,
                    level TEXT NOT NULL DEFAULT 'info' CHECK (level IN ('info', 'warning', 'maintenance')),
                    category TEXT NOT NULL DEFAULT 'announcement' CHECK (category IN ('announcement', 'changelog')),
                    pinned INTEGER NOT NULL DEFAULT 0,
                    is_active INTEGER NOT NULL DEFAULT 1,
                    author_username TEXT NOT NULL DEFAULT 'admin',
                    recipient_user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
                    source TEXT NOT NULL DEFAULT 'manual' CHECK (source IN ('manual', 'system')),
                    event_type TEXT,
                    created_at INTEGER NOT NULL
                );
                CREATE INDEX IF NOT EXISTS ix_system_notifications_order
                    ON system_notifications(pinned DESC, created_at DESC, id DESC);
                CREATE INDEX IF NOT EXISTS ix_system_notifications_active_order
                    ON system_notifications(is_active, pinned DESC, created_at DESC, id DESC);
                CREATE TABLE IF NOT EXISTS notification_reads (
                    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    notification_id INTEGER NOT NULL REFERENCES system_notifications(id) ON DELETE CASCADE,
                    read_at INTEGER NOT NULL,
                    PRIMARY KEY (user_id, notification_id)
                );
                CREATE INDEX IF NOT EXISTS ix_notification_reads_notification_id
                    ON notification_reads(notification_id);
                CREATE TABLE IF NOT EXISTS collection_live_schedules (
                    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    collection_id TEXT NOT NULL,
                    place_name TEXT NOT NULL,
                    enabled INTEGER NOT NULL DEFAULT 0,
                    requested_interval_hours INTEGER NOT NULL DEFAULT 1
                        CHECK (requested_interval_hours IN (1, 3, 6, 24)),
                    last_refreshed_at TEXT,
                    disabled_reason TEXT,
                    updated_at INTEGER NOT NULL,
                    PRIMARY KEY (user_id, collection_id)
                );
                """
            )
            connection.execute("BEGIN IMMEDIATE")
            columns = {row[1] for row in connection.execute("PRAGMA table_info(users)")}
            if "is_admin" not in columns:
                connection.execute("ALTER TABLE users ADD COLUMN is_admin INTEGER NOT NULL DEFAULT 0")
            if "is_active" not in columns:
                connection.execute("ALTER TABLE users ADD COLUMN is_active INTEGER NOT NULL DEFAULT 1")
            if "last_login_at" not in columns:
                connection.execute("ALTER TABLE users ADD COLUMN last_login_at INTEGER")
            if "last_active_at" not in columns:
                connection.execute("ALTER TABLE users ADD COLUMN last_active_at INTEGER")
            if "display_name" not in columns:
                connection.execute("ALTER TABLE users ADD COLUMN display_name TEXT")
            if "avatar_url" not in columns:
                connection.execute("ALTER TABLE users ADD COLUMN avatar_url TEXT")
            notif_columns = {row[1] for row in connection.execute("PRAGMA table_info(system_notifications)")}
            if "recipient_user_id" not in notif_columns:
                connection.execute("ALTER TABLE system_notifications ADD COLUMN recipient_user_id INTEGER REFERENCES users(id) ON DELETE CASCADE")
            if "source" not in notif_columns:
                connection.execute("ALTER TABLE system_notifications ADD COLUMN source TEXT NOT NULL DEFAULT 'manual'")
            if "event_type" not in notif_columns:
                connection.execute("ALTER TABLE system_notifications ADD COLUMN event_type TEXT")
            connection.execute(
                """CREATE INDEX IF NOT EXISTS ix_system_notifications_recipient_order
                   ON system_notifications(recipient_user_id, is_active, pinned DESC, created_at DESC, id DESC)"""
            )

    @contextmanager
    def _connect(self):
        if postgres.configured():
            with postgres.session(self._db_path) as connection:
                yield connection
            return
        with closing(sqlite3.connect(self._db_path, timeout=10)) as connection:
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA foreign_keys = ON")
            with connection:
                yield connection

    def create_user(self, username: str, password_hash: str, created_at: int, *, is_admin: bool = False) -> int:
        try:
            with self._connect() as connection:
                cursor = connection.execute(
                    "INSERT INTO users(username, password_hash, created_at, is_admin) VALUES (?, ?, ?, ?) RETURNING id",
                    (username, password_hash, created_at, is_admin),
                )
                return int(cursor.fetchone()[0])
        except (sqlite3.IntegrityError, UniqueViolation) as exc:
            raise UsernameAlreadyExistsError from exc

    def record_activity(self, user_id: int, now: int) -> None:
        with self._connect() as connection:
            self._record_activity(connection, user_id, now)

    def _record_activity(self, connection, user_id, now):
        # Persist expiry before a returning user can reset the inactivity clock.
        self._expire_live(connection, now, user_id)
        connection.execute(
            "UPDATE users SET last_active_at = ? WHERE id = ? AND COALESCE(last_active_at, 0) < ?",
            (now, user_id, now),
        )

    def get_user_by_username(self, username: str) -> dict | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT id, username, password_hash, is_admin, is_active FROM users WHERE username = ?",
                (username,),
            ).fetchone()
        return dict(row) if row else None

    def ensure_admin(self, username: str, password_hash: str, created_at: int) -> None:
        with self._connect() as connection:
            connection.execute(
                "INSERT INTO users(username,password_hash,is_admin,is_active,created_at) VALUES(?,?,1,1,?) ON CONFLICT(username) DO UPDATE SET is_admin=1,is_active=1",
                (username, password_hash, created_at),
            )

    def update_user_password(self, username: str, password_hash: str) -> None:
        with self._connect() as connection:
            connection.execute("UPDATE users SET password_hash=? WHERE username=?", (password_hash, username))
            connection.execute(
                """UPDATE admin_handoffs SET consumed_at = COALESCE(consumed_at, ?)
                   WHERE user_id = (SELECT id FROM users WHERE username = ?) AND consumed_at IS NULL""",
                (int(time.time()), username),
            )

    def list_users(self) -> list[dict]:
        with self._connect() as connection:
            return [dict(row) for row in connection.execute(
                "SELECT id, username, is_admin, is_active, created_at, last_login_at, last_active_at FROM users ORDER BY id"
            )]

    @staticmethod
    def _revoke_user_sessions(connection, user_id: int, now: int) -> int:
        return connection.execute(
            "UPDATE auth_sessions SET revoked_at = ? WHERE user_id = ? AND revoked_at IS NULL",
            (now, user_id),
        ).rowcount

    @staticmethod
    def _revoke_user_handoffs(connection, user_id: int, now: int) -> None:
        connection.execute(
            """UPDATE admin_handoffs SET consumed_at = COALESCE(consumed_at, ?)
               WHERE user_id = ? AND consumed_at IS NULL""",
            (now, user_id),
        )

    def revoke_user_sessions(self, user_id: int, now: int) -> int:
        with self._connect() as connection:
            self._revoke_user_handoffs(connection, user_id, now)
            return self._revoke_user_sessions(connection, user_id, now)

    def reset_user_password(self, user_id: int, password_hash: str, now: int, *, revoke_sessions: bool) -> int | None:
        with self._connect() as connection:
            result = connection.execute("UPDATE users SET password_hash = ? WHERE id = ?", (password_hash, user_id))
            if not result.rowcount:
                return None
            self._revoke_user_handoffs(connection, user_id, now)
            return self._revoke_user_sessions(connection, user_id, now) if revoke_sessions else 0

    def count_active_sessions(self, now: int, user_id: int | None = None) -> int:
        with self._connect() as connection:
            return connection.execute(
                """SELECT COUNT(*) FROM auth_sessions
                   WHERE revoked_at IS NULL AND expires_at > ? AND (? IS NULL OR user_id = ?)""",
                (now, user_id, user_id),
            ).fetchone()[0]

    def active_sessions_by_user(self, now: int) -> dict[int, int]:
        with self._connect() as connection:
            return dict(connection.execute(
                """SELECT user_id, COUNT(*) FROM auth_sessions
                   WHERE revoked_at IS NULL AND expires_at > ? GROUP BY user_id""", (now,),
            ).fetchall())

    def set_user_access(self, user_id: int, *, is_admin: bool | None = None, is_active: bool | None = None) -> bool:
        fields, values = [], []
        if is_admin is not None:
            fields.append("is_admin=?"); values.append(int(is_admin))
        if is_active is not None:
            fields.append("is_active=?"); values.append(int(is_active))
        if not fields:
            return False
        with self._connect() as connection:
            cursor = connection.execute(f"UPDATE users SET {','.join(fields)} WHERE id=?", (*values, user_id))
            if cursor.rowcount and is_active is False:
                now = int(time.time())
                self._revoke_user_sessions(connection, user_id, now)
                self._revoke_user_handoffs(connection, user_id, now)
            return cursor.rowcount > 0

    def delete_user(self, user_id: int) -> dict | None:
        with self._connect() as connection:
            row = connection.execute("SELECT id,username FROM users WHERE id=?", (user_id,)).fetchone()
            if row is None:
                return None
            connection.execute("DELETE FROM users WHERE id=?", (user_id,))
            return dict(row)

    def create_admin_handoff(self, ticket_hash: str, user_id: int, expires_at: int) -> None:
        with self._connect() as connection:
            connection.execute("INSERT INTO admin_handoffs(ticket_hash,user_id,expires_at) VALUES(?,?,?)", (ticket_hash, user_id, expires_at))

    def consume_admin_handoff(self, ticket_hash: str, now: int) -> dict | None:
        with self._connect() as connection:
            cursor = connection.execute(
                "UPDATE admin_handoffs SET consumed_at=? WHERE ticket_hash=? AND consumed_at IS NULL AND expires_at>? AND user_id IN (SELECT id FROM users WHERE is_admin=1 AND is_active=1)",
                (now, ticket_hash, now),
            )
            if cursor.rowcount != 1:
                return None
            row = connection.execute(
                "SELECT users.id,users.username,users.is_admin FROM admin_handoffs JOIN users ON users.id=admin_handoffs.user_id WHERE ticket_hash=? AND consumed_at=?",
                (ticket_hash, now),
            ).fetchone()
        return dict(row) if row else None

    def list_user_ids(self) -> list[int]:
        with self._connect() as connection:
            rows = connection.execute("SELECT id FROM users ORDER BY id").fetchall()
        return [int(row["id"]) for row in rows]

    def create_session(
        self, token_hash: str, user_id: int, created_at: int, expires_at: int, *,
        record_login: bool = False, verified_password_hash: str | None = None,
    ) -> bool:
        with self._connect() as connection:
            inserted = connection.execute(
                """INSERT INTO auth_sessions(token_hash, user_id, created_at, expires_at)
                   SELECT ?, id, ?, ? FROM users WHERE id = ? AND is_active = 1
                     AND (? IS NULL OR password_hash = ?)""",
                (token_hash, created_at, expires_at, user_id, verified_password_hash, verified_password_hash),
            )
            if not inserted.rowcount:
                return False
            if record_login:
                connection.execute(
                    """UPDATE users SET last_login_at = ?
                       WHERE id = ? AND (last_login_at IS NULL OR last_login_at < ?)""",
                    (created_at, user_id, created_at),
                )
            self._record_activity(connection, user_id, created_at)
            return True

    def get_user_for_session(self, token_hash: str, now: int) -> dict | None:
        with self._connect() as connection:
            row = connection.execute(
                """SELECT u.id, u.username, u.is_admin, u.display_name, u.avatar_url,
                          u.password_hash,
                          g.subject AS google_subject, g.email AS google_email, g.linked_at AS google_linked_at
                   FROM auth_sessions s
                   JOIN users u ON u.id = s.user_id
                   LEFT JOIN google_identities g ON g.user_id = u.id
                   WHERE s.token_hash = ?
                     AND s.revoked_at IS NULL
                     AND u.is_active = 1
                     AND s.expires_at > ?""",
                (token_hash, now),
            ).fetchone()
        if not row:
            return None
        data = dict(row)
        return {
            "id": int(data["id"]),
            "username": data["username"],
            "is_admin": bool(data["is_admin"]),
            "display_name": data["display_name"] or data["username"],
            "avatar_url": data["avatar_url"],
            "has_password": bool(data["password_hash"]),
            "google_linked": data["google_subject"] is not None,
            "google_email": data["google_email"],
            "google_linked_at": int(data["google_linked_at"]) if data["google_linked_at"] is not None else None,
        }

    def revoke_session(self, token_hash: str, revoked_at: int) -> None:
        with self._connect() as connection:
            connection.execute(
                """UPDATE auth_sessions SET revoked_at = ?
                   WHERE token_hash = ? AND revoked_at IS NULL""",
                (revoked_at, token_hash),
            )


__all__ = [
    "AuthRepository",
    "DEFAULT_SYSTEM_ANNOUNCEMENT",
    "GoogleAccountLinkError",
    "GoogleIdentityAlreadyLinkedError",
    "LiveScheduleLimitError",
    "UsernameAlreadyExistsError",
    "derive_username_base",
]
