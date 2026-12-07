"""Evaluate user weather threshold alert rules against refreshed or latest observations."""
from collections import defaultdict
from datetime import datetime, timedelta, timezone
import logging
import math
import re
import time

from backend.app.storage.collection_repository import CollectionRepository
from backend.app.storage.user_features_repository import UserFeaturesRepository

logger = logging.getLogger(__name__)

ALERT_VARIABLE_META: dict[str, tuple[str, str]] = {
    "temperature_2m": ("Nhiệt độ 2m", "°C"),
    "temperature": ("Nhiệt độ 2m", "°C"),
    "apparent_temperature": ("Nhiệt độ cảm nhận", "°C"),
    "dewpoint_2m": ("Điểm sương 2m", "°C"),
    "dewpoint": ("Điểm sương 2m", "°C"),
    "precipitation": ("Lượng mưa", "mm"),
    "rain": ("Mưa rào", "mm"),
    "relative_humidity_2m": ("Độ ẩm tương đối", "%"),
    "wind_speed_10m": ("Tốc độ gió 10m", "m/s"),
    "wind_speed": ("Tốc độ gió 10m", "m/s"),
    "wind_gusts_10m": ("Gió giật 10m", "m/s"),
    "surface_pressure": ("Áp suất mặt đất", "hPa"),
    "cloud_cover": ("Độ che phủ mây", "%"),
    "shortwave_radiation": ("Bức xạ sóng ngắn", "MJ/m²"),
}

_VARIABLE_ALIASES: dict[str, tuple[str, ...]] = {
    "temperature_2m": ("temperature_2m", "2m_temperature", "temperature", "t2m"),
    "temperature": ("temperature", "2m_temperature", "temperature_2m", "t2m"),
    "2m_temperature": ("2m_temperature", "temperature_2m", "temperature", "t2m"),
    "dewpoint_2m": ("dewpoint_2m", "2m_dewpoint_temperature", "dewpoint", "d2m"),
    "dewpoint": ("dewpoint", "2m_dewpoint_temperature", "dewpoint_2m", "d2m"),
    "precipitation": ("precipitation", "total_precipitation", "rain", "tp"),
    "total_precipitation": ("total_precipitation", "precipitation", "rain", "tp"),
    "wind_speed_10m": ("wind_speed_10m", "wind_speed", "10m_wind_speed"),
    "wind_speed": ("wind_speed", "wind_speed_10m", "10m_wind_speed"),
    "shortwave_radiation": ("shortwave_radiation", "surface_solar_radiation_downwards", "solar_radiation"),
    "relative_humidity_2m": ("relative_humidity_2m", "2m_relative_humidity", "relative_humidity"),
    "surface_pressure": ("surface_pressure", "pressure_msl", "mean_sea_level_pressure"),
    "rain": ("rain", "showers", "precipitation", "total_precipitation"),
}

_OPERATOR_LABELS = {
    ">": "vượt trên",
    ">=": "đạt từ",
    "<": "giảm dưới",
    "<=": "ở mức tối đa",
}

_VN_TZ = timezone(timedelta(hours=7))


def clean_place_label(place_name: str | None, fallback: str) -> str:
    raw = str(place_name or "").strip()
    cleaned = re.sub(r"\s*\(-?\d+(?:\.\d+)?\s*,\s*-?\d+(?:\.\d+)?\)\s*$", "", raw).strip()
    return cleaned or raw or fallback


def _matches_threshold(value: float, operator: str, threshold: float) -> bool:
    if operator == ">":
        return value > threshold
    if operator == ">=":
        return value >= threshold
    if operator == "<":
        return value < threshold
    if operator == "<=":
        return value <= threshold
    return False


def _format_vn_time(time_utc: str) -> str:
    try:
        parsed = datetime.fromisoformat(time_utc)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(_VN_TZ).strftime("%H:%M %d/%m/%Y")
    except ValueError:
        return time_utc


def _normalize_observation_value(variable: str, unit: str, value: float) -> float:
    """Convert canonical stored units (e.g. Kelvin) to the display units used by alert rules."""
    clean_unit = unit.strip()
    if clean_unit.upper() == "K":
        return round(value - 273.15, 6)
    if clean_unit == "Pa" and "pressure" in variable:
        return round(value / 100.0, 6)
    if clean_unit == "m" and variable in ("precipitation", "total_precipitation", "rain", "tp"):
        return round(value * 1000.0, 6)
    return value


def _extract_variable_series(observations: list[tuple]) -> dict[str, list[tuple[str, float]]]:
    """Build variable -> [(time_utc, normalized_value)] including derived wind_speed_10m from u/v."""
    by_var: dict[str, list[tuple[str, float]]] = defaultdict(list)
    u_by_time: dict[str, float] = {}
    v_by_time: dict[str, float] = {}

    for rec in observations:
        # Format: (collection_id, dataset, variable, lat, lon, time_utc, unit, value)
        variable = str(rec[2])
        time_utc = str(rec[5])
        unit = str(rec[6] or "")
        try:
            raw_value = float(rec[7])
        except (TypeError, ValueError):
            continue
        if not math.isfinite(raw_value):
            continue
        value = _normalize_observation_value(variable, unit, raw_value)
        by_var[variable].append((time_utc, value))
        if variable in ("u_component_of_wind_10m", "10m_u_component_of_wind", "u10"):
            u_by_time[time_utc] = value
        elif variable in ("v_component_of_wind_10m", "10m_v_component_of_wind", "v10"):
            v_by_time[time_utc] = value

    if "wind_speed_10m" not in by_var and "wind_speed" not in by_var and u_by_time and v_by_time:
        derived = [
            (t, math.hypot(u_by_time[t], v_by_time[t]))
            for t in sorted(set(u_by_time).intersection(v_by_time))
        ]
        if derived:
            by_var["wind_speed_10m"] = derived
            by_var["wind_speed"] = derived

    return by_var


