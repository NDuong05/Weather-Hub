"""ERA v2 Layer 2 LLM adapter (local Ollama QLoRA + fast deterministic ML fallback)."""
from __future__ import annotations

import json
import os
import time
import unicodedata

import httpx

from backend.app.core.config import get_settings
from backend.app.services.era_ml_service import build_deterministic_narrative

_SYSTEM_PROMPT = (
    "Bạn là ERA — trợ lý khí tượng của Weather-Hub. "
    "Chỉ kết luận dựa trên dữ liệu JSON và thẻ tri thức được cung cấp. "
    "Trả lời tiếng Việt ngắn gọn, rõ ràng, đúng 100% số liệu, không suy diễn ngoài dữ liệu."
)

_HEALTH_CACHE: dict[str, object] = {"at": 0.0, "val": None}


def _plain(value: str) -> str:
    text = unicodedata.normalize("NFD", str(value or ""))
    text = text.replace("đ", "d").replace("Đ", "D")
    return "".join(ch for ch in text if unicodedata.category(ch) != "Mn").casefold()


def _ollama_config() -> tuple[str, str]:
    settings = get_settings()
    base = (
        getattr(settings, "ollama_base_url", None)
        or os.environ.get("OLLAMA_BASE_URL")
        or "http://host.docker.internal:11434"
    )
    model = (
        getattr(settings, "ollama_model", None)
        or os.environ.get("OLLAMA_MODEL")
        or "weatherhub-era"
    )
    return str(base).rstrip("/"), str(model).strip()


def check_ollama_health(*, force: bool = False) -> dict:
    base, model = _ollama_config()
    now = time.monotonic()
    cached = _HEALTH_CACHE.get("val")
    if not force and isinstance(cached, dict) and now - float(_HEALTH_CACHE.get("at") or 0.0) < 30.0:
        return cached

    ready = False
    try:
        resp = httpx.get(f"{base}/api/tags", timeout=0.8)
        if resp.status_code == 200:
            models = resp.json().get("models") or []
            names = [str(item.get("name") or "") for item in models]
            target_prefix = model.split(":")[0]
            ready = any(name == model or name.split(":")[0] == target_prefix for name in names)
    except Exception:
        ready = False

    val = {"llm_ready": ready, "llm_model": model, "base_url": base}
    _HEALTH_CACHE["at"] = now
    _HEALTH_CACHE["val"] = val
    return val


def generate_chart_narrative(context: dict) -> tuple[str, str]:
    health = check_ollama_health()
    if health["llm_ready"]:
        try:
            prompt = (
                "Phân tích biểu đồ khí tượng sau bằng tiếng Việt theo 4 mục ngắn "
                "(1. Tổng quan, 2. Cực trị & Xu hướng, 3. Bất thường & Độ tin cậy, 4. Gợi ý hành động):\n"
                + json.dumps(context, ensure_ascii=False)
            )
            resp = httpx.post(
                f"{health['base_url']}/api/chat",
                json={
                    "model": health["llm_model"],
                    "messages": [
                        {"role": "system", "content": _SYSTEM_PROMPT},
                        {"role": "user", "content": prompt},
                    ],
                    "stream": False,
                    "options": {"temperature": 0.2, "num_predict": 450},
                },
                timeout=25.0,
            )
            if resp.status_code == 200:
                content = str((resp.json().get("message") or {}).get("content") or "").strip()
                if content:
                    return content, "era_llm"
        except Exception:
            pass
    return build_deterministic_narrative(context), "ml_fallback"


def _format_live_forecast_reply(message: str, live_forecast_7d: dict) -> str:
    import re
    q = _plain(message)
    place = live_forecast_7d.get("place") or "trạm đang chọn"
    daily = live_forecast_7d.get("daily_7d") or []
    n_days = 3
    m = re.search(r"(\d+)\s*ngay", q)
    if m:
        n_days = max(1, min(7, int(m.group(1))))
    elif "tuan" in q or "7" in q:
        n_days = 7
    elif "ngay mai" in q:
        n_days = 2
    picked = daily[:n_days]
    rainy = [d for d in picked if (d.get("precipitation_mm") or 0) >= 0.5 or (d.get("rain_prob_pct") or 0) >= 40]
    if rainy:
        verdict = f"**Có khả năng mưa** trong {len(rainy)}/{len(picked)} ngày tới tại **{place}** (nguồn Open-Meteo):"
    else:
        verdict = f"**Ít khả năng mưa** trong {len(picked)} ngày tới tại **{place}** (nguồn Open-Meteo):"
    lines = [verdict]
    for d in picked:
        dt = d.get("date") or ""
        weather = d.get("weather") or ""
        tmin, tmax = d.get("temp_min_c"), d.get("temp_max_c")
        rain_mm = d.get("precipitation_mm")
        prob = d.get("rain_prob_pct")
        parts = []
        if weather:
            parts.append(weather)
        if tmin is not None and tmax is not None:
            parts.append(f"{tmin}–{tmax} °C")
        if rain_mm is not None:
            parts.append(f"mưa **{rain_mm} mm**" + (f" (xác suất {prob}%)" if prob is not None else ""))
        lines.append(f"- **{dt}:** {' · '.join(parts)}")
    return "\n".join(lines)


