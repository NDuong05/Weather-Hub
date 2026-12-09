"""ERA v2 Layer 1 ML Engine: chart statistics, quality grading, robust trend, anomalies & 24h ML forecast."""
from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
import re

import numpy as np
import pandas as pd
from scipy.stats import kendalltau, theilslopes

from ml.data_loader import normalize_observations_df
from ml.units import clean_place_name

_CACHE: dict[str, object] = {}

_VARIABLE_LABELS_VI: dict[str, str] = {
    "2m_temperature": "Nhiệt độ ở độ cao 2 m",
    "temperature": "Nhiệt độ ở độ cao 2 m",
    "temperature_2m": "Nhiệt độ ở độ cao 2 m",
    "2m_dewpoint_temperature": "Điểm sương ở độ cao 2 m",
    "dewpoint": "Điểm sương ở độ cao 2 m",
    "total_precipitation": "Lượng mưa",
    "precipitation": "Lượng mưa",
    "showers": "Mưa rào",
    "wind_speed": "Tốc độ gió ở độ cao 10 m",
    "wind_speed_10m": "Tốc độ gió ở độ cao 10 m",
    "wind_direction": "Hướng gió ở độ cao 10 m",
    "wind_gusts_10m": "Gió giật ở độ cao 10 m",
    "relative_humidity_2m": "Độ ẩm tương đối ở độ cao 2 m",
    "pressure_msl": "Áp suất mực nước biển",
    "surface_pressure": "Áp suất mặt đất",
    "surface_solar_radiation_downwards": "Bức xạ sóng ngắn",
    "solar_radiation": "Bức xạ mặt trời",
    "cloud_cover": "Độ che phủ mây",
    "visibility": "Tầm nhìn",
}

_ALERT_VAR_MAP: dict[str, str] = {
    "2m_temperature": "temperature_2m",
    "temperature": "temperature_2m",
    "total_precipitation": "precipitation",
    "wind_speed": "wind_speed_10m",
    "pressure_msl": "surface_pressure",
    "surface_solar_radiation_downwards": "shortwave_radiation",
}

_FORECAST_VAR_MAP: dict[str, str] = {
    "2m_temperature": "2m_temperature",
    "temperature": "2m_temperature",
    "temperature_2m": "2m_temperature",
    "wind_speed": "wind_speed",
    "wind_speed_10m": "wind_speed",
    "total_precipitation": "total_precipitation",
    "precipitation": "total_precipitation",
}


def _bundle(name: str) -> dict | None:
    if name not in _CACHE:
        try:
            import joblib

            artifact = Path(__file__).resolve().parents[3] / "ml" / "artifacts" / name
            _CACHE[name] = joblib.load(artifact) if artifact.is_file() else None
        except Exception:
            _CACHE[name] = None
    val = _CACHE.get(name)
    return val if isinstance(val, dict) else None


def get_ml_status() -> dict:
    anomaly = _bundle("anomaly_models.joblib")
    forecast = _bundle("forecast_24h.joblib")
    return {
        "ml_ready": bool(anomaly or forecast),
        "anomaly_model_loaded": bool(anomaly),
        "forecast_model_loaded": bool(forecast),
        "anomaly_version": (anomaly or {}).get("version"),
        "forecast_version": (forecast or {}).get("version"),
    }


def _empty_forecast() -> dict:
    return {"available": False, "horizons": [], "next_24h_min": None, "next_24h_max": None, "peak_time_vn": None}


def _to_vn_naive(series: pd.Series) -> pd.Series:
    ts = pd.to_datetime(series, utc=True, errors="coerce")
    return (ts + pd.Timedelta(hours=7)).dt.tz_localize(None)


def _format_vn(ts: pd.Timestamp | None) -> str:
    if ts is None or pd.isna(ts):
        return ""
    return ts.strftime("%H:%M %d/%m/%Y")


