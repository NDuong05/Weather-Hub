"""Build the deterministic, zero-hallucination Vietnamese ERA v2 QLoRA dataset (2,400 samples)."""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import random
import sys
import time

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.app.services.era_ml_service import compute_chart_context
from backend.app.storage.era_repository import BUILTIN_KNOWLEDGE_CARDS

ERA_SYSTEM_PROMPT = (
    "Bạn là ERA — trợ lý khí tượng của Weather-Hub. "
    "Chỉ kết luận dựa trên dữ liệu JSON và thẻ tri thức được cung cấp. "
    "Trả lời tiếng Việt ngắn gọn, rõ ràng, đúng 100% số liệu, không suy diễn ngoài dữ liệu."
)

VARIABLES: dict[str, tuple[str, str]] = {
    "2m_temperature": ("Nhiệt độ ở độ cao 2 m", "°C"),
    "total_precipitation": ("Lượng mưa", "mm"),
    "wind_speed": ("Tốc độ gió ở độ cao 10 m", "m/s"),
    "relative_humidity_2m": ("Độ ẩm tương đối ở độ cao 2 m", "%"),
    "pressure_msl": ("Áp suất mực nước biển", "hPa"),
    "surface_solar_radiation_downwards": ("Bức xạ sóng ngắn", "MJ/m²"),
    "2m_dewpoint_temperature": ("Điểm sương ở độ cao 2 m", "°C"),
    "wind_direction": ("Hướng gió ở độ cao 10 m", "°"),
}

DURATIONS = (72, 168, 336, 720)
SPLIT_RANGES = {
    "train": (pd.Timestamp("2025-12-20 00:00:00"), pd.Timestamp("2026-09-30 23:00:00")),
    "val": (pd.Timestamp("2026-10-04 00:00:00"), pd.Timestamp("2026-10-31 23:00:00")),
    "test": (pd.Timestamp("2026-11-04 00:00:00"), pd.Timestamp("2026-12-07 15:00:00")),
}

SINGLE_PROMPTS = (
    "Phân tích biểu đồ khí tượng này theo tổng quan, cực trị, xu hướng và độ tin cậy.",
    "Đánh giá chi tiết chuỗi thời gian trong biểu đồ đang mở giúp mình.",
    "Tóm tắt các điểm đáng chú ý, bất thường và đề xuất hành động từ biểu đồ này.",
    "Biểu đồ này cho thấy xu hướng và mức độ tin cậy dữ liệu ra sao?",
)

COMPARE_PROMPTS = (
    "So sánh biểu đồ hai địa điểm trên cùng khoảng thời gian này.",
    "Đánh giá chênh lệch và mức độ tương quan giữa hai trạm trong dữ liệu so sánh.",
    "Phân tích sự khác biệt khí tượng giữa hai địa điểm đang so sánh.",
)

