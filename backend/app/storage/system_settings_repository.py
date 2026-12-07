"""System settings, global banner announcement, and global/targeted notifications persistence."""
import json
import logging
import sqlite3
import time

logger = logging.getLogger(__name__)

DEFAULT_SYSTEM_ANNOUNCEMENT = {"enabled": False, "level": "info", "message": ""}
_NOTIFICATION_ORDER = "notifications.pinned DESC, notifications.created_at DESC, notifications.id DESC"
_VALID_SCOPES = frozenset({"global", "personal"})
_VALID_SOURCES = frozenset({"manual", "system"})


def _notification_dict(row: sqlite3.Row) -> dict:
    result = dict(row)
    for field in ("pinned", "is_active", "is_read"):
        if field in result:
            result[field] = bool(result[field])
    if "read_count" in result and result["read_count"] is not None:
        result["read_count"] = int(result["read_count"])
    result.setdefault("recipient_user_id", None)
    result.setdefault("recipient_username", None)
    result.setdefault("recipient_display_name", None)
    result.setdefault("source", "manual")
    result.setdefault("event_type", None)
    result["scope"] = "personal" if result["recipient_user_id"] is not None else "global"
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

    @staticmethod
    def _fetch_notification_by_id(connection, notification_id: int) -> dict | None:
        row = connection.execute(
            """SELECT notifications.*,
                      recipient.username AS recipient_username,
                      recipient.display_name AS recipient_display_name,
                      (SELECT COUNT(*) FROM notification_reads AS reads
                       WHERE reads.notification_id = notifications.id) AS read_count
               FROM system_notifications AS notifications
               LEFT JOIN users AS recipient ON recipient.id = notifications.recipient_user_id
               WHERE notifications.id = ?""",
            (notification_id,),
        ).fetchone()
        return _notification_dict(row) if row is not None else None

    @staticmethod
    def _insert_notification_row(
        connection,
        *,
        title: str,
        message: str,
        level: str,
        category: str,
        pinned: bool,
        author_username: str,
        recipient_user_id: int | None,
        source: str,
        event_type: str | None,
        created_at: int,
    ) -> int:
        row = connection.execute(
            """INSERT INTO system_notifications(
                   title, message, level, category, pinned, author_username,
                   recipient_user_id, source, event_type, created_at
               ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?) RETURNING id""",
            (
                title,
                message,
                level,
                category,
                pinned,
                author_username,
                recipient_user_id,
                source,
                event_type,
                created_at,
            ),
        ).fetchone()
        return int(row["id"])

    def create_notification(
        self,
        *,
        title: str,
        message: str,
        level: str = "info",
        category: str = "announcement",
        pinned: bool = False,
        author_username: str = "admin",
        recipient_user_id: int | None = None,
        source: str = "manual",
        event_type: str | None = None,
        now: int | None = None,
    ) -> dict:
        created_at = int(time.time()) if now is None else now
        with self._connect() as connection:
            if recipient_user_id is not None:
                exists = connection.execute("SELECT 1 FROM users WHERE id = ?", (recipient_user_id,)).fetchone()
                if exists is None:
                    raise LookupError("Không tìm thấy người dùng nhận thông báo.")
            notification_id = self._insert_notification_row(
                connection,
                title=title,
                message=message,
                level=level,
                category=category,
                pinned=pinned,
                author_username=author_username,
                recipient_user_id=recipient_user_id,
                source=source,
                event_type=event_type,
                created_at=created_at,
            )
            return self._fetch_notification_by_id(connection, notification_id)

    def create_notifications_for_users(
        self,
        recipient_user_ids: list[int],
        *,
        title: str,
        message: str,
        level: str = "info",
        category: str = "announcement",
        pinned: bool = False,
        author_username: str = "admin",
        source: str = "manual",
        event_type: str | None = None,
        now: int | None = None,
    ) -> list[dict]:
        unique_ids = list(dict.fromkeys(int(uid) for uid in recipient_user_ids))
        if not unique_ids:
            raise ValueError("Cần chọn ít nhất 1 người dùng để gửi thông báo riêng.")
        created_at = int(time.time()) if now is None else now
        with self._connect() as connection:
            placeholders = ", ".join("?" for _ in unique_ids)
            found = {
                int(row["id"])
                for row in connection.execute(
                    f"SELECT id FROM users WHERE id IN ({placeholders})",
                    tuple(unique_ids),
                ).fetchall()
            }
            missing = [uid for uid in unique_ids if uid not in found]
            if missing:
                raise LookupError("Không tìm thấy một hoặc nhiều người dùng đã chọn.")
            created: list[dict] = []
            for uid in unique_ids:
                notification_id = self._insert_notification_row(
                    connection,
                    title=title,
                    message=message,
                    level=level,
                    category=category,
                    pinned=pinned,
                    author_username=author_username,
                    recipient_user_id=uid,
                    source=source,
                    event_type=event_type,
                    created_at=created_at,
                )
                item = self._fetch_notification_by_id(connection, notification_id)
                if item is not None:
                    created.append(item)
            return created

    def create_system_notification(
        self,
        recipient_user_id: int,
        *,
        title: str,
        message: str,
        level: str = "info",
        event_type: str,
        cooldown_seconds: int = 0,
        now: int | None = None,
    ) -> dict | None:
        created_at = int(time.time()) if now is None else now
        try:
            with self._connect() as connection:
                if connection.execute("SELECT 1 FROM users WHERE id = ?", (recipient_user_id,)).fetchone() is None:
                    return None
                if cooldown_seconds > 0:
                    recent = connection.execute(
                        """SELECT 1 FROM system_notifications
                           WHERE recipient_user_id = ?
                             AND source = 'system'
                             AND event_type = ?
                             AND title = ?
                             AND is_active = 1
                             AND created_at > ?
                           LIMIT 1""",
                        (recipient_user_id, event_type, title, created_at - cooldown_seconds),
                    ).fetchone()
                    if recent is not None:
                        return None
                notification_id = self._insert_notification_row(
                    connection,
                    title=title[:160],
                    message=message[:4000],
                    level=level,
                    category="announcement",
                    pinned=False,
                    author_username="system",
                    recipient_user_id=recipient_user_id,
                    source="system",
                    event_type=event_type,
                    created_at=created_at,
                )
                return self._fetch_notification_by_id(connection, notification_id)
        except Exception:
            logger.exception("Failed to create automatic notification %s for user %s", event_type, recipient_user_id)
            return None

    @staticmethod
    def _list_notifications(
        connection,
        *,
        user_id: int | None,
        include_inactive: bool,
        limit: int,
        scope: str | None = None,
        source: str | None = None,
        recipient_user_id: int | None = None,
    ) -> list[dict]:
        columns = [
            "notifications.*",
            "recipient.username AS recipient_username",
            "recipient.display_name AS recipient_display_name",
        ]
        params: list[object] = []
        if user_id is not None:
            columns.append(
                """EXISTS (
                       SELECT 1 FROM notification_reads AS reads
                       WHERE reads.user_id = ? AND reads.notification_id = notifications.id
                   ) AS is_read"""
            )
            params.append(user_id)
        if include_inactive:
            columns.append(
                """(SELECT COUNT(*) FROM notification_reads AS reads
                    WHERE reads.notification_id = notifications.id) AS read_count"""
            )

        conditions: list[str] = []
        if not include_inactive:
            conditions.append("notifications.is_active = 1")
            if user_id is None:
                conditions.append("notifications.recipient_user_id IS NULL")
            else:
                conditions.append("(notifications.recipient_user_id IS NULL OR notifications.recipient_user_id = ?)")
                params.append(user_id)
        else:
            if scope == "global":
                conditions.append("notifications.recipient_user_id IS NULL")
            elif scope == "personal":
                conditions.append("notifications.recipient_user_id IS NOT NULL")
            if source in _VALID_SOURCES:
                conditions.append("notifications.source = ?")
                params.append(source)
            if recipient_user_id is not None:
                conditions.append("notifications.recipient_user_id = ?")
                params.append(recipient_user_id)

        where_clause = f"WHERE {' AND '.join(conditions)}" if conditions else ""
        limit_clause = ""
        if limit != -1:
            limit_clause = "LIMIT ?"
            params.append(limit)
        rows = connection.execute(
            f"""SELECT {", ".join(columns)}
                FROM system_notifications AS notifications
                LEFT JOIN users AS recipient ON recipient.id = notifications.recipient_user_id
                {where_clause}
                ORDER BY {_NOTIFICATION_ORDER} {limit_clause}""",
            tuple(params),
        )
        return [_notification_dict(row) for row in rows]

    def list_notifications(
        self,
        *,
        user_id: int | None = None,
        include_inactive: bool = False,
        limit: int = 50,
        scope: str | None = None,
        source: str | None = None,
        recipient_user_id: int | None = None,
    ) -> list[dict]:
        clean_scope = scope if scope in _VALID_SCOPES else None
        clean_source = source if source in _VALID_SOURCES else None
        with self._connect() as connection:
            return self._list_notifications(
                connection,
                user_id=user_id,
                include_inactive=include_inactive,
                limit=limit,
                scope=clean_scope,
                source=clean_source,
                recipient_user_id=recipient_user_id,
            )

    def get_notification_feed(self, *, user_id: int | None = None) -> dict:
        with self._connect() as connection:
            # Read the rows and the full badge counts from the same snapshot.
            connection.execute("BEGIN")
            notifications = self._list_notifications(
                connection, user_id=user_id, include_inactive=False, limit=50,
            )
            if user_id is None:
                unread_global = int(
                    connection.execute(
                        """SELECT COUNT(*) FROM system_notifications AS notifications
                           WHERE notifications.is_active = 1
                             AND notifications.recipient_user_id IS NULL
                             AND notifications.category = 'announcement'"""
                    ).fetchone()[0]
                )
                return {
                    "notifications": notifications,
                    "unread_count": unread_global,
                    "unread_personal_count": 0,
                    "unread_global_count": unread_global,
                }
            counts = connection.execute(
                """SELECT
                       COUNT(*) AS total_unread,
                       COALESCE(SUM(CASE WHEN notifications.recipient_user_id = ? THEN 1 ELSE 0 END), 0) AS personal_unread,
                       COALESCE(SUM(CASE WHEN notifications.recipient_user_id IS NULL THEN 1 ELSE 0 END), 0) AS global_unread
                   FROM system_notifications AS notifications
                   WHERE notifications.is_active = 1
                     AND (notifications.recipient_user_id IS NULL OR notifications.recipient_user_id = ?)
                     AND NOT EXISTS (
                         SELECT 1 FROM notification_reads AS reads
                         WHERE reads.user_id = ? AND reads.notification_id = notifications.id
                     )""",
                (user_id, user_id, user_id),
            ).fetchone()
        return {
            "notifications": notifications,
            "unread_count": int(counts["total_unread"]),
            "unread_personal_count": int(counts["personal_unread"]),
            "unread_global_count": int(counts["global_unread"]),
        }

    def update_notification(
        self, notification_id: int, *, is_active: bool | None = None, pinned: bool | None = None,
    ) -> dict | None:
        with self._connect() as connection:
            row = connection.execute(
                """UPDATE system_notifications
                   SET is_active = COALESCE(?, is_active), pinned = COALESCE(?, pinned)
                   WHERE id = ? RETURNING id""",
                (is_active, pinned, notification_id),
            ).fetchone()
            if row is None:
                return None
            return self._fetch_notification_by_id(connection, int(row["id"]))

    def delete_notification(self, notification_id: int) -> bool:
        with self._connect() as connection:
            return connection.execute("DELETE FROM system_notifications WHERE id = ?", (notification_id,)).rowcount > 0

    def mark_notifications_read(
        self, user_id: int, notification_ids: list[int] | None = None, now: int | None = None,
    ) -> int:
        read_at = int(time.time()) if now is None else now
        base_query = """INSERT INTO notification_reads(user_id, notification_id, read_at)
                        SELECT ?, id, ? FROM system_notifications
                        WHERE is_active = 1
                          AND (recipient_user_id IS NULL OR recipient_user_id = ?)
                          AND EXISTS (SELECT 1 FROM users WHERE id = ? AND is_active = 1)"""
        with self._connect() as connection:
            if notification_ids is None:
                return connection.execute(
                    base_query + " ON CONFLICT DO NOTHING",
                    (user_id, read_at, user_id, user_id),
                ).rowcount
            return connection.executemany(
                base_query + " AND id = ? ON CONFLICT DO NOTHING",
                (
                    (user_id, read_at, user_id, user_id, notification_id)
                    for notification_id in dict.fromkeys(notification_ids)
                ),
            ).rowcount
