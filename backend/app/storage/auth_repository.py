from collections import Counter
from contextlib import closing, contextmanager
from datetime import UTC, datetime, timedelta
import json
from pathlib import Path
from backend.app.storage import postgres

import secrets
import sqlite3
from psycopg.errors import UniqueViolation
import time

from backend.app.ai.config import DEFAULT_MAX_OUTPUT_TOKENS, DEFAULT_TIMEOUT_SECONDS
from backend.app.ai.db_tools import GUIDES
from backend.app.ai.project_knowledge import CARDS
from backend.app.domain.live_refresh import (
    DEFAULT_LIVE_INTERVAL_HOURS,
    INACTIVE_AFTER_SECONDS,
    MAX_ACTIVE_LIVE_SCHEDULES,
    adaptive_backoff,
)
from backend.app.domain.time_utils import VIETNAM_TIMEZONE


class UsernameAlreadyExistsError(Exception):
    pass


class LiveScheduleLimitError(Exception):
    pass


def _live_state(row, now):
    state = adaptive_backoff(
        row["requested_interval_hours"], now - row["activity_at"],
        bool(row["enabled"]), row["disabled_reason"],
    )
    return {
        "enabled": state.effective_enabled,
        "requested_interval_hours": row["requested_interval_hours"],
        "effective_interval_hours": state.effective_interval_hours,
        "backed_off": state.backed_off,
        "disabled_reason": state.disabled_reason,
        "last_refreshed_at": row["last_refreshed_at"],
    }


_LIVE_ROWS = """
    SELECT schedules.*, users.username, users.is_active,
           COALESCE(users.last_active_at, users.last_login_at, users.created_at) AS activity_at
    FROM collection_live_schedules AS schedules JOIN users ON users.id = schedules.user_id
"""

DEFAULT_ERA_POLICY = {
    "enabled": True, "hourly_limit": 20, "provider_preset": "default",
    "base_url": "", "model": "", "reasoning_effort": "", "api_key_override": "",
    "max_output_tokens": DEFAULT_MAX_OUTPUT_TOKENS, "timeout_seconds": DEFAULT_TIMEOUT_SECONDS,
    "allow_db_tools": True, "allow_ui_actions": True, "admin_note": "",
    "system_prompt_override": "", "guides_override": {},
}
_BUILTIN_ERA_CARDS = {card["id"]: card for card in CARDS}
DEFAULT_SYSTEM_ANNOUNCEMENT = {"enabled": False, "level": "info", "message": ""}
_NOTIFICATION_ORDER = "pinned DESC, created_at DESC, id DESC"
_NOTIFICATION_READ = """EXISTS (
    SELECT 1 FROM notification_reads AS reads
    WHERE reads.user_id = :user_id AND reads.notification_id = notifications.id
)"""
_ERA_REQUEST_COUNT = "SELECT COUNT(*) FROM era_usage_logs WHERE user_id = ? AND created_at >= ?"
_ERA_IN_PROGRESS = "in_progress"


def era_key_metadata(policy: dict) -> dict:
    key = policy.get("api_key_override") or ""
    masked = ""
    if key:
        masked = f"{key[:3]}...{key[-4:]}" if len(key) > 7 else "••••"
    return {"has_api_key_override": bool(key), "api_key_masked": masked}


def public_era_policy(policy: dict) -> dict:
    return {
        **{name: policy[name] for name in DEFAULT_ERA_POLICY if name != "api_key_override"},
        **era_key_metadata(policy),
    }


def _notification_dict(row: sqlite3.Row) -> dict:
    result = dict(row)
    for field in ("pinned", "is_active", "is_read"):
        if field in result:
            result[field] = bool(result[field])
    return result


def _era_knowledge_card(card_id: str, row: sqlite3.Row | None = None) -> dict:
    builtin = _BUILTIN_ERA_CARDS.get(card_id)
    content = dict(row) if row is not None else dict(_BUILTIN_ERA_CARDS[card_id])
    return {
        **content,
        "is_builtin": builtin is not None,
        "is_active": bool(content.get("is_active", True)),
        "customized": row is not None,
        "references": list(builtin["references"]) if builtin else [],
    }