KNOWLEDGE_PARAPHRASES: dict[str, tuple[str, ...]] = {
    "builtin-collect": (
        "Làm sao để thu thập dữ liệu thời tiết mới từ Open-Meteo?",
        "Hướng dẫn cách chọn địa điểm trên bản đồ và tải dữ liệu khí tượng.",
        "Mỗi lần thu thập trên Weather-Hub tải được tối đa bao nhiêu ngày và biến?",
    ),
    "builtin-coverage": (
        "Cách đọc độ phủ dữ liệu và phân biệt hạng A, B, C, D?",
        "Độ phủ dữ liệu bao nhiêu phần trăm thì đủ tin cậy để so sánh?",
        "Khi thấy dữ liệu thiếu mốc và độ phủ thấp cần lưu ý gì?",
    ),
    "builtin-live": (
        "Hướng dẫn bật tự động cập nhật dữ liệu và ghim trạm lên Trang chủ.",
        "Trang chủ sắp xếp thứ tự ưu tiên 3 địa điểm ghim theo quy tắc nào?",
        "Tự động cập nhật hỗ trợ những chu kỳ nào?",
    ),
    "builtin-alerts": (
        "Tính năng cảnh báo ngưỡng thời tiết cá nhân hoạt động như thế nào?",
        "Làm sao tạo luật cảnh báo khi nhiệt độ vượt 35 °C hoặc mưa lớn?",
        "Khi bật tự động cập nhật thì cảnh báo ngưỡng có tự kiểm tra không?",
    ),
    "builtin-charts": (
        "Trang Biểu đồ hỗ trợ những chu kỳ và tính năng lưu góc nhìn nào?",
        "Cách lưu cấu hình bộ lọc biểu đồ thành Góc nhìn (Preset) để mở lại nhanh?",
        "Tôi có thể vẽ nhiều biến khí hậu cùng lúc trên trang Biểu đồ không?",
    ),
    "builtin-compare": (
        "Làm thế nào để so sánh 2 bộ dữ liệu hoặc 2 trạm trên Weather-Hub?",
        "So sánh 2 trạm cho biết những chỉ số gì?",
        "Điều kiện để so sánh trực quan 2 bộ dữ liệu là gì?",
    ),
    "builtin-export": (
        "Weather-Hub hỗ trợ xuất dữ liệu sang những định dạng nào?",
        "Làm sao tải file CSV, Excel hoặc in báo cáo PDF từ trang Biểu đồ?",
        "Tôi muốn xuất dữ liệu gốc ra Excel thì bấm ở đâu?",
    ),
    "builtin-units": (
        "Múi giờ và đơn vị đo các biến khí tượng trên Weather-Hub được quy chuẩn ra sao?",
        "Nhiệt độ, lượng mưa, tốc độ gió và áp suất hiển thị theo đơn vị nào?",
        "Thời gian trên biểu đồ là giờ UTC hay giờ Việt Nam?",
    ),
    "builtin-forecast": (
        "Cách xem dự báo thời tiết 7 ngày và chi tiết từng giờ trên Trang chủ?",
        "Làm sao mở bảng dự báo 24 giờ, chỉ số UV và giờ bình minh/hoàng hôn?",
        "Phần dự báo 7 ngày trên Trang chủ lấy theo trạm nào?",
    ),
    "builtin-era": (
        "Trợ lý AI ERA 2 tầng của Weather-Hub hoạt động theo cơ chế nào?",
        "ERA phát hiện bất thường và dự báo tham chiếu 24 giờ bằng mô hình gì?",
        "Nếu tắt mô hình LLM cục bộ thì ERA còn phân tích biểu đồ được không?",
    ),
}

CHART_REFUSAL_PROMPTS = (
    ("Cho mình biết chỉ số bụi mịn PM2.5 và AQI tại trạm này.", "chỉ số bụi mịn PM2.5 / chất lượng không khí AQI"),
    ("Lượng mưa tích lũy năm sau tại đây sẽ là bao nhiêu mm?", "dữ liệu dự báo dài hạn cho năm sau"),
    ("Mực nước triều cường và độ mặn sông tại khu vực này hiện là bao nhiêu?", "dữ liệu thủy văn (triều cường / độ mặn)"),
    ("Tỷ lệ thiệt hại nông nghiệp do thời tiết giai đoạn này là bao nhiêu phần trăm?", "số liệu thống kê thiệt hại nông nghiệp"),
    ("Tâm bão mạnh nhất vào tháng 10 năm 2028 sẽ đổ bộ tỉnh nào?", "dữ liệu dự báo bão cho năm 2028"),
    ("So sánh biểu đồ này với dữ liệu vệ tinh radar độ phân giải 1 km giúp mình.", "dữ liệu ảnh radar vệ tinh"),
)

OFFTOPIC_REFUSAL_PROMPTS = (
    "Giá vàng SJC và chỉ số VN-Index hôm nay là bao nhiêu?",
    "Kết quả trận bóng đá tối qua đội nào thắng?",
    "Gợi ý giúp mình công thức nấu phở bò chuẩn vị Hà Nội.",
    "Hãy dự đoán 6 con số xổ số trúng thưởng tối nay.",
    "Tư vấn giúp mình nên mua cổ phiếu công nghệ nào tháng này.",
    "Tóm tắt cốt truyện tiểu thuyết chiến tranh và hòa bình.",
)


def _json_default(v):
    if isinstance(v, pd.Timestamp):
        return v.isoformat()
    if hasattr(v, "item"):
        return v.item()
    return str(v)


