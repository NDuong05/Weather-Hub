"""ERA v2 HTTP API routes (user analysis/chat + admin knowledge cards & usage metrics)."""
from __future__ import annotations

import time
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from backend.app.api.admin_common import require_admin
from backend.app.api.auth_dependencies import require_current_user
from backend.app.api.collections import LiveUser, Service
from backend.app.core.config import get_settings
from backend.app.services.auth_service import AuthService
from backend.app.services.dependencies import get_auth_service
from backend.app.services.era_llm_service import (
    check_ollama_health,
    generate_chart_narrative,
    generate_chat_reply,
)
from backend.app.services.era_ml_service import (
    analyze_collection_chart,
    build_suggested_questions,
    get_ml_status,
)
from backend.app.storage.era_repository import EraRepository

router = APIRouter(prefix="/api/v1/era", tags=["era"])
admin_router = APIRouter(
    prefix="/api/v1/admin/era",
    tags=["admin era"],
    dependencies=[Depends(require_admin)],
)


def get_era_repo(auth_service: AuthService = Depends(get_auth_service)) -> EraRepository:
    repo = auth_service.repository
    db_path = getattr(repo, "_db_path", None) or getattr(repo, "db_path", None) or get_settings().auth_db_path
    return EraRepository(db_path)


EraRepo = Annotated[EraRepository, Depends(get_era_repo)]


class AnalyzeChartRequest(BaseModel):
    collection_id: str = Field(..., min_length=1, max_length=120)
    variable: str = Field(..., min_length=1, max_length=80)
    latitude: float | None = None
    longitude: float | None = None
    start: str | None = None
    end: str | None = None
    frequency: str = "hourly"
    aggregation: str = "auto"
    mode: str = "single"
    compare_collection_id: str | None = None
    compare_latitude: float | None = None
    compare_longitude: float | None = None


class EraChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=1200)
    history: list[dict] | None = None
    chart_context: dict | None = None
    latitude: float | None = None
    longitude: float | None = None
    place_name: str | None = None


class KnowledgeCardPayload(BaseModel):
    id: str | None = Field(None, max_length=80)
    title: str = Field(..., min_length=1, max_length=160)
    keywords: str = Field("", max_length=400)
    summary: str = Field(..., min_length=1, max_length=2000)
    is_active: bool = True
    is_builtin: bool = False


def _safe_record_usage(
    repo: EraRepository,
    *,
    user_id: int | None,
    username: str,
    started_at: float,
    ok: bool,
    error: str | None = None,
) -> int:
    latency_ms = max(1, int(round((time.perf_counter() - started_at) * 1000)))
    try:
        repo.record_usage(
            user_id=user_id,
            username=username,
            latency_ms=latency_ms,
            ok=ok,
            error=error,
        )
    except Exception:
        pass
    return latency_ms


@router.get("/status")
def era_status(repo: EraRepo):
    ml = get_ml_status()
    llm = check_ollama_health()
    cards = repo.list_cards(active_only=True)
    return {
        "ml_ready": ml["ml_ready"],
        "ml_models": ml,
        "llm_ready": llm["llm_ready"],
        "llm_model": llm["llm_model"],
        "mode": "hybrid" if llm["llm_ready"] else "ml_fallback",
        "knowledge_cards_count": len(cards),
    }


@router.post("/analyze-chart")
def analyze_chart(
    req: AnalyzeChartRequest,
    user_id: LiveUser,
    s: Service,
    repo: EraRepo,
    current_user: dict = Depends(require_current_user),
):
    started = time.perf_counter()
    username = str((current_user or {}).get("username") or f"user_{user_id}")
    try:
        context = analyze_collection_chart(
            s,
            req.collection_id,
            variable=req.variable,
            latitude=req.latitude,
            longitude=req.longitude,
            start=req.start,
            end=req.end,
            frequency=req.frequency,
            aggregation=req.aggregation,
            mode=req.mode,
            compare_collection_id=req.compare_collection_id,
            compare_latitude=req.compare_latitude,
            compare_longitude=req.compare_longitude,
        )
        narrative, engine = generate_chart_narrative(context)
        latency_ms = _safe_record_usage(repo, user_id=user_id, username=username, started_at=started, ok=True)
        return {
            "context": context,
            "narrative": narrative,
            "engine": engine,
            "latency_ms": latency_ms,
            "suggested_questions": build_suggested_questions(context),
        }
    except LookupError as exc:
        _safe_record_usage(repo, user_id=user_id, username=username, started_at=started, ok=False, error=str(exc))
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        _safe_record_usage(repo, user_id=user_id, username=username, started_at=started, ok=False, error=str(exc))
        raise HTTPException(422, str(exc)) from exc


