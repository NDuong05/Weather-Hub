"""Admin audit log and high-level user overview queries."""
from datetime import datetime
import time

from backend.app.domain.time_utils import VIETNAM_TIMEZONE


class AuditRepositoryMixin:
    def record_audit_log(
        self, actor_user_id: int | None, actor_username: str, action: str,
        target_type: str, target_id: str, detail: str = "", now: int | None = None,
    ) -> None:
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