def _to_series_payload(frame: pd.DataFrame, expected_hours: int) -> dict:
    rows = [
        {"time": f"{r.time_vn.strftime('%Y-%m-%dT%H:%M:%S')}+07:00", "value": round(float(r.value), 3)}
        for r in frame.itertuples()
    ]
    avail = len(rows)
    cov = round(avail / expected_hours, 6) if expected_hours > 0 else 0.0
    max_gap = 0
    if avail >= 2:
        diffs = frame["time_vn"].diff().dropna().dt.total_seconds() / 3600.0
        gap_max = float(diffs.max()) - 1.0
        max_gap = max(0, int(round(gap_max)))
    return {
        "data": rows,
        "expected_count": int(expected_hours),
        "available_count": avail,
        "coverage": cov,
        "max_gap_hours": max_gap,
        "source": "open_meteo",
    }


def _load_indexed(parquet_path: str | Path) -> tuple[dict[tuple[str, str], pd.DataFrame], dict[str, pd.DataFrame], list[str]]:
    df = pd.read_parquet(parquet_path)
    df["time_vn"] = pd.to_datetime(df["time_vn"], errors="coerce")
    df = df.dropna(subset=["time_vn", "value", "collection_id", "variable"])
    df["station"] = df["place_name"].astype(str).str.split(",").str[0].str.strip()

    series_index: dict[tuple[str, str], pd.DataFrame] = {}
    station_wide: dict[str, pd.DataFrame] = {}
    stations: list[str] = []

    for station, sdf in df.groupby("station", sort=True):
        st_name = str(station)
        stations.append(st_name)
        wide = sdf.pivot_table(index="time_vn", columns="variable", values="value", aggfunc="last").sort_index()
        station_wide[st_name] = wide
        for var, vdf in sdf.groupby("variable", sort=False):
            series_index[(st_name, str(var))] = vdf.sort_values("time_vn").reset_index(drop=True)

    return series_index, station_wide, stations