def _extract_coverage_and_gaps(series_payload: dict, valid_count: int) -> tuple[float, int, float]:
    expected = series_payload.get("expected_count")
    available = series_payload.get("available_count")
    if "coverage_pct" in series_payload and series_payload["coverage_pct"] is not None:
        coverage_pct = float(series_payload["coverage_pct"])
    elif "coverage" in series_payload and series_payload["coverage"] is not None:
        raw_cov = float(series_payload["coverage"])
        coverage_pct = raw_cov * 100.0 if raw_cov <= 1.0 else raw_cov
    elif expected:
        coverage_pct = 100.0 * (float(available if available is not None else valid_count) / float(expected))
    else:
        coverage_pct = 100.0 if valid_count > 0 else 0.0
    coverage_pct = max(0.0, min(100.0, coverage_pct))

    if expected is not None and available is not None:
        missing_count = max(0, int(expected) - int(available))
    else:
        missing_count = int(series_payload.get("missing_count") or 0)

    max_gap = float(series_payload.get("max_gap_hours") or 0.0)
    missing_ranges = series_payload.get("missing_ranges") or []
    for item in missing_ranges:
        if isinstance(item, dict) and item.get("count") is not None:
            max_gap = max(max_gap, float(item["count"]))
    return coverage_pct, missing_count, max_gap


