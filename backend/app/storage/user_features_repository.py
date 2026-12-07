"""PostgreSQL persistence for user portal enhancements:
- Personal weather threshold alert rules
- Saved chart presets / bookmarks
- Collection custom aliases, tags, and notes
"""
from contextlib import contextmanager
import json
from pathlib import Path
import time

from backend.app.storage import postgres

MAX_ALERT_RULES_PER_USER = 20
MAX_CHART_PRESETS_PER_USER = 30
MAX_TAGS_PER_COLLECTION = 8


class FeatureLimitError(ValueError):
    """Raised when a user reaches the quota for rules or presets."""


def _normalize_tags(tags: list[str] | None) -> list[str]:
    if not tags:
        return []
    seen: set[str] = set()
    cleaned: list[str] = []
    for raw in tags:
        tag = " ".join(str(raw or "").strip().split())[:28]
        if not tag:
            continue
        key = tag.casefold()
        if key in seen:
            continue
        seen.add(key)
        cleaned.append(tag)
        if len(cleaned) >= MAX_TAGS_PER_COLLECTION:
            break
    return cleaned


class UserFeaturesRepository:
    def __init__(self, db_path: Path | str):
        self.db_path = Path(db_path)

    @contextmanager
    def _connect(self, *, read_only: bool = False):
        with postgres.session(self.db_path, read_only=read_only) as conn:
            yield conn

    # ------------------------------------------------------------------
    # Weather threshold alert rules
    # ------------------------------------------------------------------
    @staticmethod
    def _alert_dict(row) -> dict:
        return {
            "id": int(row["id"]),
            "user_id": int(row["user_id"]),
            "collection_id": str(row["collection_id"]),
            "place_name": str(row["place_name"] or ""),
            "variable": str(row["variable"]),
            "operator": str(row["operator"]),
            "threshold": float(row["threshold"]),
            "enabled": bool(row["enabled"]),
            "cooldown_minutes": int(row["cooldown_minutes"]),
            "last_triggered_at": int(row["last_triggered_at"]) if row["last_triggered_at"] is not None else None,
            "last_triggered_value": float(row["last_triggered_value"]) if row["last_triggered_value"] is not None else None,
            "created_at": int(row["created_at"]),
            "updated_at": int(row["updated_at"]),
        }

    def list_alert_rules(
        self,
        user_id: int,
        *,
        collection_id: str | None = None,
        enabled_only: bool = False,
    ) -> list[dict]:
        clauses = ["user_id = ?"]
        params: list = [int(user_id)]
        if collection_id is not None:
            clauses.append("collection_id = ?")
            params.append(str(collection_id))
        if enabled_only:
            clauses.append("enabled = 1")
        sql = (
            "SELECT id, user_id, collection_id, place_name, variable, operator, threshold, "
            "enabled, cooldown_minutes, last_triggered_at, last_triggered_value, created_at, updated_at "
            f"FROM weather_alert_rules WHERE {' AND '.join(clauses)} ORDER BY created_at DESC, id DESC"
        )
        with self._connect(read_only=True) as conn:
            rows = conn.execute(sql, tuple(params)).fetchall()
        return [self._alert_dict(r) for r in rows]

    def create_alert_rule(
        self,
        user_id: int,
        *,
        collection_id: str,
        place_name: str,
        variable: str,
        operator: str,
        threshold: float,
        cooldown_minutes: int = 180,
        enabled: bool = True,
        now: int | None = None,
    ) -> dict:
        ts = int(time.time()) if now is None else int(now)
        with self._connect() as conn:
            count_row = conn.execute(
                "SELECT COUNT(*) AS cnt FROM weather_alert_rules WHERE user_id = ?",
                (int(user_id),),
            ).fetchone()
            if int(count_row["cnt"]) >= MAX_ALERT_RULES_PER_USER:
                raise FeatureLimitError(f"Mỗi tài khoản chỉ có thể tạo tối đa {MAX_ALERT_RULES_PER_USER} luật cảnh báo.")
            row = conn.execute(
                """
                INSERT INTO weather_alert_rules (
                    user_id, collection_id, place_name, variable, operator, threshold,
                    enabled, cooldown_minutes, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                RETURNING id, user_id, collection_id, place_name, variable, operator, threshold,
                          enabled, cooldown_minutes, last_triggered_at, last_triggered_value, created_at, updated_at
                """,
                (
                    int(user_id),
                    str(collection_id),
                    str(place_name or "")[:180],
                    str(variable),
                    str(operator),
                    float(threshold),
                    1 if enabled else 0,
                    int(cooldown_minutes),
                    ts,
                    ts,
                ),
            ).fetchone()
        return self._alert_dict(row)

    def update_alert_rule(
        self,
        user_id: int,
        rule_id: int,
        *,
        enabled: bool | None = None,
        operator: str | None = None,
        threshold: float | None = None,
        cooldown_minutes: int | None = None,
        now: int | None = None,
    ) -> dict | None:
        updates: list[str] = []
        params: list = []
        if enabled is not None:
            updates.append("enabled = ?")
            params.append(1 if enabled else 0)
        if operator is not None:
            updates.append("operator = ?")
            params.append(str(operator))
        if threshold is not None:
            updates.append("threshold = ?")
            params.append(float(threshold))
        if cooldown_minutes is not None:
            updates.append("cooldown_minutes = ?")
            params.append(int(cooldown_minutes))
        if not updates:
            return self.get_alert_rule(user_id, rule_id)
        ts = int(time.time()) if now is None else int(now)
        updates.append("updated_at = ?")
        params.append(ts)
        params.extend([int(user_id), int(rule_id)])
        with self._connect() as conn:
            row = conn.execute(
                f"""
                UPDATE weather_alert_rules
                SET {', '.join(updates)}
                WHERE user_id = ? AND id = ?
                RETURNING id, user_id, collection_id, place_name, variable, operator, threshold,
                          enabled, cooldown_minutes, last_triggered_at, last_triggered_value, created_at, updated_at
                """,
                tuple(params),
            ).fetchone()
        return self._alert_dict(row) if row is not None else None

    def get_alert_rule(self, user_id: int, rule_id: int) -> dict | None:
        with self._connect(read_only=True) as conn:
            row = conn.execute(
                """
                SELECT id, user_id, collection_id, place_name, variable, operator, threshold,
                       enabled, cooldown_minutes, last_triggered_at, last_triggered_value, created_at, updated_at
                FROM weather_alert_rules
                WHERE user_id = ? AND id = ?
                """,
                (int(user_id), int(rule_id)),
            ).fetchone()
        return self._alert_dict(row) if row is not None else None

    def delete_alert_rule(self, user_id: int, rule_id: int) -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM weather_alert_rules WHERE user_id = ? AND id = ?",
                (int(user_id), int(rule_id)),
            )
            return (cur.rowcount or 0) > 0

    def delete_alerts_for_collection(self, user_id: int, collection_id: str) -> int:
        with self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM weather_alert_rules WHERE user_id = ? AND collection_id = ?",
                (int(user_id), str(collection_id)),
            )
            return int(cur.rowcount or 0)

    def mark_alert_triggered(self, user_id: int, rule_id: int, value: float, triggered_at: int) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE weather_alert_rules
                SET last_triggered_at = ?, last_triggered_value = ?, updated_at = ?
                WHERE user_id = ? AND id = ?
                """,
                (int(triggered_at), float(value), int(triggered_at), int(user_id), int(rule_id)),
            )

    # ------------------------------------------------------------------
    # Saved chart presets
    # ------------------------------------------------------------------
    @staticmethod
    def _preset_dict(row) -> dict:
        try:
            config = json.loads(row["config_json"])
        except (TypeError, ValueError):
            config = {}
        return {
            "id": int(row["id"]),
            "name": str(row["name"]),
            "config": config if isinstance(config, dict) else {},
            "created_at": int(row["created_at"]),
            "updated_at": int(row["updated_at"]),
        }

    def list_chart_presets(self, user_id: int) -> list[dict]:
        with self._connect(read_only=True) as conn:
            rows = conn.execute(
                """
                SELECT id, name, config_json, created_at, updated_at
                FROM user_chart_presets
                WHERE user_id = ?
                ORDER BY updated_at DESC, id DESC
                """,
                (int(user_id),),
            ).fetchall()
        return [self._preset_dict(r) for r in rows]

    def create_chart_preset(
        self,
        user_id: int,
        *,
        name: str,
        config: dict,
        now: int | None = None,
    ) -> dict:
        clean_name = " ".join(str(name or "").strip().split())[:100]
        if not clean_name:
            raise ValueError("Tên góc nhìn biểu đồ không được để trống.")
        ts = int(time.time()) if now is None else int(now)
        encoded = json.dumps(config, ensure_ascii=False)
        with self._connect() as conn:
            count_row = conn.execute(
                "SELECT COUNT(*) AS cnt FROM user_chart_presets WHERE user_id = ?",
                (int(user_id),),
            ).fetchone()
            if int(count_row["cnt"]) >= MAX_CHART_PRESETS_PER_USER:
                raise FeatureLimitError(f"Mỗi tài khoản chỉ có thể lưu tối đa {MAX_CHART_PRESETS_PER_USER} góc nhìn biểu đồ.")
            row = conn.execute(
                """
                INSERT INTO user_chart_presets (user_id, name, config_json, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?)
                RETURNING id, name, config_json, created_at, updated_at
                """,
                (int(user_id), clean_name, encoded, ts, ts),
            ).fetchone()
        return self._preset_dict(row)

    def delete_chart_preset(self, user_id: int, preset_id: int) -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM user_chart_presets WHERE user_id = ? AND id = ?",
                (int(user_id), int(preset_id)),
            )
            return (cur.rowcount or 0) > 0

    # ------------------------------------------------------------------
    # Collection user metadata (custom alias, tags, note)
    # ------------------------------------------------------------------
    @staticmethod
    def _meta_dict(row) -> dict:
        try:
            tags = json.loads(row["tags_json"])
        except (TypeError, ValueError):
            tags = []
        return {
            "collection_id": str(row["collection_id"]),
            "custom_name": str(row["custom_name"] or ""),
            "note": str(row["note"] or ""),
            "tags": tags if isinstance(tags, list) else [],
            "updated_at": int(row["updated_at"]),
        }

    def list_collection_meta(self, user_id: int) -> dict[str, dict]:
        with self._connect(read_only=True) as conn:
            rows = conn.execute(
                """
                SELECT collection_id, custom_name, note, tags_json, updated_at
                FROM collection_user_meta
                WHERE user_id = ?
                """,
                (int(user_id),),
            ).fetchall()
        return {str(r["collection_id"]): self._meta_dict(r) for r in rows}

    def upsert_collection_meta(
        self,
        user_id: int,
        collection_id: str,
        *,
        custom_name: str = "",
        note: str = "",
        tags: list[str] | None = None,
        now: int | None = None,
    ) -> dict:
        clean_name = " ".join(str(custom_name or "").strip().split())[:120]
        clean_note = str(note or "").strip()[:500]
        clean_tags = _normalize_tags(tags)
        ts = int(time.time()) if now is None else int(now)
        with self._connect() as conn:
            if not clean_name and not clean_note and not clean_tags:
                conn.execute(
                    "DELETE FROM collection_user_meta WHERE user_id = ? AND collection_id = ?",
                    (int(user_id), str(collection_id)),
                )
                return {
                    "collection_id": str(collection_id),
                    "custom_name": "",
                    "note": "",
                    "tags": [],
                    "updated_at": ts,
                }
            row = conn.execute(
                """
                INSERT INTO collection_user_meta (user_id, collection_id, custom_name, note, tags_json, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT (user_id, collection_id) DO UPDATE SET
                    custom_name = excluded.custom_name,
                    note = excluded.note,
                    tags_json = excluded.tags_json,
                    updated_at = excluded.updated_at
                RETURNING collection_id, custom_name, note, tags_json, updated_at
                """,
                (int(user_id), str(collection_id), clean_name, clean_note, json.dumps(clean_tags, ensure_ascii=False), ts),
            ).fetchone()
        return self._meta_dict(row)

    def delete_collection_meta(self, user_id: int, collection_id: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "DELETE FROM collection_user_meta WHERE user_id = ? AND collection_id = ?",
                (int(user_id), str(collection_id)),
            )