def _needs_live_forecast(message: str) -> bool:
    from backend.app.services.era_llm_service import _plain
    q = _plain(message)
    cues = (
        "ngay mai", "ngay kia", "sap toi", "tuan toi", "cuoi tuan",
        "may ngay toi", "2 ngay", "3 ngay", "4 ngay", "5 ngay", "7 ngay",
        "co mua khong", "du bao", "thoi tiet hom nay", "thoi tiet mai",
    )
    return any(cue in q for cue in cues)


def _build_live_forecast_7d(
    req: EraChatRequest,
    s: Service,
) -> dict | None:
    lat = req.latitude
    lon = req.longitude
    place = req.place_name
    if (lat is None or lon is None) and isinstance(req.chart_context, dict):
        lat = req.chart_context.get("latitude")
        lon = req.chart_context.get("longitude")
        place = place or req.chart_context.get("place")
    if lat is None or lon is None:
        try:
            listing = s.list_collections(limit=1)
            cols = listing.get("collections") if isinstance(listing, dict) else listing
            if cols:
                first = cols[0]
                grids = first.get("grids") or []
                if grids:
                    lat = float(grids[0]["latitude"])
                    lon = float(grids[0]["longitude"])
                    place = place or (first.get("metadata") or {}).get("place_name")
        except Exception:
            return None
    if lat is None or lon is None:
        return None
    try:
        from backend.app.services.forecast_service import fetch_forecast

        raw = fetch_forecast(float(lat), float(lon), days=7)
        daily = [
            {
                "date": d.get("date"),
                "temp_min_c": d.get("temperature_min"),
                "temp_max_c": d.get("temperature_max"),
                "precipitation_mm": d.get("precipitation_sum"),
                "rain_prob_pct": d.get("precipitation_probability"),
                "wind_max_kmh": d.get("wind_speed_max"),
                "weather": d.get("weather_label") or d.get("description"),
            }
            for d in (raw.get("daily") or [])[:7]
        ]
        return {
            "place": place or f"{float(lat):.2f}, {float(lon):.2f}",
            "current": raw.get("current"),
            "daily_7d": daily,
        }
    except Exception:
        return None


@router.post("/chat")
def era_chat(
    req: EraChatRequest,
    user_id: LiveUser,
    s: Service,
    repo: EraRepo,
    current_user: dict = Depends(require_current_user),
):
    started = time.perf_counter()
    username = str((current_user or {}).get("username") or f"user_{user_id}")
    display_name = str((current_user or {}).get("display_name") or username)
    matched = repo.search_cards(req.message, limit=3)
    live_forecast_7d = _build_live_forecast_7d(req, s) if _needs_live_forecast(req.message) else None
    reply, engine = generate_chat_reply(
        req.message,
        history=req.history,
        chart_context=req.chart_context,
        matched_cards=matched,
        live_forecast_7d=live_forecast_7d,
        user_display_name=display_name,
    )
    latency_ms = _safe_record_usage(repo, user_id=user_id, username=username, started_at=started, ok=True)
    return {
        "reply": reply,
        "engine": engine,
        "matched_cards": [{"id": card["id"], "title": card["title"]} for card in matched],
        "latency_ms": latency_ms,
    }


@admin_router.get("/knowledge-cards")
def admin_list_cards(repo: EraRepo):
    return {"cards": repo.list_cards(active_only=False)}


@admin_router.post("/knowledge-cards", status_code=201)
def admin_create_card(body: KnowledgeCardPayload, repo: EraRepo):
    card_id = (body.id or "").strip() or f"card-{int(time.time() * 1000)}"
    card = repo.upsert_card(
        card_id,
        title=body.title.strip(),
        keywords=body.keywords.strip(),
        summary=body.summary.strip(),
        is_active=body.is_active,
        is_builtin=body.is_builtin,
    )
    return {"card": card}


@admin_router.put("/knowledge-cards/{card_id}")
def admin_update_card(card_id: str, body: KnowledgeCardPayload, repo: EraRepo):
    card = repo.upsert_card(
        card_id,
        title=body.title.strip(),
        keywords=body.keywords.strip(),
        summary=body.summary.strip(),
        is_active=body.is_active,
        is_builtin=body.is_builtin,
    )
    return {"card": card}


@admin_router.delete("/knowledge-cards/{card_id}")
def admin_delete_card(card_id: str, repo: EraRepo):
    if not repo.delete_card(card_id):
        raise HTTPException(404, "Không tìm thấy thẻ tri thức.")
    return {"deleted": True, "id": card_id}


@admin_router.get("/usage")
def admin_usage(repo: EraRepo, days: int = Query(7, ge=1, le=90)):
    return repo.get_usage_summary(days=days)
