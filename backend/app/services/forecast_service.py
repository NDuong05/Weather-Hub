"""Open-Meteo current conditions & 7-day forecast service with TTL cache."""
import json
from threading import Lock
import time
import urllib.parse
import urllib.request

from backend.app.providers.errors import ClimateProviderError

FORECAST_API_URL = "https://api.open-meteo.com/v1/forecast"
_CACHE_TTL_SECONDS = 15 * 60
_CACHE_MAX_ENTRIES = 128
_CACHE: dict[tuple[float, float, int], tuple[float, dict]] = {}
_CACHE_LOCK = Lock()

WMO_WEATHER_MAP: dict[int, tuple[str, str]] = {
    0: ("Trời quang", "sun"),
    1: ("Chủ yếu quang mây", "sun"),
    2: ("Ít mây", "partly-cloudy"),
    3: ("Nhiều mây", "cloud"),
    45: ("Có sương mù", "fog"),
    48: ("Sương mù đọng băng", "fog"),
    51: ("Mưa phùn nhẹ", "drizzle"),
    53: ("Mưa phùn vừa", "drizzle"),
    55: ("Mưa phùn dày", "drizzle"),
    56: ("Mưa phùn lạnh nhẹ", "drizzle"),
    57: ("Mưa phùn lạnh dày", "drizzle"),
    61: ("Mưa nhẹ", "rain"),
    63: ("Mưa vừa", "rain"),
    65: ("Mưa to", "rain"),
    66: ("Mưa lạnh nhẹ", "rain"),
    67: ("Mưa lạnh nặng", "rain"),
    71: ("Tuyết nhẹ", "snow"),
    73: ("Tuyết vừa", "snow"),
    75: ("Tuyết dày", "snow"),
    77: ("Mưa tuyết hạt", "snow"),
    80: ("Mưa rào nhẹ", "rain"),
    81: ("Mưa rào vừa", "rain"),
    82: ("Mưa rào rất to", "storm"),
    85: ("Mưa tuyết nhẹ", "snow"),
    86: ("Mưa tuyết dày", "snow"),
    95: ("Có dông", "storm"),
    96: ("Dông kèm mưa đá nhẹ", "storm"),
    99: ("Dông kèm mưa đá lớn", "storm"),
}


def describe_wmo_code(code: int | None) -> tuple[str, str]:
    if code is None:
        return ("Không rõ", "cloud")
    return WMO_WEATHER_MAP.get(int(code), ("Biến đổi", "cloud"))


def _safe_float(value) -> float | None:
    if value is None:
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    return num if num == num else None


def _safe_int(value) -> int | None:
    if value is None:
        return None
    try:
        return int(round(float(value)))
    except (TypeError, ValueError):
        return None


def clear_forecast_cache() -> None:
    with _CACHE_LOCK:
        _CACHE.clear()


def _extract_hhmm(value) -> str | None:
    if not value:
        return None
    text = str(value)
    if "T" in text:
        part = text.split("T", 1)[1]
        return part[:5] if len(part) >= 5 else part
    return text[:5]