def generate_chat_reply(
    message: str,
    *,
    history: list[dict] | None = None,
    chart_context: dict | None = None,
    matched_cards: list[dict] | None = None,
    live_forecast_7d: dict | None = None,
    user_display_name: str | None = None,
) -> tuple[str, str]:
    q = _plain(message).strip()
    if q in ("may la ai", "ban la ai", "era la ai", "may ten gi", "ban ten gi"):
        return (
            "Mình là **ERA** — trợ lý khí tượng tự huấn luyện của **Weather-Hub**. "
            "Mình có thể phân tích biểu đồ, phát hiện bất thường, xem dự báo 24h–7 ngày và hướng dẫn sử dụng các tính năng trên hệ thống!",
            "era_llm" if check_ollama_health()["llm_ready"] else "ml_fallback",
        )
    if q in ("tao la ai", "toi la ai", "minh la ai", "tao ten gi", "toi ten gi"):
        who = f"**{user_display_name}**" if user_display_name else "người dùng Weather-Hub"
        return (
            f"Bạn đang đăng nhập với tài khoản {who} trên **Weather-Hub**. Bạn cần mình phân tích biểu đồ hay kiểm tra dự báo trạm nào không?",
            "era_llm" if check_ollama_health()["llm_ready"] else "ml_fallback",
        )
    if isinstance(live_forecast_7d, dict) and live_forecast_7d.get("daily_7d"):
        return _format_live_forecast_reply(message, live_forecast_7d), "era_llm" if check_ollama_health()["llm_ready"] else "ml_fallback"

    health = check_ollama_health()
    if health["llm_ready"]:
        try:
            msgs = [{"role": "system", "content": _SYSTEM_PROMPT}]
            context_blocks: list[str] = []
            if live_forecast_7d:
                context_blocks.append(
                    "DỰ BÁO 7 NGÀY THỰC TẾ TỪ OPEN-METEO (JSON — ưu tiên dùng đúng ngày, lượng mưa mm, xác suất mưa % và nhiệt độ °C trong khối này khi trả lời câu hỏi về hôm nay, ngày mai, 2–7 ngày tới; KHÔNG trộn số liệu lịch sử vào dự báo):\n"
                    + json.dumps(live_forecast_7d, ensure_ascii=False)
                )
            if chart_context:
                context_blocks.append("BIỂU ĐỒ LỊCH SỬ ĐANG XEM (JSON):\n" + json.dumps(chart_context, ensure_ascii=False))
            if matched_cards:
                cards_text = "\n".join(f"- {c['title']}: {c['summary']}" for c in matched_cards)
                context_blocks.append("THẺ TRI THỨC WEATHER-HUB:\n" + cards_text)
            if context_blocks:
                msgs.append({"role": "system", "content": "\n\n".join(context_blocks)})
            for turn in (history or [])[-6:]:
                role = turn.get("role")
                content = str(turn.get("content") or "").strip()
                if role in ("user", "assistant") and content:
                    msgs.append({"role": role, "content": content})
            msgs.append({"role": "user", "content": message})
            resp = httpx.post(
                f"{health['base_url']}/api/chat",
                json={
                    "model": health["llm_model"],
                    "messages": msgs,
                    "stream": False,
                    "options": {"temperature": 0.2, "num_predict": 450},
                },
                timeout=25.0,
            )
            if resp.status_code == 200:
                content = str((resp.json().get("message") or {}).get("content") or "").strip()
                if content:
                    return content, "era_llm"
        except Exception:
            pass

    return _deterministic_chat_reply(
        message,
        chart_context=chart_context,
        matched_cards=matched_cards,
        live_forecast_7d=live_forecast_7d,
    ), "ml_fallback"