def _lookup_points(by_var: dict[str, list[tuple[str, float]]], variable: str) -> list[tuple[str, float]]:
    for candidate in _VARIABLE_ALIASES.get(variable, (variable,)):
        pts = by_var.get(candidate)
        if pts:
            return pts
    return []


def evaluate_collection_alerts(
    auth_repo,
    user_id: int,
    collection_id: str,
    observations: list[tuple],
    place_name: str,
    *,
    now: int | None = None,
    bypass_cooldown: bool = False,
) -> list[dict]:
    """Check enabled rules for (user_id, collection_id) and emit personal system notifications."""
    db_path = getattr(auth_repo, "_db_path", None) or getattr(auth_repo, "db_path", None)
    if not observations or not db_path:
        return []

    checked_at = int(time.time()) if now is None else int(now)
    feature_repo = UserFeaturesRepository(db_path)
    rules = feature_repo.list_alert_rules(user_id, collection_id=collection_id, enabled_only=True)
    if not rules:
        return []

    by_var = _extract_variable_series(observations)
    place = clean_place_label(place_name, collection_id)
    triggered: list[dict] = []

    for rule in rules:
        cooldown_secs = int(rule["cooldown_minutes"]) * 60
        last_at = rule.get("last_triggered_at")
        if not bypass_cooldown and last_at is not None and checked_at - int(last_at) < cooldown_secs:
            continue

        points = _lookup_points(by_var, rule["variable"])
        if not points:
            continue

        operator = rule["operator"]
        threshold = float(rule["threshold"])
        breaches = [(t, v) for t, v in points if _matches_threshold(v, operator, threshold)]
        if not breaches:
            continue

        # Pick the most extreme breach (highest for >/>=, lowest for </<=)
        extreme_time, extreme_value = (
            max(breaches, key=lambda item: (item[1], item[0]))
            if operator in (">", ">=")
            else min(breaches, key=lambda item: (item[1], item[0]))
        )

        var_label, var_unit = ALERT_VARIABLE_META.get(rule["variable"], (rule["variable"], ""))
        unit_suffix = f" {var_unit}" if var_unit else ""
        op_phrase = _OPERATOR_LABELS.get(operator, operator)
        title = f"Cảnh báo {var_label}: {place}"
        message = (
            f"{var_label} tại {place} ghi nhận {extreme_value:.1f}{unit_suffix} "
            f"({op_phrase} ngưỡng {threshold:g}{unit_suffix}) lúc {_format_vn_time(extreme_time)}."
        )

        if hasattr(auth_repo, "create_system_notification"):
            auth_repo.create_system_notification(
                int(user_id),
                title=title,
                message=message,
                level="warning",
                event_type=f"weather_alert:{rule['id']}",
                cooldown_seconds=0 if bypass_cooldown else cooldown_secs,
                now=checked_at,
            )

        feature_repo.mark_alert_triggered(user_id, rule["id"], extreme_value, checked_at)
        triggered.append({
            "rule_id": rule["id"],
            "variable": rule["variable"],
            "value": round(extreme_value, 2),
            "threshold": threshold,
            "operator": operator,
            "time_utc": extreme_time,
            "message": message,
        })

    return triggered


def check_collection_latest_alerts(
    auth_repo,
    collection_repo: CollectionRepository,
    user_id: int,
    collection_id: str,
    *,
    lookback_hours: int = 48,
    now: int | None = None,
) -> dict:
    """Evaluate alerts immediately against the latest stored window of a collection."""
    entry = collection_repo.get(collection_id)
    if entry is None:
        raise LookupError("Không tìm thấy bộ dữ liệu.")

    with collection_repo._connect(read_only=True) as conn:
        latest_row = conn.execute(
            "SELECT MAX(time_utc) AS max_t FROM collection_observations WHERE collection_id = ?",
            (collection_id,),
        ).fetchone()
        max_time = latest_row["max_t"] if latest_row else None
        if not max_time:
            return {"checked": 0, "triggered": []}
        try:
            cutoff_dt = datetime.fromisoformat(str(max_time)) - timedelta(hours=max(1, lookback_hours))
            cutoff = cutoff_dt.isoformat(timespec="microseconds")
        except ValueError:
            cutoff = ""
        rows = conn.execute(
            """
            SELECT collection_id, dataset, variable, grid_latitude, grid_longitude, time_utc, unit, value
            FROM collection_observations
            WHERE collection_id = ? AND time_utc >= ?
            ORDER BY time_utc ASC
            """,
            (collection_id, cutoff),
        ).fetchall()

    observations = [tuple(r) for r in rows]
    place_name = str(entry.get("metadata", {}).get("place_name") or collection_id)
    triggered = evaluate_collection_alerts(
        auth_repo,
        user_id,
        collection_id,
        observations,
        place_name,
        now=now,
        bypass_cooldown=True,
    )
    return {"checked": len(observations), "triggered": triggered}