def compute_chart_context(
    series_payload: dict,
    *,
    place_name: str,
    variable: str,
    variable_label: str,
    unit: str,
    source: str,
    frequency: str,
    compare_payload: dict | None = None,
    compare_place_name: str | None = None,
    station_wide_df: pd.DataFrame | None = None,
    latitude: float = 16.0,
    longitude: float = 106.0,
) -> dict:
    clean_place = clean_place_name(place_name, fallback=place_name or "Trạm quan trắc")
    pretty_label = _VARIABLE_LABELS_VI.get(variable, variable_label or variable)

    rows = series_payload.get("data") or []
    df = pd.DataFrame(rows)
    if df.empty or "value" not in df.columns:
        df = pd.DataFrame(columns=["time", "value"])
    df["value"] = pd.to_numeric(df["value"], errors="coerce")
    df = df.dropna(subset=["value"]).reset_index(drop=True)

    vals = df["value"].to_numpy(dtype=np.float64)
    times_vn = _to_vn_naive(df["time"]) if "time" in df.columns and len(df) else pd.Series(dtype="datetime64[ns]")
    raw_times = df["time"].astype(str).tolist() if "time" in df.columns and len(df) else []

    hours = len(vals)
    coverage_pct, missing_count, max_gap = _extract_coverage_and_gaps(series_payload, hours)

    if coverage_pct >= 98.0 and max_gap <= 2.0:
        grade = "A"
    elif coverage_pct >= 90.0 and max_gap <= 12.0:
        grade = "B"
    elif coverage_pct >= 75.0:
        grade = "C"
    else:
        grade = "D"

    warnings: list[str] = []
    if coverage_pct < 75.0:
        warnings.append(f"Độ phủ dữ liệu thấp ({coverage_pct:.1f}%, thiếu {missing_count} mốc) — không nên kết luận xu hướng chắc chắn.")
    elif coverage_pct < 90.0:
        warnings.append(f"Độ phủ dữ liệu ở mức {coverage_pct:.1f}% (thiếu {missing_count} mốc), cần lưu ý khi so sánh.")
    if max_gap > 12.0:
        warnings.append(f"Có khoảng trống liên tục dài nhất {int(round(max_gap))} giờ.")

    def _point(idx: int) -> dict:
        return {
            "value": round(float(vals[idx]), 2),
            "time_vn": _format_vn(times_vn.iloc[idx]) if idx < len(times_vn) else "",
        }

    diurnal_range_avg: float | None = None
    if hours >= 24 and len(times_vn) == hours:
        daily_df = pd.DataFrame({"day": times_vn.dt.date, "val": vals})
        grouped = daily_df.groupby("day")["val"].agg(["min", "max", "count"])
        full_days = grouped[grouped["count"] >= 12]
        if not full_days.empty:
            diurnal_range_avg = round(float((full_days["max"] - full_days["min"]).mean()), 2)

    stats = {
        "min": _point(int(np.argmin(vals))) if hours else {"value": None, "time_vn": ""},
        "max": _point(int(np.argmax(vals))) if hours else {"value": None, "time_vn": ""},
        "mean": round(float(np.mean(vals)), 2) if hours else None,
        "median": round(float(np.median(vals)), 2) if hours else None,
        "std": round(float(np.std(vals)), 2) if hours else None,
        "p10": round(float(np.percentile(vals, 10)), 2) if hours else None,
        "p90": round(float(np.percentile(vals, 90)), 2) if hours else None,
        "diurnal_range_avg": diurnal_range_avg,
    }

    trend = {
        "direction": "insufficient_data",
        "slope_per_day": None,
        "p_value": None,
        "significant": False,
        "summary_vi": "Chưa đủ dữ liệu hoặc độ phủ để kết luận xu hướng.",
    }
    if "wind_direction" in variable:
        trend = {
            "direction": "circular",
            "slope_per_day": None,
            "p_value": None,
            "significant": False,
            "summary_vi": "Hướng gió là đại lượng góc (0–360°), không tính xu hướng tuyến tính.",
        }
    elif hours >= 24 and coverage_pct >= 50.0 and float(np.std(vals)) > 1e-9:
        x = np.arange(hours, dtype=np.float64)
        slope_raw, _, _, _ = theilslopes(vals, x)
        _, p_val = kendalltau(x, vals)
        p_num = float(p_val) if np.isfinite(p_val) else 1.0
        scale = 24.0 if frequency == "hourly" else 1.0
        slope_day = float(slope_raw) * scale
        sig = p_num < 0.05
        unit_s = f" {unit}" if unit else ""
        if not sig or abs(slope_day) < 0.01:
            direction = "stable"
            summary_vi = "ổn định, dao động quanh mức trung bình"
        elif slope_day > 0:
            direction = "increasing_strong" if abs(slope_day) >= 0.15 else "increasing_slight"
            adj = "tăng rõ rệt" if direction == "increasing_strong" else "tăng nhẹ"
            summary_vi = f"{adj} khoảng +{slope_day:.2f}{unit_s}/ngày (có ý nghĩa thống kê)"
        else:
            direction = "decreasing_strong" if abs(slope_day) >= 0.15 else "decreasing_slight"
            adj = "giảm rõ rệt" if direction == "decreasing_strong" else "giảm nhẹ"
            summary_vi = f"{adj} khoảng {slope_day:.2f}{unit_s}/ngày (có ý nghĩa thống kê)"
        trend = {
            "direction": direction,
            "slope_per_day": round(slope_day, 3),
            "p_value": round(p_num, 4),
            "significant": sig,
            "summary_vi": summary_vi,
        }

    anomalies: list[dict] = []
    if hours >= 24 and frequency == "hourly":
        try:
            from ml.train_anomaly import detect_series_anomalies

            iso_lookup = {
                times_vn.iloc[idx]: raw_times[idx]
                for idx in range(hours)
                if pd.notna(times_vn.iloc[idx])
            }
            detected = detect_series_anomalies(
                pd.DataFrame({"time_vn": times_vn, "value": vals}),
                variable,
                _bundle("anomaly_models.joblib"),
                max_anomalies=8,
            )
            for item in detected:
                ts_vn = pd.Timestamp(item["time_vn"])
                ts_utc = pd.Timestamp(item["time_utc"])
                matched_iso = iso_lookup.get(ts_vn) or f"{ts_vn.strftime('%Y-%m-%dT%H:%M:%S')}+07:00"
                anomalies.append({
                    "time_utc": ts_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "time_vn": _format_vn(ts_vn),
                    "time_iso": matched_iso,
                    "plot_x": str(item.get("plot_x") or ts_vn.strftime("%Y-%m-%d %H:%M")),
                    "value": round(float(item["value"]), 2),
                    "expected": round(float(item["expected"]), 2),
                    "delta": round(float(item["delta"]), 2),
                    "score": round(float(item["score"]), 3),
                    "severity": str(item["severity"]),
                    "reason_code": str(item["reason_code"]),
                    "reason_vi": str(item["reason_vi"]),
                })
        except Exception:
            anomalies = []

    suggested_alert = None
    if hours >= 12 and "wind_direction" not in variable:
        alert_var = _ALERT_VAR_MAP.get(variable, variable)
        p95 = round(float(np.percentile(vals, 95)), 1)
        if variable in ("total_precipitation", "precipitation", "showers"):
            threshold = max(5.0, p95)
            rationale = "Cảnh báo mưa lớn theo phân vị P95 (tối thiểu 5.0 mm/h)"
        else:
            threshold = p95
            rationale = "Ngưỡng P95 của giai đoạn đang xem"
        suggested_alert = {
            "variable": alert_var,
            "operator": ">=",
            "threshold": threshold,
            "rationale": rationale,
        }

    forecast_target = _FORECAST_VAR_MAP.get(variable)
    ml_forecast = _empty_forecast()
    if station_wide_df is not None and forecast_target and frequency == "hourly":
        try:
            from ml.train_forecast import predict_24h_from_station_wide

            ml_forecast = predict_24h_from_station_wide(
                station_wide_df,
                forecast_target,
                _bundle("forecast_24h.joblib"),
                latitude=latitude,
                longitude=longitude,
            )
        except Exception:
            ml_forecast = _empty_forecast()

    context: dict = {
        "schema_version": "era.chart.v1",
        "mode": "compare" if compare_payload else "single",
        "place": clean_place,
        "latitude": round(float(latitude), 4),
        "longitude": round(float(longitude), 4),
        "source": source,
        "variable": variable,
        "variable_label": pretty_label,
        "unit": unit,
        "frequency": frequency,
        "period": {
            "start_vn": _format_vn(times_vn.iloc[0]) if hours else "",
            "end_vn": _format_vn(times_vn.iloc[-1]) if hours else "",
            "hours": hours,
        },
        "quality": {
            "coverage_pct": round(coverage_pct, 1),
            "missing_count": missing_count,
            "max_gap_hours": round(max_gap, 1),
            "grade": grade,
            "warnings": warnings,
        },
        "stats": stats,
        "trend": trend,
        "anomalies": anomalies,
        "suggested_alert": suggested_alert,
        "ml_forecast_24h": ml_forecast,
    }

    if compare_payload:
        cmp_rows = compare_payload.get("data") or []
        cmp_df = pd.DataFrame(cmp_rows)
        if not cmp_df.empty and "value" in cmp_df.columns:
            cmp_df["value"] = pd.to_numeric(cmp_df["value"], errors="coerce")
            cmp_df = cmp_df.dropna(subset=["value"])
            merged = pd.merge(
                df[["time", "value"]].rename(columns={"value": "a"}),
                cmp_df[["time", "value"]].rename(columns={"value": "b"}),
                on="time",
                how="inner",
            )
            overlap = len(merged)
            clean_b = clean_place_name(compare_place_name, fallback=compare_place_name or "Chuỗi B")
            if overlap > 0:
                diff = merged["a"].to_numpy(dtype=np.float64) - merged["b"].to_numpy(dtype=np.float64)
                d_mean = round(float(np.mean(diff)), 2)
                d_max = round(float(np.max(diff)), 2)
                d_min = round(float(np.min(diff)), 2)
                corr = (
                    round(float(np.corrcoef(merged["a"], merged["b"])[0, 1]), 3)
                    if overlap >= 3 and float(np.std(merged["a"])) > 1e-9 and float(np.std(merged["b"])) > 1e-9
                    else None
                )
                relation = "cao hơn" if d_mean > 0 else "thấp hơn" if d_mean < 0 else "tương đương"
                unit_s = f" {unit}" if unit else ""
                context["comparison"] = {
                    "place_a": clean_place,
                    "place_b": clean_b,
                    "overlap_hours": overlap,
                    "delta_mean": d_mean,
                    "delta_max": d_max,
                    "delta_min": d_min,
                    "correlation_r": corr,
                    "summary_vi": f"{clean_place} trung bình {relation} {clean_b} {abs(d_mean):.2f}{unit_s} trên {overlap} mốc trùng khớp.",
                }
    return context