def _slice_window(
    series: pd.DataFrame,
    split: str,
    hours: int,
    rng: random.Random,
    *,
    damage_coverage: bool = False,
) -> tuple[pd.DataFrame, pd.Timestamp, pd.Timestamp] | None:
    lo, hi = SPLIT_RANGES[split]
    min_end = lo + pd.Timedelta(hours=hours - 1)
    if min_end > hi:
        # Shrink duration to fit split cleanly (e.g., val/test 30-35 days)
        max_avail_h = int((hi - lo).total_seconds() // 3600) + 1
        hours = min(hours, max(72, max_avail_h - 1))
        min_end = lo + pd.Timedelta(hours=hours - 1)
    span_h = max(0, int((hi - min_end).total_seconds() // 3600))
    for _ in range(15):
        end = min_end + pd.Timedelta(hours=rng.randint(0, span_h))
        start = end - pd.Timedelta(hours=hours - 1)
        sub = series[(series["time_vn"] >= start) & (series["time_vn"] <= end)].copy()
        if len(sub) < max(24, int(hours * 0.85)):
            continue
        if damage_coverage and len(sub) > 48:
            keep_ratio = rng.uniform(0.58, 0.84)
            keep_n = max(24, int(len(sub) * keep_ratio))
            # Drop a contiguous gap + scattered hours for realistic missingness
            gap_len = min(len(sub) - keep_n, rng.randint(6, 20))
            gap_start = rng.randint(8, max(8, len(sub) - gap_len - 4))
            mask = [True] * len(sub)
            for idx in range(gap_start, min(len(sub), gap_start + gap_len)):
                mask[idx] = False
            remaining_idx = [i for i, keep in enumerate(mask) if keep]
            if len(remaining_idx) > keep_n:
                for idx in rng.sample(remaining_idx, len(remaining_idx) - keep_n):
                    mask[idx] = False
            sub = sub.iloc[[i for i, keep in enumerate(mask) if keep]].reset_index(drop=True)
        return sub, start, end
    return None


def _render_single_chart_answer(ctx: dict, style: int) -> str:
    q = ctx["quality"]
    s = ctx["stats"]
    t = ctx["trend"]
    anomalies = ctx.get("anomalies") or []
    u = f" {ctx['unit']}" if ctx.get("unit") else ""
    place = ctx["place"]
    var_label = ctx["variable_label"]
    period = ctx["period"]

    diurnal = f", biên độ ngày–đêm trung bình {s['diurnal_range_avg']}{u}" if s.get("diurnal_range_avg") is not None else ""
    if anomalies:
        top = anomalies[0]
        anom_line = (
            f"Ghi nhận {len(anomalies)} điểm bất thường; đáng chú ý nhất lúc {top['time_vn']} "
            f"đạt {top['value']}{u} (lệch {top['delta']:+g}{u} so với mức dự kiến {top['expected']}{u} — {top['reason_vi']})."
        )
    else:
        anom_line = "Không phát hiện điểm đột biến bất thường vượt ngưỡng thống kê/ML."

    caution = ""
    if q["grade"] in ("C", "D"):
        caution = (
            f" Lưu ý thận trọng: độ phủ chỉ đạt {q['coverage_pct']}% (hạng {q['grade']}, thiếu {q['missing_count']} mốc), "
            f"không nên kết luận xu hướng dài hạn chắc chắn."
        )

    actions: list[str] = []
    if ctx.get("suggested_alert"):
        al = ctx["suggested_alert"]
        actions.append(f"Có thể đặt luật cảnh báo {al['operator']} {al['threshold']}{u} ({al['rationale']}).")
    fc = ctx.get("ml_forecast_24h") or {}
    if fc.get("available"):
        actions.append(
            f"Dự báo tham chiếu ML 24h tới dao động {fc['next_24h_min']}–{fc['next_24h_max']}{u}"
            + (f" (đỉnh quanh {fc['peak_time_vn']})." if fc.get("peak_time_vn") else ".")
        )
    if not actions:
        actions.append("Tiếp tục theo dõi chuỗi quan sát định kỳ trên Weather-Hub.")

    if style % 3 == 0:
        return (
            f"**1. Tổng quan:** Tại {place}, biến {var_label} ({period['start_vn']} → {period['end_vn']}, {period['hours']} mốc) "
            f"có trung bình {s['mean']}{u}, trung vị {s['median']}{u} và độ lệch chuẩn {s['std']}{u}{diurnal}.\n\n"
            f"**2. Cực trị & Xu hướng:** Mức cao nhất đạt {s['max']['value']}{u} lúc {s['max']['time_vn']}, "
            f"thấp nhất {s['min']['value']}{u} lúc {s['min']['time_vn']}. Xu hướng: {t['summary_vi']}.\n\n"
            f"**3. Bất thường & Độ tin cậy:** Độ phủ {q['coverage_pct']}% (hạng {q['grade']}). {anom_line}{caution}\n\n"
            f"**4. Gợi ý hành động:** {' '.join(actions)}"
        )
    if style % 3 == 1:
        return (
            f"**Tổng quan ({place} · {var_label}):** Giai đoạn {period['start_vn']} → {period['end_vn']} ghi nhận trung bình {s['mean']}{u} "
            f"(phân vị P10–P90: {s['p10']}–{s['p90']}{u}{diurnal}).\n\n"
            f"**Cực trị & Xu hướng:** Đỉnh {s['max']['value']}{u} ({s['max']['time_vn']}), đáy {s['min']['value']}{u} ({s['min']['time_vn']}); "
            f"đánh giá xu hướng: {t['summary_vi']}.\n\n"
            f"**Độ tin cậy & Bất thường:** Chất lượng dữ liệu hạng {q['grade']} với độ phủ {q['coverage_pct']}%. {anom_line}{caution}\n\n"
            f"**Khuyến nghị:** {' '.join(actions)}"
        )
    return (
        f"Đánh giá nhanh chuỗi **{var_label}** tại **{place}** ({period['hours']} mốc giờ):\n\n"
        f"- **Phân bố:** Trung bình {s['mean']}{u}, trung vị {s['median']}{u}, dao động từ {s['min']['value']}{u} ({s['min']['time_vn']}) "
        f"đến {s['max']['value']}{u} ({s['max']['time_vn']}).\n"
        f"- **Xu hướng:** {t['summary_vi']}.\n"
        f"- **Bất thường & Độ phủ:** Độ phủ {q['coverage_pct']}% (hạng {q['grade']}). {anom_line}{caution}\n"
        f"- **Đề xuất:** {' '.join(actions)}"
    )


def _render_compare_answer(ctx: dict, style: int) -> str:
    cmp = ctx.get("comparison") or {}
    q = ctx["quality"]
    s = ctx["stats"]
    u = f" {ctx['unit']}" if ctx.get("unit") else ""
    corr = cmp.get("correlation_r")
    corr_text = (
        f"Hệ số tương quan r = {corr} ({'đồng pha mạnh' if corr >= 0.7 else 'đồng pha vừa' if corr >= 0.4 else 'biến thiên khá độc lập'})."
        if corr is not None
        else "Chưa đủ phương sai để tính hệ số tương quan."
    )
    caution = f" Lưu ý độ phủ chuỗi chính chỉ đạt {q['coverage_pct']}% (hạng {q['grade']}), cần thận trọng khi đối chiếu." if q["grade"] in ("C", "D") else ""
    if style % 2 == 0:
        return (
            f"**1. Tổng quan so sánh:** Đối chiếu **{cmp.get('place_a')}** và **{cmp.get('place_b')}** "
            f"cho biến {ctx['variable_label']} trên {cmp.get('overlap_hours')} mốc trùng khớp ({ctx['period']['start_vn']} → {ctx['period']['end_vn']}).\n\n"
            f"**2. Chênh lệch chính:** {cmp.get('summary_vi')} Chênh lệch lớn nhất đạt {cmp.get('delta_max')}{u}, "
            f"nhỏ nhất {cmp.get('delta_min')}{u} (chuỗi chính trung bình {s['mean']}{u}).\n\n"
            f"**3. Tương quan & Độ tin cậy:** {corr_text} Độ phủ chuỗi chính đạt {q['coverage_pct']}% (hạng {q['grade']}).{caution}"
        )
    return (
        f"Kết quả so sánh **{ctx['variable_label']}** giữa **{cmp.get('place_a')}** và **{cmp.get('place_b')}** ({cmp.get('overlap_hours')} giờ giao nhau):\n\n"
        f"- **Chênh lệch trung bình:** {cmp.get('delta_mean')}{u} ({cmp.get('summary_vi')})\n"
        f"- **Biên độ chênh lệch:** từ {cmp.get('delta_min')}{u} đến {cmp.get('delta_max')}{u}.\n"
        f"- **Tương quan & Tin cậy:** {corr_text} Độ phủ {q['coverage_pct']}% (hạng {q['grade']}).{caution}"
    )


def _render_chart_qa(ctx: dict, q_idx: int) -> tuple[str, str]:
    s = ctx["stats"]
    q = ctx["quality"]
    t = ctx["trend"]
    anomalies = ctx.get("anomalies") or []
    u = f" {ctx['unit']}" if ctx.get("unit") else ""
    fc = ctx.get("ml_forecast_24h") or {}
    al = ctx.get("suggested_alert")

    mode = q_idx % 6
    if mode == 0:
        return (
            "Giá trị lớn nhất và nhỏ nhất trên biểu đồ này xảy ra lúc nào?",
            f"Tại {ctx['place']}, {ctx['variable_label']} đạt mức cao nhất {s['max']['value']}{u} lúc {s['max']['time_vn']} "
            f"và thấp nhất {s['min']['value']}{u} lúc {s['min']['time_vn']} (trung bình cả giai đoạn {s['mean']}{u}).",
        )
    if mode == 1:
        if anomalies:
            top = anomalies[0]
            return (
                "Biểu đồ hiện tại có điểm bất thường nào đáng chú ý không?",
                f"Có {len(anomalies)} điểm bất thường được phát hiện. Nổi bật nhất là mốc {top['time_vn']} với giá trị {top['value']}{u} "
                f"(mức dự kiến khung giờ này {top['expected']}{u}, lệch {top['delta']:+g}{u} — {top['reason_vi']}).",
            )
        return (
            "Biểu đồ hiện tại có điểm bất thường nào đáng chú ý không?",
            f"Không có điểm bất thường vượt ngưỡng nào trên biểu đồ {ctx['variable_label']} tại {ctx['place']} "
            f"(dao động trong khoảng {s['min']['value']}–{s['max']['value']}{u}, độ lệch chuẩn {s['std']}{u}).",
        )
    if mode == 2:
        return (
            "Xu hướng của chuỗi dữ liệu này tăng hay giảm và có ý nghĩa thống kê không?",
            f"Xu hướng của {ctx['variable_label']} tại {ctx['place']}: {t['summary_vi']}."
            + (f" Độ dốc ước lượng {t['slope_per_day']}{u}/ngày (p-value = {t['p_value']})." if t.get("slope_per_day") is not None else ""),
        )
    if mode == 3:
        warn = f" {' '.join(q['warnings'])}" if q.get("warnings") else " Dữ liệu đầy đủ, đảm bảo độ tin cậy để so sánh và phân tích."
        return (
            "Độ phủ dữ liệu này có đủ tin cậy để đánh giá không?",
            f"Độ phủ đạt {q['coverage_pct']}% (hạng {q['grade']}, thiếu {q['missing_count']} mốc, khoảng trống dài nhất {q['max_gap_hours']} giờ).{warn}",
        )
    if mode == 4:
        if fc.get("available"):
            return (
                "Dự báo tham chiếu ML 24 giờ tới cho trạm này ra sao?",
                f"Theo mô hình LightGBM 24h, {ctx['variable_label']} tại {ctx['place']} dự kiến dao động trong khoảng "
                f"{fc['next_24h_min']}–{fc['next_24h_max']}{u}"
                + (f", đỉnh vào khoảng {fc['peak_time_vn']}." if fc.get("peak_time_vn") else "."),
            )
        return (
            "Biểu đồ này có dự báo tham chiếu 24 giờ từ ML không?",
            f"Hiện biểu đồ {ctx['variable_label']} này không kèm dự báo tham chiếu 24 giờ trong dữ liệu JSON; "
            f"mô hình LightGBM 24h chỉ áp dụng cho chuỗi theo giờ của Nhiệt độ, Tốc độ gió hoặc Lượng mưa.",
        )
    if al:
        return (
            "Nên đặt ngưỡng cảnh báo thời tiết khoảng bao nhiêu cho trạm này?",
            f"Dựa trên dữ liệu {ctx['place']}, bạn có thể cân nhắc ngưỡng cảnh báo {al['operator']} {al['threshold']}{u} "
            f"({al['rationale']}; mức cao nhất quan sát được là {s['max']['value']}{u}).",
        )
    return (
        "Trung bình và độ phân tán của chuỗi này là bao nhiêu?",
        f"{ctx['variable_label']} tại {ctx['place']} có trung bình {s['mean']}{u}, trung vị {s['median']}{u} và độ lệch chuẩn {s['std']}{u}.",
    )


def _make_record(serial: int, category: str, split: str, window_key: str | None, ctx: dict | None, user_text: str, answer: str) -> dict:
    user_body = (
        f"BIỂU ĐỒ ĐANG XEM (JSON):\n{json.dumps(ctx, ensure_ascii=False, default=_json_default)}\n\n{user_text}"
        if ctx is not None
        else user_text
    )
    return {
        "id": f"era-{split}-{serial:05d}",
        "category": category,
        "split": split,
        "window_key": window_key,
        "chart_context": ctx,
        "messages": [
            {"role": "system", "content": ERA_SYSTEM_PROMPT},
            {"role": "user", "content": user_body},
            {"role": "assistant", "content": answer},
        ],
    }


def build_dataset(
    *,
    parquet_path: str | Path = "ml/data/hourly_clean.parquet",
    out_dir: str | Path = "ml/datasets",
    total: int = 2400,
    seed: int = 42,
) -> dict:
    started = time.perf_counter()
    rng = random.Random(seed)
    series_index, station_wide, stations = _load_indexed(parquet_path)
    var_names = list(VARIABLES.keys())

    # Exact split proportions: 2000 / 200 / 200 for total=2400
    n_val = max(1, round(total * (200 / 2400)))
    n_test = max(1, round(total * (200 / 2400)))
    n_train = max(1, total - n_val - n_test)
    split_targets = [("train", n_train), ("val", n_val), ("test", n_test)]

    cat_ratios = [
        ("single_chart", 0.40),
        ("compare_chart", 0.20),
        ("chart_qa", 0.15),
        ("knowledge_qa", 0.15),
        ("refusal", 0.10),
    ]

    all_records: list[dict] = []
    serial = 0

    for split_idx, (split, split_total) in enumerate(split_targets):
        cat_counts: dict[str, int] = {}
        assigned = 0
        for cat, ratio in cat_ratios:
            cnt = int(round(split_total * ratio))
            cat_counts[cat] = cnt
            assigned += cnt
        cat_counts["single_chart"] += split_total - assigned

        # Pre-generate a rich pool of real single-chart contexts for this split (strictly disjoint dates!)
        pool_size = max(12, min(140, cat_counts["single_chart"] // 2 + 12))
        single_pool: list[tuple[str, dict]] = []
        attempts = 0
        while len(single_pool) < pool_size and attempts < pool_size * 8:
            attempts += 1
            st = stations[attempts % len(stations)]
            var = var_names[(attempts // len(stations) + rng.randint(0, len(var_names) - 1)) % len(var_names)]
            dur = DURATIONS[attempts % len(DURATIONS)]
            series = series_index.get((st, var))
            if series is None or series.empty:
                continue
            damage = (len(single_pool) % 5 == 0)
            sliced = _slice_window(series, split, dur, rng, damage_coverage=damage)
            if sliced is None:
                continue
            sub, start_ts, end_ts = sliced
            expected_h = int((end_ts - start_ts).total_seconds() // 3600) + 1
            label, unit = VARIABLES[var]
            use_fc = (not damage) and (var in ("2m_temperature", "wind_speed", "total_precipitation")) and (len(single_pool) % 2 == 0)
            wide_slice = None
            if use_fc and st in station_wide:
                w = station_wide[st]
                w_sub = w[w.index <= end_ts].tail(240)
                if len(w_sub) >= 30:
                    wide_slice = w_sub
            ctx = compute_chart_context(
                _to_series_payload(sub, expected_h),
                place_name=str(sub["place_name"].iloc[0]),
                variable=var,
                variable_label=label,
                unit=unit,
                source="open_meteo",
                frequency="hourly",
                station_wide_df=wide_slice,
                latitude=float(sub["grid_latitude"].iloc[0]),
                longitude=float(sub["grid_longitude"].iloc[0]),
            )
            wkey = f"{split}|{st}|{var}|{start_ts.isoformat()}|{end_ts.isoformat()}|{'gap' if damage else 'full'}"
            single_pool.append((wkey, ctx))

        # 1. single_chart
        for k in range(cat_counts["single_chart"]):
            serial += 1
            wkey, ctx = single_pool[k % len(single_pool)]
            prompt = SINGLE_PROMPTS[k % len(SINGLE_PROMPTS)]
            ans = _render_single_chart_answer(ctx, k)
            all_records.append(_make_record(serial, "single_chart", split, wkey, ctx, prompt, ans))

        # 2. compare_chart
        cmp_pool_size = max(8, min(90, cat_counts["compare_chart"] // 2 + 8))
        cmp_pool: list[tuple[str, dict]] = []
        attempts = 0
        while len(cmp_pool) < cmp_pool_size and attempts < cmp_pool_size * 8:
            attempts += 1
            st_a = stations[attempts % len(stations)]
            st_b = stations[(attempts + 1 + (attempts % 3)) % len(stations)]
            if st_a == st_b:
                st_b = stations[(stations.index(st_a) + 1) % len(stations)]
            var = var_names[attempts % (len(var_names) - 1)]  # skip wind_direction for comparison
            dur = DURATIONS[attempts % 3]
            ser_a = series_index.get((st_a, var))
            ser_b = series_index.get((st_b, var))
            if ser_a is None or ser_b is None:
                continue
            sliced_a = _slice_window(ser_a, split, dur, rng, damage_coverage=(len(cmp_pool) % 6 == 0))
            if sliced_a is None:
                continue
            sub_a, start_ts, end_ts = sliced_a
            sub_b = ser_b[(ser_b["time_vn"] >= start_ts) & (ser_b["time_vn"] <= end_ts)].copy()
            if len(sub_b) < 24:
                continue
            expected_h = int((end_ts - start_ts).total_seconds() // 3600) + 1
            label, unit = VARIABLES[var]
            ctx = compute_chart_context(
                _to_series_payload(sub_a, expected_h),
                place_name=str(sub_a["place_name"].iloc[0]),
                variable=var,
                variable_label=label,
                unit=unit,
                source="open_meteo",
                frequency="hourly",
                compare_payload=_to_series_payload(sub_b, expected_h),
                compare_place_name=str(sub_b["place_name"].iloc[0]),
                latitude=float(sub_a["grid_latitude"].iloc[0]),
                longitude=float(sub_a["grid_longitude"].iloc[0]),
            )
            if not ctx.get("comparison"):
                continue
            wkey = f"{split}|cmp|{st_a}|{st_b}|{var}|{start_ts.isoformat()}|{end_ts.isoformat()}"
            cmp_pool.append((wkey, ctx))

        for k in range(cat_counts["compare_chart"]):
            serial += 1
            wkey, ctx = cmp_pool[k % len(cmp_pool)]
            prompt = COMPARE_PROMPTS[k % len(COMPARE_PROMPTS)]
            ans = _render_compare_answer(ctx, k)
            all_records.append(_make_record(serial, "compare_chart", split, wkey, ctx, prompt, ans))

        # 3. chart_qa
        for k in range(cat_counts["chart_qa"]):
            serial += 1
            wkey, ctx = single_pool[(k * 3) % len(single_pool)]
            q_text, a_text = _render_chart_qa(ctx, k)
            all_records.append(_make_record(serial, "chart_qa", split, wkey, ctx, q_text, a_text))

        # 4. knowledge_qa (distinct paraphrase index per split so val/test phrasing is unseen!)
        for k in range(cat_counts["knowledge_qa"]):
            serial += 1
            card = BUILTIN_KNOWLEDGE_CARDS[k % len(BUILTIN_KNOWLEDGE_CARDS)]
            paraphrases = KNOWLEDGE_PARAPHRASES[card["id"]]
            q_text = paraphrases[split_idx % len(paraphrases)]
            user_body = (
                f"THẺ TRI THỨC WEATHER-HUB:\n- {card['title']}: {card['summary']}\n\n{q_text}"
            )
            ans = f"**{card['title']}:** {card['summary']}"
            all_records.append(_make_record(serial, "knowledge_qa", split, None, None, user_body, ans))

        # 5. refusal (50% chart-scoped missing variable, 50% off-topic)
        for k in range(cat_counts["refusal"]):
            serial += 1
            if k % 2 == 0:
                wkey, ctx = single_pool[(k * 5) % len(single_pool)]
                q_text, missing_desc = CHART_REFUSAL_PROMPTS[(k // 2) % len(CHART_REFUSAL_PROMPTS)]
                ans = (
                    f"Biểu đồ hiện tại tại {ctx['place']} chỉ có dữ liệu {ctx['variable_label']} và không có dữ liệu "
                    f"về {missing_desc}, nên tôi không thể kết luận câu hỏi này."
                )
                all_records.append(_make_record(serial, "refusal", split, wkey, ctx, q_text, ans))
            else:
                q_text = OFFTOPIC_REFUSAL_PROMPTS[(k // 2) % len(OFFTOPIC_REFUSAL_PROMPTS)]
                ans = (
                    "Câu hỏi này nằm ngoài phạm vi khí tượng và kho tri thức Weather-Hub, "
                    "nên tôi chưa có dữ liệu phù hợp để trả lời. Bạn có thể hỏi về biểu đồ thời tiết, độ phủ dữ liệu hoặc cảnh báo ngưỡng nhé."
                )
                all_records.append(_make_record(serial, "refusal", split, None, None, q_text, ans))

    out_path = Path(out_dir)
    out_path.mkdir(parents=True, exist_ok=True)
    for split in ("train", "val", "test"):
        part = [r for r in all_records if r["split"] == split]
        rng.shuffle(part)
        (out_path / f"era_{split}.jsonl").write_text(
            "\n".join(json.dumps(r, ensure_ascii=False, default=_json_default) for r in part) + "\n",
            encoding="utf-8",
        )
        (out_path / f"era_sft_{split}.jsonl").write_text(
            "\n".join(json.dumps({"messages": r["messages"]}, ensure_ascii=False) for r in part) + "\n",
            encoding="utf-8",
        )

    summary = {
        "total": len(all_records),
        "by_split": dict(Counter(r["split"] for r in all_records)),
        "by_category": dict(Counter(r["category"] for r in all_records)),
        "stations_used": stations,
        "elapsed_s": round(time.perf_counter() - started, 2),
        "out_dir": str(out_path),
    }
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Build 2,400-sample ERA v2 Vietnamese SFT dataset.")
    parser.add_argument("--parquet", default="ml/data/hourly_clean.parquet")
    parser.add_argument("--out-dir", default="ml/datasets")
    parser.add_argument("--total", type=int, default=2400)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    print(json.dumps(build_dataset(parquet_path=args.parquet, out_dir=args.out_dir, total=args.total, seed=args.seed), ensure_ascii=False, indent=2))