class AuthRepository:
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
                    last_login_at INTEGER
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
                CREATE TABLE IF NOT EXISTS era_knowledge_cards (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    keywords TEXT NOT NULL,
                    summary TEXT NOT NULL,
                    is_active INTEGER NOT NULL DEFAULT 1,
                    is_builtin INTEGER NOT NULL DEFAULT 0,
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
                CREATE TABLE IF NOT EXISTS era_usage_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER,
                    username TEXT NOT NULL,
                    latency_ms INTEGER NOT NULL DEFAULT 0,
                    ok INTEGER NOT NULL DEFAULT 1,
                    error TEXT,
                    created_at INTEGER NOT NULL
                );
                CREATE INDEX IF NOT EXISTS ix_era_usage_logs_user_created_at
                    ON era_usage_logs(user_id, created_at DESC);
                CREATE INDEX IF NOT EXISTS ix_era_usage_logs_created_at
                    ON era_usage_logs(created_at DESC);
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

    def get_system_setting(self, key: str, default: str | None = None) -> str | None:
        with self._connect() as connection:
            row = connection.execute("SELECT value FROM system_settings WHERE key = ?", (key,)).fetchone()
        return row["value"] if row is not None else default

    def set_system_setting(self, key: str, value: str, now: int) -> None:
        with self._connect() as connection:
            self._upsert_system_setting(connection, key, value, now)

    @staticmethod
    def _upsert_system_setting(connection, key: str, value: str, now: int) -> None:
        connection.execute(
            """INSERT INTO system_settings(key, value, updated_at) VALUES (?, ?, ?)
               ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at""",
            (key, value, now),
        )

    @staticmethod
    def _decode_json_setting(raw: str, defaults: dict) -> dict:
        try:
            value = json.loads(raw)
        except json.JSONDecodeError:
            return defaults.copy()
        return {**defaults, **value} if isinstance(value, dict) else defaults.copy()

    def _get_json_setting(self, key: str, defaults: dict) -> dict:
        return self._decode_json_setting(self.get_system_setting(key, "{}"), defaults)

    def get_era_policy(self) -> dict:
        return public_era_policy(self.get_effective_era_overrides())

    def get_effective_era_overrides(self) -> dict:
        return self._decode_era_policy(self.get_system_setting("era_policy", "{}"))

    def _decode_era_policy(self, raw: str) -> dict:
        policy = self._decode_json_setting(raw, DEFAULT_ERA_POLICY)
        for name in ("max_output_tokens", "timeout_seconds"):
            if policy[name] is None:
                policy[name] = DEFAULT_ERA_POLICY[name]
        return policy

    def set_era_policy(
        self, *, enabled: bool, hourly_limit: int, now: int, provider_preset: str | None = None,
        base_url: str | None = None, model: str | None = None, reasoning_effort: str | None = None,
        api_key_override: str | None = None, clear_api_key: bool = False, allow_db_tools: bool | None = None,
        allow_ui_actions: bool | None = None, admin_note: str | None = None,
        max_output_tokens: int | None = None, timeout_seconds: int | None = None,
        system_prompt_override: str | None = None, guides_override: dict[str, str] | None = None,
    ) -> dict:
        if system_prompt_override is not None:
            from backend.app.ai.agent import INSTRUCTIONS

            system_prompt_override = system_prompt_override.strip()
            if system_prompt_override == INSTRUCTIONS.strip():
                system_prompt_override = ""
        if guides_override is not None:
            guides_override = {
                topic: text for topic, value in guides_override.items()
                if topic in GUIDES and (text := value.strip()) and text != GUIDES[topic]
            }
        changes = {
            "enabled": enabled, "hourly_limit": hourly_limit, "provider_preset": provider_preset,
            "base_url": base_url, "model": model, "reasoning_effort": reasoning_effort,
            "max_output_tokens": max_output_tokens, "timeout_seconds": timeout_seconds,
            "allow_db_tools": allow_db_tools, "allow_ui_actions": allow_ui_actions, "admin_note": admin_note,
            "system_prompt_override": system_prompt_override, "guides_override": guides_override,
            "api_key_override": "" if clear_api_key else (api_key_override or "").strip() or None,
        }
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute("SELECT value FROM system_settings WHERE key = 'era_policy'").fetchone()
            policy = self._decode_era_policy(row["value"] if row else "{}")
            if provider_preset is not None and provider_preset != policy["provider_preset"] and base_url is None:
                changes["base_url"] = ""
            policy.update({key: value for key, value in changes.items() if value is not None})
            self._upsert_system_setting(connection, "era_policy", json.dumps(policy), now)
        return public_era_policy(policy)

    def list_era_knowledge_cards(self) -> list[dict]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM era_knowledge_cards ORDER BY updated_at DESC, rowid DESC"
            ).fetchall()
        overrides = {row["id"]: row for row in rows if row["id"] in _BUILTIN_ERA_CARDS}
        custom = [_era_knowledge_card(row["id"], row) for row in rows if row["id"] not in _BUILTIN_ERA_CARDS]
        return custom + [_era_knowledge_card(card_id, overrides.get(card_id)) for card_id in _BUILTIN_ERA_CARDS]

    def get_active_era_knowledge_cards(self) -> list[dict]:
        return [card for card in self.list_era_knowledge_cards() if card["is_active"]]

    def upsert_era_knowledge_card(
        self, *, card_id: str | None, title: str, keywords: str, summary: str,
        is_active: bool = True, now: int | None = None,
    ) -> dict:
        updated_at = int(time.time()) if now is None else now
        is_builtin = card_id in _BUILTIN_ERA_CARDS
        fields = (title.strip(), keywords.strip(), summary.strip(), int(is_active), updated_at)
        insert = """
            INSERT INTO era_knowledge_cards(title, keywords, summary, is_active, updated_at, id, is_builtin)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """
        with self._connect() as connection:
            if card_id is None:
                while True:
                    new_id = "custom_" + secrets.token_hex(4)
                    row = connection.execute(
                        insert + " ON CONFLICT(id) DO NOTHING RETURNING *", (*fields, new_id, 0),
                    ).fetchone()
                    if row is not None:
                        break
            elif is_builtin:
                row = connection.execute(
                    insert + """ ON CONFLICT(id) DO UPDATE SET title = excluded.title,
                        keywords = excluded.keywords, summary = excluded.summary,
                        is_active = excluded.is_active, updated_at = excluded.updated_at RETURNING *""",
                    (*fields, card_id, 1),
                ).fetchone()
            else:
                row = connection.execute(
                    """UPDATE era_knowledge_cards SET title = ?, keywords = ?, summary = ?,
                       is_active = ?, updated_at = ? WHERE id = ? AND is_builtin = 0 RETURNING *""",
                    (*fields, card_id),
                ).fetchone()
                if row is None:
                    raise LookupError(card_id)
        return _era_knowledge_card(row["id"], row)

    def delete_or_reset_era_knowledge_card(self, card_id: str) -> bool:
        with self._connect() as connection:
            return connection.execute("DELETE FROM era_knowledge_cards WHERE id = ?", (card_id,)).rowcount > 0

    def get_system_announcement(self) -> dict:
        return self._get_json_setting("system_announcement", DEFAULT_SYSTEM_ANNOUNCEMENT)

    def set_system_announcement(self, *, enabled: bool, level: str, message: str, now: int) -> dict:
        announcement = {"enabled": enabled, "level": level, "message": message, "updated_at": now}
        self.set_system_setting("system_announcement", json.dumps(announcement, ensure_ascii=False), now)
        return announcement

    def create_notification(
        self, *, title: str, message: str, level: str = "info", category: str = "announcement",
        pinned: bool = False, author_username: str = "admin", now: int | None = None,
    ) -> dict:
        with self._connect() as connection:
            row = connection.execute(
                """INSERT INTO system_notifications(title, message, level, category, pinned, author_username, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?) RETURNING *""",
                (title, message, level, category, pinned, author_username, int(time.time()) if now is None else now),
            ).fetchone()
        return _notification_dict(row)

    @staticmethod
    def _list_notifications(connection, *, user_id: int | None, include_inactive: bool, limit: int) -> list[dict]:
        columns = ["notifications.*"]
        if user_id is not None:
            columns.append(f"{_NOTIFICATION_READ} AS is_read")
        if include_inactive:
            columns.append("""(SELECT COUNT(*) FROM notification_reads AS reads
                                WHERE reads.notification_id = notifications.id) AS read_count""")
        active_filter = "" if include_inactive else "WHERE is_active = 1"
        limit_clause = "" if limit == -1 else "LIMIT :limit"
        rows = connection.execute(
            f"""SELECT {", ".join(columns)} FROM system_notifications AS notifications
                {active_filter} ORDER BY {_NOTIFICATION_ORDER} {limit_clause}""",
            {"user_id": user_id, "limit": limit},
        )
        return [_notification_dict(row) for row in rows]

    def list_notifications(
        self, *, user_id: int | None = None, include_inactive: bool = False, limit: int = 50,
    ) -> list[dict]:
        with self._connect() as connection:
            return self._list_notifications(connection, user_id=user_id, include_inactive=include_inactive, limit=limit)

    def get_notification_feed(self, *, user_id: int | None = None) -> dict:
        unread_filter = "category = 'announcement'" if user_id is None else f"NOT {_NOTIFICATION_READ}"
        with self._connect() as connection:
            # Read the rows and the full badge count from the same snapshot.
            connection.execute("BEGIN")
            notifications = self._list_notifications(connection, user_id=user_id, include_inactive=False, limit=50)
            unread_count = connection.execute(
                f"""SELECT COUNT(*) FROM system_notifications AS notifications
                    WHERE is_active = 1 AND {unread_filter}""",
                {"user_id": user_id},
            ).fetchone()[0]
        return {"notifications": notifications, "unread_count": unread_count}

    def update_notification(
        self, notification_id: int, *, is_active: bool | None = None, pinned: bool | None = None,
    ) -> dict | None:
        with self._connect() as connection:
            row = connection.execute(
                """UPDATE system_notifications SET is_active = COALESCE(?, is_active), pinned = COALESCE(?, pinned)
                   WHERE id = ? RETURNING *""",
                (is_active, pinned, notification_id),
            ).fetchone()
        return _notification_dict(row) if row is not None else None

    def delete_notification(self, notification_id: int) -> bool:
        with self._connect() as connection:
            return connection.execute("DELETE FROM system_notifications WHERE id = ?", (notification_id,)).rowcount > 0

    def mark_notifications_read(
        self, user_id: int, notification_ids: list[int] | None = None, now: int | None = None,
    ) -> int:
        read_at = int(time.time()) if now is None else now
        query = """INSERT INTO notification_reads(user_id, notification_id, read_at)
                   SELECT :user_id, id, :read_at FROM system_notifications
                   WHERE is_active = 1 AND EXISTS (SELECT 1 FROM users WHERE id = :user_id AND is_active = 1)"""
        params = {"user_id": user_id, "read_at": read_at}
        with self._connect() as connection:
            if notification_ids is None:
                return connection.execute(query + " ON CONFLICT DO NOTHING", params).rowcount
            return connection.executemany(
                query + " AND id = :notification_id ON CONFLICT DO NOTHING",
                ({**params, "notification_id": notification_id} for notification_id in dict.fromkeys(notification_ids)),
            ).rowcount

    def count_user_era_requests_since(self, user_id: int, since_epoch: int) -> int:
        with self._connect() as connection:
            return connection.execute(_ERA_REQUEST_COUNT, (user_id, since_epoch)).fetchone()[0]

    def earliest_user_era_request_since(self, user_id: int, since_epoch: int) -> int | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT MIN(created_at) FROM era_usage_logs WHERE user_id = ? AND created_at >= ?",
                (user_id, since_epoch),
            ).fetchone()
        return int(row[0]) if row and row[0] is not None else None

    def reserve_era_request(self, user_id: int, username: str, *, hourly_limit: int, now: int) -> int | None:
        # Check and reserve in one SQLite write so simultaneous chats share the same quota.
        with self._connect() as connection:
            if postgres.configured():
                connection.execute("SELECT pg_advisory_xact_lock(72116, ?)", (user_id,))
            cursor = connection.execute(
                f"""INSERT INTO era_usage_logs(user_id, username, error, created_at)
                    SELECT ?, ?, ?, ? WHERE ({_ERA_REQUEST_COUNT}) < ? RETURNING id""",
                (user_id, username, _ERA_IN_PROGRESS, now, user_id, now - 3600, hourly_limit),
            )
            row = cursor.fetchone()
            return row[0] if row else None

    def finish_era_request(self, usage_id: int, *, latency_ms: int, ok: bool, error: str | None) -> None:
        with self._connect() as connection:
            connection.execute(
                "UPDATE era_usage_logs SET latency_ms = ?, ok = ?, error = ? WHERE id = ?",
                (latency_ms, ok, error, usage_id),
            )

    def record_era_usage(
        self, user_id: int | None, username: str, *, latency_ms: int, ok: bool,
        error: str | None = None, now: int | None = None,
    ) -> None:
        with self._connect() as connection:
            connection.execute(
                """INSERT INTO era_usage_logs(user_id, username, latency_ms, ok, error, created_at)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (user_id, username, latency_ms, ok, error, int(time.time()) if now is None else now),
            )

    def get_era_usage_summary(self, now: int | None = None) -> dict:
        now = int(time.time()) if now is None else now
        with self._connect() as connection:
            rows = connection.execute(
                """SELECT username,
                          COUNT(CASE WHEN created_at >= :day THEN 1 END) AS count_24h,
                          COUNT(*) AS count_7d,
                          COUNT(CASE WHEN created_at >= :day AND ok = 0 THEN 1 END) AS error_count_24h,
                          SUM(CASE WHEN created_at >= :day THEN latency_ms ELSE 0 END) AS latency_24h
                   FROM era_usage_logs
                   WHERE created_at BETWEEN :week AND :now AND error IS NOT :pending
                   GROUP BY username
                   ORDER BY count_24h DESC, count_7d DESC, username""",
                {"day": now - 86400, "week": now - 7 * 86400, "now": now, "pending": _ERA_IN_PROGRESS},
            ).fetchall()
        total_24h = sum(row["count_24h"] for row in rows)
        return {
            "total_24h": total_24h,
            "total_7d": sum(row["count_7d"] for row in rows),
            "error_count_24h": sum(row["error_count_24h"] for row in rows),
            "avg_latency_ms_24h": round(sum(row["latency_24h"] for row in rows) / total_24h, 1) if total_24h else 0,
            "by_user": [{key: row[key] for key in ("username", "count_24h", "count_7d", "error_count_24h")}
                        for row in rows],
        }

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

    @staticmethod
    def _expire_live(connection, now, user_id=None):
        connection.execute(
            """UPDATE collection_live_schedules
               SET enabled = 0, disabled_reason = 'inactive_7_days', updated_at = ?
               WHERE enabled = 1 AND (? IS NULL OR user_id = ?) AND user_id IN (
                   SELECT id FROM users
                   WHERE COALESCE(last_active_at, last_login_at, created_at) <= ?
               )""",
            (now, user_id, user_id, now - INACTIVE_AFTER_SECONDS),
        )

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

    def get_live_schedule(self, user_id, collection_id, now):
        with self._connect() as connection:
            self._expire_live(connection, now, user_id)
            row = connection.execute(
                _LIVE_ROWS + "WHERE schedules.user_id = ? AND schedules.collection_id = ?",
                (user_id, collection_id),
            ).fetchone()
        return _live_state(row or {
            "requested_interval_hours": DEFAULT_LIVE_INTERVAL_HOURS, "activity_at": now,
            "enabled": False, "disabled_reason": None, "last_refreshed_at": None,
        }, now)

    def update_live_schedule(self, user_id, collection_id, place_name, enabled, interval, now, *, record_activity=True):
        with self._connect() as connection:
            if record_activity:
                self._record_activity(connection, user_id, now)
            else:
                self._expire_live(connection, now, user_id)
            if enabled and connection.execute(
                """SELECT COUNT(*) FROM collection_live_schedules
                   WHERE user_id = ? AND enabled = 1 AND collection_id != ?""",
                (user_id, collection_id),
            ).fetchone()[0] >= MAX_ACTIVE_LIVE_SCHEDULES:
                raise LiveScheduleLimitError
            connection.execute(
                """INSERT INTO collection_live_schedules
                       (user_id, collection_id, place_name, enabled, requested_interval_hours, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?)
                   ON CONFLICT (user_id, collection_id) DO UPDATE SET
                       place_name = excluded.place_name, enabled = excluded.enabled,
                       requested_interval_hours = excluded.requested_interval_hours,
                       disabled_reason = CASE WHEN excluded.enabled = 1 THEN NULL
                                             ELSE collection_live_schedules.disabled_reason END,
                       updated_at = excluded.updated_at""",
                (user_id, collection_id, place_name, enabled, interval, now),
            )
        return self.get_live_schedule(user_id, collection_id, now)

    def enable_live_schedule(self, user_id: int, collection_id: str, place_name: str,
                             interval_hours: int, now: int) -> dict:
        return self.update_live_schedule(
            user_id, collection_id, place_name, True, interval_hours, now, record_activity=False,
        )

    def list_live_schedules(self, now, *, active_only=False, user_id=None):
        filters = []
        params = ()
        if active_only:
            filters.append("schedules.enabled = 1 AND users.is_active = 1")
        if user_id is not None:
            filters.append("schedules.user_id = ?")
            params = (user_id,)
        where = " WHERE " + " AND ".join(filters) if filters else ""
        with self._connect() as connection:
            self._expire_live(connection, now, user_id)
            rows = connection.execute(
                _LIVE_ROWS + where + " ORDER BY users.username, schedules.collection_id", params,
            ).fetchall()
        if user_id is not None:
            return [{"collection_id": row["collection_id"], **_live_state(row, now)} for row in rows]
        active_counts = Counter(row["user_id"] for row in rows if row["enabled"])
        fields = ("username", "user_id", "collection_id", "place_name")
        result = []
        for row in rows:
            state = _live_state(row, now)
            next_refresh = None
            if state["enabled"]:
                last_refresh = state["last_refreshed_at"]
                if last_refresh is None:
                    next_refresh = datetime.fromtimestamp(now, UTC)
                else:
                    last = datetime.fromisoformat(last_refresh)
                    if last.tzinfo is None:
                        last = last.replace(tzinfo=UTC)
                    floored_hour = last.astimezone(UTC).replace(minute=0, second=0, microsecond=0)
                    next_refresh = floored_hour + timedelta(hours=state["effective_interval_hours"])
            result.append({
                **{field: row[field] for field in fields}, **state,
                "idle_seconds": max(0, int(now - row["activity_at"])),
                "last_active_at": int(row["activity_at"]),
                "user_is_active": bool(row["is_active"]),
                "next_refresh_at": next_refresh.isoformat() if next_refresh is not None else None,
                "user_active_live_count": active_counts[row["user_id"]],
            })
        return result

    def disable_all_live_schedules(self, now: int, user_id: int | None = None) -> int:
        with self._connect() as connection:
            self._expire_live(connection, now, user_id)
            return connection.execute(
                """UPDATE collection_live_schedules
                   SET enabled = 0, disabled_reason = 'disabled_by_admin', updated_at = ?
                   WHERE enabled = 1 AND (? IS NULL OR user_id = ?)""",
                (now, user_id, user_id),
            ).rowcount

    def enable_all_admin_disabled_live_schedules(self, now: int, user_id: int | None = None) -> int:
        with self._connect() as connection:
            rows = connection.execute(
                """SELECT s.user_id, s.collection_id
                   FROM collection_live_schedules AS s
                   JOIN users AS u ON u.id = s.user_id
                   WHERE s.enabled = 0
                     AND s.disabled_reason = 'disabled_by_admin'
                     AND u.is_active = 1
                     AND (? IS NULL OR s.user_id = ?)
                   ORDER BY s.updated_at DESC, s.collection_id""",
                (user_id, user_id),
            ).fetchall()
            if not rows:
                return 0
            active_counts = dict(
                connection.execute(
                    "SELECT user_id, COUNT(*) FROM collection_live_schedules WHERE enabled = 1 GROUP BY user_id"
                ).fetchall()
            )
            enabled = 0
            for row in rows:
                uid = row["user_id"]
                if active_counts.get(uid, 0) >= MAX_ACTIVE_LIVE_SCHEDULES:
                    continue
                cursor = connection.execute(
                    """UPDATE collection_live_schedules
                       SET enabled = 1, disabled_reason = NULL, updated_at = ?
                       WHERE user_id = ? AND collection_id = ? AND enabled = 0 AND disabled_reason = 'disabled_by_admin'""",
                    (now, uid, row["collection_id"]),
                )
                if cursor.rowcount == 1:
                    active_counts[uid] = active_counts.get(uid, 0) + 1
                    enabled += 1
            return enabled

    def cleanup_disabled_live_schedules(self) -> int:
        with self._connect() as connection:
            return connection.execute(
                "DELETE FROM collection_live_schedules WHERE enabled = 0 AND disabled_reason IS NULL"
            ).rowcount

    def disable_live_schedule(self, user_id, collection_id, now):
        with self._connect() as connection:
            return connection.execute(
                """UPDATE collection_live_schedules
                   SET enabled = 0, disabled_reason = 'disabled_by_admin', updated_at = ?
                   WHERE user_id = ? AND collection_id = ?""",
                (now, user_id, collection_id),
            ).rowcount == 1

    def record_live_refresh(self, user_id, collection_id, place_name, now, *, automatic):
        refreshed = datetime.fromtimestamp(now, UTC).isoformat()
        with self._connect() as connection:
            if automatic:
                connection.execute(
                    """UPDATE collection_live_schedules SET last_refreshed_at = ?, updated_at = ?
                       WHERE user_id = ? AND collection_id = ?
                         AND (last_refreshed_at IS NULL OR last_refreshed_at < ?)""",
                    (refreshed, now, user_id, collection_id, refreshed),
                )
            else:
                connection.execute(
                    """INSERT INTO collection_live_schedules
                           (user_id, collection_id, place_name, last_refreshed_at, updated_at)
                       VALUES (?, ?, ?, ?, ?) ON CONFLICT (user_id, collection_id) DO UPDATE SET
                           last_refreshed_at = excluded.last_refreshed_at, updated_at = excluded.updated_at
                       WHERE collection_live_schedules.last_refreshed_at IS NULL
                          OR collection_live_schedules.last_refreshed_at < excluded.last_refreshed_at""",
                    (user_id, collection_id, place_name, refreshed, now),
                )

    def rename_live_schedule(self, user_id, collection_id, place_name):
        with self._connect() as connection:
            connection.execute(
                "UPDATE collection_live_schedules SET place_name = ? WHERE user_id = ? AND collection_id = ?",
                (place_name, user_id, collection_id),
            )

    def delete_live_schedule(self, user_id, collection_id):
        with self._connect() as connection:
            connection.execute(
                "DELETE FROM collection_live_schedules WHERE user_id = ? AND collection_id = ?",
                (user_id, collection_id),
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
            connection.execute("INSERT INTO users(username,password_hash,is_admin,is_active,created_at) VALUES(?,?,1,1,?) ON CONFLICT(username) DO UPDATE SET is_admin=1,is_active=1", (username, password_hash, created_at))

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

    def record_audit_log(self, actor_user_id: int | None, actor_username: str, action: str,
                         target_type: str, target_id: str, detail: str = "", now: int | None = None) -> None:
        with self._connect() as connection:
            connection.execute(
                """INSERT INTO admin_audit_logs
                   (actor_user_id, actor_username, action, target_type, target_id, detail, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (actor_user_id, actor_username, action, target_type, target_id, detail,
                 int(time.time()) if now is None else now),
            )

    def list_audit_logs(self, limit: int = 50) -> list[dict]:
        with self._connect() as connection:
            return [dict(row) for row in connection.execute(
                "SELECT * FROM admin_audit_logs ORDER BY created_at DESC, id DESC LIMIT ?", (max(0, limit),),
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

    def get_admin_overview(self) -> dict:
        today_start = datetime.now(VIETNAM_TIMEZONE).replace(
            hour=0, minute=0, second=0, microsecond=0,
        ).timestamp()
        with self._connect() as connection:
            row = connection.execute("""SELECT COUNT(*) AS total_users,
                SUM(CASE WHEN is_active=1 THEN 1 ELSE 0 END) AS active_users,
                SUM(CASE WHEN is_active=0 THEN 1 ELSE 0 END) AS disabled_users,
                SUM(CASE WHEN is_admin=1 THEN 1 ELSE 0 END) AS admin_users,
                SUM(CASE WHEN created_at >= ? THEN 1 ELSE 0 END) AS new_today
                FROM users""", (today_start,)).fetchone()
        return {key: int(value or 0) for key, value in dict(row).items()}

    def create_admin_handoff(self, ticket_hash: str, user_id: int, expires_at: int) -> None:
        with self._connect() as connection:
            connection.execute("INSERT INTO admin_handoffs(ticket_hash,user_id,expires_at) VALUES(?,?,?)", (ticket_hash,user_id,expires_at))

    def consume_admin_handoff(self, ticket_hash: str, now: int) -> dict | None:
        with self._connect() as connection:
            cursor = connection.execute("UPDATE admin_handoffs SET consumed_at=? WHERE ticket_hash=? AND consumed_at IS NULL AND expires_at>? AND user_id IN (SELECT id FROM users WHERE is_admin=1 AND is_active=1)", (now,ticket_hash,now))
            if cursor.rowcount != 1:
                return None
            row = connection.execute("SELECT users.id,users.username,users.is_admin FROM admin_handoffs JOIN users ON users.id=admin_handoffs.user_id WHERE ticket_hash=? AND consumed_at=?", (ticket_hash,now)).fetchone()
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
                """SELECT users.id, users.username, users.is_admin
                   FROM auth_sessions
                   JOIN users ON users.id = auth_sessions.user_id
                   WHERE auth_sessions.token_hash = ?
                     AND auth_sessions.revoked_at IS NULL
                     AND users.is_active = 1
                     AND auth_sessions.expires_at > ?""",
                (token_hash, now),
            ).fetchone()
        return dict(row) if row else None

    def revoke_session(self, token_hash: str, revoked_at: int) -> None:
        with self._connect() as connection:
            connection.execute(
                """UPDATE auth_sessions SET revoked_at = ?
                   WHERE token_hash = ? AND revoked_at IS NULL""",
                (revoked_at, token_hash),
            )
