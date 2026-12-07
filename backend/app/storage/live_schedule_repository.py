"""Live refresh schedule persistence and adaptive-backoff state projection."""
from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta
import re

from backend.app.domain.live_refresh import (
    DEFAULT_LIVE_INTERVAL_HOURS,
    INACTIVE_AFTER_SECONDS,
    MAX_ACTIVE_LIVE_SCHEDULES,
    adaptive_backoff,
)


def _clean_place_label(place_name: str | None, fallback: str = "") -> str:
    text = str(place_name or "").strip()
    cleaned = re.sub(r"\s*\(-?\d+(?:\.\d+)?\s*,\s*-?\d+(?:\.\d+)?\)\s*$", "", text).strip()
    return cleaned or text or fallback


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


class LiveScheduleRepositoryMixin:
    @staticmethod
    def _expire_live(connection, now, user_id=None):
        expired_rows = connection.execute(
            """UPDATE collection_live_schedules
               SET enabled = 0, disabled_reason = 'inactive_7_days', updated_at = ?
               WHERE enabled = 1 AND (? IS NULL OR user_id = ?) AND user_id IN (
                   SELECT id FROM users
                   WHERE COALESCE(last_active_at, last_login_at, created_at) <= ?
               )
               RETURNING user_id, collection_id, place_name""",
            (now, user_id, user_id, now - INACTIVE_AFTER_SECONDS),
        ).fetchall()
        if not expired_rows:
            return
        by_user: dict[int, list[str]] = defaultdict(list)
        for row in expired_rows:
            uid = int(row["user_id"])
            label = _clean_place_label(row["place_name"], row["collection_id"])
            if label not in by_user[uid]:
                by_user[uid].append(label)
        for uid, places in by_user.items():
            summary = ", ".join(f"“{place}”" for place in places[:3])
            if len(places) > 3:
                summary += f" và {len(places) - 3} bộ khác"
            connection.execute(
                """INSERT INTO system_notifications(
                       title, message, level, category, pinned, author_username,
                       recipient_user_id, source, event_type, created_at
                   ) VALUES (?, ?, 'warning', 'announcement', 0, 'system', ?, 'system', 'live_inactive_7d', ?)""",
                (
                    "Lịch cập nhật tự động đã tạm tắt sau 7 ngày",
                    f"Lịch tự động cập nhật cho {summary} đã tạm tắt do tài khoản không hoạt động quá 7 ngày. Bạn có thể bật lại bất cứ lúc nào trong Kho dữ liệu.",
                    uid,
                    now,
                ),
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

    def disable_all_live_schedules_for_admin(self, now: int, user_id: int | None = None) -> dict[int, int]:
        with self._connect() as connection:
            self._expire_live(connection, now, user_id)
            rows = connection.execute(
                """UPDATE collection_live_schedules
                   SET enabled = 0, disabled_reason = 'disabled_by_admin', updated_at = ?
                   WHERE enabled = 1 AND (? IS NULL OR user_id = ?)
                   RETURNING user_id""",
                (now, user_id, user_id),
            ).fetchall()
        counts = Counter(int(row["user_id"]) for row in rows)
        return dict(counts)

    def disable_all_live_schedules(self, now: int, user_id: int | None = None) -> int:
        return sum(self.disable_all_live_schedules_for_admin(now, user_id).values())

    def enable_all_admin_disabled_live_schedules_for_admin(self, now: int, user_id: int | None = None) -> dict[int, int]:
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
                return {}
            active_counts = dict(
                connection.execute(
                    "SELECT user_id, COUNT(*) FROM collection_live_schedules WHERE enabled = 1 GROUP BY user_id"
                ).fetchall()
            )
            enabled_by_user: Counter[int] = Counter()
            for row in rows:
                uid = int(row["user_id"])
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
                    enabled_by_user[uid] += 1
            return dict(enabled_by_user)

    def enable_all_admin_disabled_live_schedules(self, now: int, user_id: int | None = None) -> int:
        return sum(self.enable_all_admin_disabled_live_schedules_for_admin(now, user_id).values())

    def get_live_schedule_place_name(self, user_id: int, collection_id: str) -> str | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT place_name FROM collection_live_schedules WHERE user_id = ? AND collection_id = ?",
                (user_id, collection_id),
            ).fetchone()
        return row["place_name"] if row is not None else None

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
