"""System settings, global banner announcement, and notifications persistence."""
import json
import sqlite3
import time

DEFAULT_SYSTEM_ANNOUNCEMENT = {"enabled": False, "level": "info", "message": ""}
_NOTIFICATION_ORDER = "pinned DESC, created_at DESC, id DESC"
_NOTIFICATION_READ = """EXISTS (
    SELECT 1 FROM notification_reads AS reads
    WHERE reads.user_id = :user_id AND reads.notification_id = notifications.id
)"""


def _notification_dict(row: sqlite3.Row) -> dict:
    result = dict(row)
    for field in ("pinned", "is_active", "is_read"):
        if field in result:
            result[field] = bool(result[field])
    return result


class SystemSettingsRepositoryMixin:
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