def _deterministic_chat_reply(
    message: str,
    *,
    chart_context: dict | None,
    matched_cards: list[dict] | None,
    live_forecast_7d: dict | None = None,
) -> str:
    q = _plain(message)
    parts: list[str] = []

    if isinstance(live_forecast_7d, dict) and live_forecast_7d.get("daily_7d"):
        place = live_forecast_7d.get("place") or "trạm đang chọn"
        days = live_forecast_7d["daily_7d"][:3]
        lines = [f"**Dự báo Open-Meteo tại {place}:**"]
        for d in days:
            rain_mm = d.get("precipitation_mm")
            prob = d.get("rain_prob_pct")
            tmin = d.get("temp_min_c")
            tmax = d.get("temp_max_c")
            prob_s = f", xác suất mưa {prob}%" if prob is not None else ""
            rain_s = f"mưa {rain_mm} mm" if rain_mm is not None else "chưa rõ lượng mưa"
            lines.append(f"- **{d.get('date')}:** {tmin}–{tmax} °C, {rain_s}{prob_s}.")
        return "\n".join(lines)

    if isinstance(chart_context, dict) and isinstance(chart_context.get("stats"), dict):
        stats = chart_context["stats"]
        quality = chart_context.get("quality") or {}
        trend = chart_context.get("trend") or {}
        anomalies = chart_context.get("anomalies") or []
        unit = str(chart_context.get("unit") or "")
        unit_s = f" {unit}" if unit else ""

        asked_chart = False
        if any(k in q for k in ("cao nhat", "lon nhat", "gia tri max", "dinh", "thap nhat", "nho nhat", "gia tri min", "cuc tri")):
            asked_chart = True
            parts.append(
                f"Cực trị trên biểu đồ **{chart_context.get('place', '')}** ({chart_context.get('variable_label', '')}): "
                f"cao nhất **{stats['max']['value']}{unit_s}** lúc {stats['max']['time_vn']}, "
                f"thấp nhất **{stats['min']['value']}{unit_s}** lúc {stats['min']['time_vn']}."
            )
        if any(k in q for k in ("bat thuong", "dot bien", "spike", "anomaly", "diem la")):
            asked_chart = True
            if anomalies:
                items = "; ".join(
                    f"{a.get('time_vn', '')}: {a.get('value')}{unit_s} ({a.get('reason_vi', '')})"
                    for a in anomalies[:3]
                )
                parts.append(f"Phát hiện **{len(anomalies)} điểm bất thường**: {items}.")
            else:
                parts.append("Không phát hiện điểm đột biến bất thường vượt ngưỡng trên biểu đồ hiện tại.")
        if any(k in q for k in ("xu huong", "tang", "giam", "trend")):
            asked_chart = True
            parts.append(f"Xu hướng thống kê: {trend.get('summary_vi', 'chưa xác định')}.")
        if any(k in q for k in ("do phu", "tin cay", "thieu", "coverage")):
            asked_chart = True
            warn_str = f" {' '.join(quality.get('warnings') or [])}" if quality.get("warnings") else ""
            parts.append(f"Độ phủ dữ liệu đạt **{quality.get('coverage_pct')}%** (hạng **{quality.get('grade')}**).{warn_str}")
        if any(k in q for k in ("du bao", "24h", "24 gio", "ngay mai", "sap toi")):
            asked_chart = True
            fc = chart_context.get("ml_forecast_24h") or {}
            if fc.get("available"):
                parts.append(
                    f"Dự báo tham chiếu ML 24h tới: **{fc.get('next_24h_min')} – {fc.get('next_24h_max')}{unit_s}**"
                    + (f" (đỉnh khoảng {fc.get('peak_time_vn')})." if fc.get("peak_time_vn") else ".")
                )
            else:
                parts.append("Mô hình dự báo tham chiếu 24h chỉ áp dụng cho chuỗi theo giờ của biến Nhiệt độ, Tốc độ gió hoặc Lượng mưa.")
        if any(k in q for k in ("canh bao", "nguong", "alert")):
            asked_chart = True
            al = chart_context.get("suggested_alert")
            if al:
                parts.append(f"Gợi ý đặt luật cảnh báo **{al['operator']} {al['threshold']}{unit_s}** ({al['rationale']}).")
        if any(k in q for k in ("trung binh", "mean", "median", "tong quan", "phan tich", "danh gia")):
            asked_chart = True
            parts.append(build_deterministic_narrative(chart_context))
        if asked_chart:
            return "\n\n".join(parts)

    if matched_cards:
        lines = [f"**{card['title']}:** {card['summary']}" for card in matched_cards[:2]]
        return "\n\n".join(lines)

    return (
        "Mình chưa có dữ liệu phù hợp trong biểu đồ đang mở hoặc kho tri thức Weather-Hub để kết luận câu hỏi này. "
        "Bạn hãy mở một biểu đồ khí tượng để bấm **Phân tích biểu đồ**, hoặc hỏi về cách thu thập, độ phủ dữ liệu, tự động cập nhật và cảnh báo ngưỡng nhé."
    )
