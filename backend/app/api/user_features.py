"""User portal feature APIs: forecast, weather alert rules, chart presets, collection metadata & batch delete."""
from typing import Annotated, Literal
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, StrictBool

from backend.app.core.config import get_settings
from backend.app.api.collections import LiveUser, Service
from backend.app.services.auth_service import AuthService
from backend.app.services.dependencies import get_auth_service
from backend.app.services.forecast_service import fetch_forecast
from backend.app.services.live_refresh_service import collection_lock
from backend.app.services.weather_alerts_service import check_collection_latest_alerts
from backend.app.storage.user_features_repository import FeatureLimitError, UserFeaturesRepository

router = APIRouter(prefix="/api/v1", tags=["user features"])


def get_features_repo(auth_service: AuthService = Depends(get_auth_service)) -> UserFeaturesRepository:
    repo = auth_service.repository
    db_path = getattr(repo, "_db_path", None) or getattr(repo, "db_path", None) or get_settings().auth_db_path
    return UserFeaturesRepository(db_path)


FeaturesRepo = Annotated[UserFeaturesRepository, Depends(get_features_repo)]


class AlertRuleCreate(BaseModel):
    collection_id: str = Field(..., min_length=1, max_length=120)
    variable: str = Field(..., min_length=1, max_length=80)
    operator: Literal[">", ">=", "<", "<="]
    threshold: float = Field(..., ge=-200, le=5000)
    cooldown_minutes: int = Field(180, ge=15, le=10080)
    enabled: StrictBool = True


class AlertRuleUpdate(BaseModel):
    enabled: StrictBool | None = None
    operator: Literal[">", ">=", "<", "<="] | None = None
    threshold: float | None = Field(None, ge=-200, le=5000)
    cooldown_minutes: int | None = Field(None, ge=15, le=10080)


class ChartPresetCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    config: dict


class CollectionMetaUpdate(BaseModel):
    custom_name: str = Field("", max_length=120)
    note: str = Field("", max_length=500)
    tags: list[str] = Field(default_factory=list, max_length=12)


class BatchDeleteRequest(BaseModel):
    collection_ids: list[str] = Field(..., min_length=1, max_length=100)


# ------------------------------------------------------------------
# 7-day Forecast proxy
# ------------------------------------------------------------------
@router.get("/forecast")
def get_forecast(
    latitude: float = Query(..., ge=-90, le=90),
    longitude: float = Query(..., ge=-180, le=180),
    days: int = Query(7, ge=1, le=7),
):
    return fetch_forecast(latitude, longitude, days=days)


# ------------------------------------------------------------------
# Personal weather threshold alerts
# ------------------------------------------------------------------
@router.get("/alerts")
def list_alerts(
    user_id: LiveUser,
    repo: FeaturesRepo,
    collection_id: str | None = None,
):
    return {"alerts": repo.list_alert_rules(user_id, collection_id=collection_id)}


@router.post("/alerts", status_code=201)
def create_alert(
    body: AlertRuleCreate,
    user_id: LiveUser,
    s: Service,
    repo: FeaturesRepo,
):
    try:
        entry = s.get(body.collection_id)
    except LookupError as exc:
        raise HTTPException(404, "Không tìm thấy bộ dữ liệu.") from exc
    place_name = str(entry.get("metadata", {}).get("place_name") or body.collection_id)
    try:
        rule = repo.create_alert_rule(
            user_id,
            collection_id=body.collection_id,
            place_name=place_name,
            variable=body.variable.strip(),
            operator=body.operator,
            threshold=body.threshold,
            cooldown_minutes=body.cooldown_minutes,
            enabled=body.enabled,
        )
    except FeatureLimitError as exc:
        raise HTTPException(409, str(exc)) from exc
    return {"alert": rule}


@router.patch("/alerts/{rule_id}")
def update_alert(
    rule_id: int,
    body: AlertRuleUpdate,
    user_id: LiveUser,
    repo: FeaturesRepo,
):
    updated = repo.update_alert_rule(
        user_id,
        rule_id,
        enabled=body.enabled,
        operator=body.operator,
        threshold=body.threshold,
        cooldown_minutes=body.cooldown_minutes,
    )
    if updated is None:
        raise HTTPException(404, "Không tìm thấy luật cảnh báo.")
    return {"alert": updated}


@router.delete("/alerts/{rule_id}")
def delete_alert(rule_id: int, user_id: LiveUser, repo: FeaturesRepo):
    if not repo.delete_alert_rule(user_id, rule_id):
        raise HTTPException(404, "Không tìm thấy luật cảnh báo.")
    return {"deleted": True, "id": rule_id}


@router.post("/alerts/check/{collection_id}")
def check_alerts_now(
    collection_id: str,
    user_id: LiveUser,
    s: Service,
    auth_service: AuthService = Depends(get_auth_service),
):
    try:
        return check_collection_latest_alerts(auth_service.repository, s.repository, user_id, collection_id)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc


# ------------------------------------------------------------------
# Saved chart presets
# ------------------------------------------------------------------
@router.get("/chart-presets")
def list_chart_presets(user_id: LiveUser, repo: FeaturesRepo):
    return {"presets": repo.list_chart_presets(user_id)}


@router.post("/chart-presets", status_code=201)
def create_chart_preset(body: ChartPresetCreate, user_id: LiveUser, repo: FeaturesRepo):
    try:
        preset = repo.create_chart_preset(user_id, name=body.name, config=body.config)
    except FeatureLimitError as exc:
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"preset": preset}


@router.delete("/chart-presets/{preset_id}")
def delete_chart_preset(preset_id: int, user_id: LiveUser, repo: FeaturesRepo):
    if not repo.delete_chart_preset(user_id, preset_id):
        raise HTTPException(404, "Không tìm thấy góc nhìn đã lưu.")
    return {"deleted": True, "id": preset_id}


# ------------------------------------------------------------------
# Collection user metadata (alias, tags, note) + batch delete
# ------------------------------------------------------------------
@router.get("/collections-meta")
def list_collections_meta(user_id: LiveUser, repo: FeaturesRepo):
    return {"meta": repo.list_collection_meta(user_id)}


@router.put("/collections-meta/{collection_id}")
def put_collection_meta(
    collection_id: str,
    body: CollectionMetaUpdate,
    user_id: LiveUser,
    s: Service,
    repo: FeaturesRepo,
):
    try:
        s.get(collection_id)
    except LookupError as exc:
        raise HTTPException(404, "Không tìm thấy bộ dữ liệu.") from exc
    saved = repo.upsert_collection_meta(
        user_id,
        collection_id,
        custom_name=body.custom_name,
        note=body.note,
        tags=body.tags,
    )
    return {"meta": saved}


@router.post("/collections/batch-delete")
def batch_delete_collections(
    body: BatchDeleteRequest,
    user_id: LiveUser,
    s: Service,
    repo: FeaturesRepo,
    auth_service: AuthService = Depends(get_auth_service),
):
    deleted: list[str] = []
    skipped: list[dict] = []
    for cid in dict.fromkeys(body.collection_ids):
        try:
            with collection_lock(user_id, cid):
                s.delete(cid)
                auth_service.delete_live_schedule(user_id, cid)
                repo.delete_alerts_for_collection(user_id, cid)
                repo.delete_collection_meta(user_id, cid)
                deleted.append(cid)
        except (LookupError, ValueError) as exc:
            skipped.append({"collection_id": cid, "reason": str(exc)})
    return {"deleted": deleted, "skipped": skipped, "deleted_count": len(deleted)}