def _load_recent_station_wide(collection_service, collection_id: str, lookback_hours: int = 240) -> pd.DataFrame | None:
    repo = getattr(collection_service, "repository", None)
    if repo is None or not hasattr(repo, "_connect"):
        return None
    try:
        with repo._connect() as conn:
            latest_row = conn.execute(
                "SELECT MAX(time_utc) AS max_t FROM collection_observations WHERE collection_id = ?",
                (collection_id,),
            ).fetchone()
            max_time = latest_row[0] if latest_row else None
            if not max_time:
                return None
            cutoff = (datetime.fromisoformat(str(max_time)) - timedelta(hours=lookback_hours)).isoformat(timespec="microseconds")
            rows = conn.execute(
                """
                SELECT collection_id, '' AS place_name, grid_latitude, grid_longitude, time_utc, variable, unit, value
                FROM collection_observations
                WHERE collection_id = ? AND time_utc >= ?
                ORDER BY time_utc ASC
                """,
                (collection_id, cutoff),
            ).fetchall()
        if not rows:
            return None
        raw_df = pd.DataFrame(
            [tuple(r) for r in rows],
            columns=["collection_id", "place_name", "grid_latitude", "grid_longitude", "time_utc", "variable", "unit", "value"],
        )
        clean_df = normalize_observations_df(raw_df)
        if clean_df.empty:
            return None
        wide = clean_df.pivot_table(index="time_vn", columns="variable", values="value", aggfunc="last").sort_index()
        return wide if len(wide) >= 25 else None
    except Exception:
        return None