def fetch_forecast(latitude: float, longitude: float, *, days: int = 7) -> dict:
    days = max(1, min(int(days), 7))
    key = (round(float(latitude), 2), round(float(longitude), 2), days)
    now = time.monotonic()

    with _CACHE_LOCK:
        cached = _CACHE.get(key)
        if cached and now - cached[0] < _CACHE_TTL_SECONDS:
            return cached[1]

    params = urllib.parse.urlencode({
        "latitude": f"{latitude:.4f}",
        "longitude": f"{longitude:.4f}",
        "current": "temperature_2m,relative_humidity_2m,apparent_temperature,precipitation,weather_code,wind_speed_10m",
        "hourly": "temperature_2m,apparent_temperature,relative_humidity_2m,precipitation_probability,precipitation,weather_code,wind_speed_10m",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,apparent_temperature_max,apparent_temperature_min,sunrise,sunset,uv_index_max,precipitation_sum,precipitation_probability_max,wind_speed_10m_max",
        "timezone": "Asia/Bangkok",
        "forecast_days": days,
    })
    try:
        with urllib.request.urlopen(f"{FORECAST_API_URL}?{params}", timeout=10) as response:
            payload = json.load(response)
    except (OSError, ValueError) as exc:
        raise ClimateProviderError("Không thể tải dữ liệu dự báo từ Open-Meteo.") from exc

    if not isinstance(payload, dict) or payload.get("error"):
        raise ClimateProviderError("Dịch vụ dự báo Open-Meteo trả về phản hồi không hợp lệ.")

    cur_raw = payload.get("current") or {}
    cur_code = _safe_int(cur_raw.get("weather_code"))
    cur_label, cur_icon = describe_wmo_code(cur_code)
    current = {
        "time": cur_raw.get("time"),
        "temperature_2m": _safe_float(cur_raw.get("temperature_2m")),
        "apparent_temperature": _safe_float(cur_raw.get("apparent_temperature")),
        "relative_humidity_2m": _safe_float(cur_raw.get("relative_humidity_2m")),
        "precipitation": _safe_float(cur_raw.get("precipitation")),
        "wind_speed_10m": _safe_float(cur_raw.get("wind_speed_10m")),
        "weather_code": cur_code,
        "weather_label": cur_label,
        "weather_icon": cur_icon,
    }

    daily_raw = payload.get("daily") or {}
    dates = daily_raw.get("time") or []
    codes = daily_raw.get("weather_code") or []
    tmax = daily_raw.get("temperature_2m_max") or []
    tmin = daily_raw.get("temperature_2m_min") or []
    app_max = daily_raw.get("apparent_temperature_max") or []
    app_min = daily_raw.get("apparent_temperature_min") or []
    sunrises = daily_raw.get("sunrise") or []
    sunsets = daily_raw.get("sunset") or []
    uv_max = daily_raw.get("uv_index_max") or []
    precip = daily_raw.get("precipitation_sum") or []
    precip_prob = daily_raw.get("precipitation_probability_max") or []
    wind_max = daily_raw.get("wind_speed_10m_max") or []

    daily = []
    for idx, day_str in enumerate(dates[:days]):
        code = _safe_int(codes[idx]) if idx < len(codes) else None
        label, icon = describe_wmo_code(code)
        daily.append({
            "date": str(day_str),
            "weather_code": code,
            "weather_label": label,
            "weather_icon": icon,
            "temperature_max": _safe_float(tmax[idx]) if idx < len(tmax) else None,
            "temperature_min": _safe_float(tmin[idx]) if idx < len(tmin) else None,
            "apparent_temperature_max": _safe_float(app_max[idx]) if idx < len(app_max) else None,
            "apparent_temperature_min": _safe_float(app_min[idx]) if idx < len(app_min) else None,
            "sunrise": _extract_hhmm(sunrises[idx]) if idx < len(sunrises) else None,
            "sunset": _extract_hhmm(sunsets[idx]) if idx < len(sunsets) else None,
            "uv_index_max": _safe_float(uv_max[idx]) if idx < len(uv_max) else None,
            "precipitation_sum": _safe_float(precip[idx]) if idx < len(precip) else None,
            "precipitation_probability": _safe_int(precip_prob[idx]) if idx < len(precip_prob) else None,
            "wind_speed_max": _safe_float(wind_max[idx]) if idx < len(wind_max) else None,
        })

    hourly_raw = payload.get("hourly") or {}
    h_times = hourly_raw.get("time") or []
    h_temps = hourly_raw.get("temperature_2m") or []
    h_app = hourly_raw.get("apparent_temperature") or []
    h_hum = hourly_raw.get("relative_humidity_2m") or []
    h_prob = hourly_raw.get("precipitation_probability") or []
    h_precip = hourly_raw.get("precipitation") or []
    h_codes = hourly_raw.get("weather_code") or []
    h_wind = hourly_raw.get("wind_speed_10m") or []

    allowed_dates = {entry["date"] for entry in daily}
    hourly = []
    for idx, ts in enumerate(h_times):
        ts_str = str(ts)
        day_part = ts_str[:10]
        if allowed_dates and day_part not in allowed_dates:
            continue
        code = _safe_int(h_codes[idx]) if idx < len(h_codes) else None
        label, icon = describe_wmo_code(code)
        hourly.append({
            "time": ts_str,
            "date": day_part,
            "hour": _extract_hhmm(ts_str) or ts_str[11:16],
            "temperature_2m": _safe_float(h_temps[idx]) if idx < len(h_temps) else None,
            "apparent_temperature": _safe_float(h_app[idx]) if idx < len(h_app) else None,
            "relative_humidity_2m": _safe_float(h_hum[idx]) if idx < len(h_hum) else None,
            "precipitation_probability": _safe_int(h_prob[idx]) if idx < len(h_prob) else None,
            "precipitation": _safe_float(h_precip[idx]) if idx < len(h_precip) else None,
            "wind_speed_10m": _safe_float(h_wind[idx]) if idx < len(h_wind) else None,
            "weather_code": code,
            "weather_label": label,
            "weather_icon": icon,
        })

    result = {
        "latitude": _safe_float(payload.get("latitude")) or float(latitude),
        "longitude": _safe_float(payload.get("longitude")) or float(longitude),
        "timezone": str(payload.get("timezone") or "Asia/Bangkok"),
        "current": current,
        "daily": daily,
        "hourly": hourly,
    }

    with _CACHE_LOCK:
        if len(_CACHE) >= _CACHE_MAX_ENTRIES:
            oldest_key = min(_CACHE, key=lambda k: _CACHE[k][0])
            _CACHE.pop(oldest_key, None)
        _CACHE[key] = (now, result)

    return result