def analyze_collection_chart(
    collection_service,
    collection_id: str,
    *,
    variable: str,
    latitude: float | None = None,
    longitude: float | None = None,
    start: str | None = None,
    end: str | None = None,
    frequency: str = "hourly",
    aggregation: str = "auto",
    mode: str = "single",
    compare_collection_id: str | None = None,
    compare_latitude: float | None = None,
    compare_longitude: float | None = None,
) -> dict:
    operation = "timeseries" if frequency == "hourly" else "aggregate"
    payload = collection_service.query(
        collection_id,
        operation=operation,
        variable=variable,
        latitude=latitude,
        longitude=longitude,
        start=start,
        end=end,
        frequency=frequency,
        aggregation=aggregation,
    )
    compare_payload = None
    compare_place = None
    if mode == "compare" and compare_collection_id:
        compare_payload = collection_service.query(
            compare_collection_id,
            operation=operation,
            variable=variable,
            latitude=compare_latitude,
            longitude=compare_longitude,
            start=start,
            end=end,
            frequency=frequency,
            aggregation=aggregation,
        )
        compare_place = str(compare_payload.get("place_name") or compare_collection_id)

    station_wide = _load_recent_station_wide(collection_service, collection_id) if frequency == "hourly" else None
    grid_loc = payload.get("grid_location") or payload.get("location") or {}
    lat = float(latitude if latitude is not None else grid_loc.get("latitude", 16.0))
    lon = float(longitude if longitude is not None else grid_loc.get("longitude", 106.0))

    return compute_chart_context(
        payload,
        place_name=str(payload.get("place_name") or collection_id),
        variable=variable,
        variable_label=_VARIABLE_LABELS_VI.get(variable, variable),
        unit=str(payload.get("unit") or ""),
        source=str(payload.get("source") or "open_meteo"),
        frequency=frequency,
        compare_payload=compare_payload,
        compare_place_name=compare_place,
        station_wide_df=station_wide,
        latitude=lat,
        longitude=lon,
    )


def build_deterministic_narrative(context: dict) -> str:
    q = context["quality"]
    s = context["stats"]
    t = context["trend"]
    anomalies = context.get("anomalies") or []
    unit_s = f" {context['unit']}" if context.get("unit") else ""
    lines: list[str] = []

    lines.append(
        f"**1. Tổng quan:** {context['place']} — {context['variable_label']} "
        f"({context['period']['start_vn']} → {context['period']['end_vn']}, {context['period']['hours']} mốc): "
        f"trung bình {s['mean']}{unit_s} (trung vị {s['median']}{unit_s}, độ lệch chuẩn {s['std']}{unit_s})."
    )
    diurnal_note = f" Biên độ ngày–đêm trung bình {s['diurnal_range_avg']}{unit_s}." if s.get("diurnal_range_avg") is not None else ""
    lines.append(
        f"**2. Cực trị & Xu hướng:** Cao nhất {s['max']['value']}{unit_s} lúc {s['max']['time_vn']}; "
        f"thấp nhất {s['min']['value']}{unit_s} lúc {s['min']['time_vn']}.{diurnal_note} Xu hướng: {t['summary_vi']}."
    )

    if anomalies:
        top = anomalies[0]
        anom_text = (
            f"Phát hiện {len(anomalies)} điểm bất thường; nổi bật nhất lúc {top['time_vn']} "
            f"({top['value']}{unit_s} — {top['reason_vi']})."
        )
    else:
        anom_text = "Không ghi nhận điểm đột biến bất thường vượt ngưỡng."
    warn_text = f" Lưu ý: {' '.join(q['warnings'])}" if q.get("warnings") else ""
    lines.append(
        f"**3. Bất thường & Độ tin cậy:** Độ phủ {q['coverage_pct']}% (hạng {q['grade']}). {anom_text}{warn_text}"
    )

    action_parts: list[str] = []
    if context.get("suggested_alert"):
        al = context["suggested_alert"]
        action_parts.append(f"Gợi ý đặt ngưỡng cảnh báo {al['operator']} {al['threshold']}{unit_s} ({al['rationale']}).")
    fc = context.get("ml_forecast_24h") or {}
    if fc.get("available"):
        action_parts.append(
            f"Dự báo ML 24h tới: dao động {fc['next_24h_min']}–{fc['next_24h_max']}{unit_s}"
            + (f" (đỉnh khoảng {fc['peak_time_vn']})." if fc.get("peak_time_vn") else ".")
        )
    if context.get("comparison"):
        action_parts.append(context["comparison"]["summary_vi"])
    if action_parts:
        lines.append(f"**4. Gợi ý & Tham chiếu:** {' '.join(action_parts)}")

    return "\n\n".join(lines)


def build_suggested_questions(context: dict) -> list[str]:
    questions = ["Giá trị lớn nhất và nhỏ nhất xảy ra lúc nào?"]
    if context.get("anomalies"):
        questions.append("Điểm bất thường nổi bật nhất có gì đáng chú ý?")
    else:
        questions.append("Xu hướng chuỗi dữ liệu này tăng hay giảm?")
    if context["quality"]["coverage_pct"] < 95.0:
        questions.append("Độ phủ dữ liệu này có đủ tin cậy để so sánh không?")
    else:
        questions.append("Nên đặt ngưỡng cảnh báo bao nhiêu cho trạm này?")
    if (context.get("ml_forecast_24h") or {}).get("available"):
        questions.append("Dự báo tham chiếu 24 giờ tới ra sao?")
    return questions[:4]
