"""AI is opt-in per submitted message; no startup/model calls or CDS dependency."""
import time
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import ValidationError

from backend.app.ai.agent import AgentRequest, ClimateAgent
from backend.app.ai.config import AISettings, era_settings_kwargs, era_settings_status
from backend.app.ai.db_tools import build_database_tools
from backend.app.ai.responses_client import ResponsesClient
from backend.app.api.auth_dependencies import require_current_user
from backend.app.core.config import get_settings
from backend.app.core.user_context import current_user_id
from backend.app.core.user_settings import get_settings_for_user
from backend.app.domain.ui_actions import UIAction
from backend.app.ai.view_service import resolve_action
from backend.app.services.dependencies import get_auth_service, get_stored_climate_service
from backend.app.services.collection_service import CollectionService
from backend.app.ai.db_tools import DatabaseTools
from backend.app.storage.auth_repository import DEFAULT_ERA_POLICY, era_key_metadata

router = APIRouter(prefix='/api/v1/agent', tags=['agent'])


def _get_era_control():
    repository = get_auth_service()._repository if get_settings().auth_enabled else None
    policy = repository.get_effective_era_overrides() if repository else DEFAULT_ERA_POLICY
    return repository, policy


def _get_era_overrides() -> dict:
    return _get_era_control()[1]


def require_era_enabled():
    repository, policy = _get_era_control()
    if not policy["enabled"]:
        raise HTTPException(503, "Trợ lý ERA đang được quản trị viên tạm tắt để bảo trì.")
    return repository, policy


def get_agent(era_control: Annotated[tuple | None, Depends(require_era_enabled)] = None):
    try:
        repository, policy = era_control if era_control is not None else _get_era_control()
        settings = AISettings(**era_settings_kwargs(policy))
        tools = None
        if policy["allow_db_tools"]:
            tools = build_database_tools(
                get_settings_for_user(current_user_id.get()), guides_override=policy.get("guides_override"),
            )
        cards = repository.get_active_era_knowledge_cards() if repository is not None else None
        return ClimateAgent(ResponsesClient(settings, provider_preset=policy["provider_preset"]), tools,
                            admin_note=policy["admin_note"], allow_ui_actions=policy["allow_ui_actions"],
                            system_prompt_override=policy.get("system_prompt_override", ""), knowledge_cards=cards)
    except ValidationError:
        raise HTTPException(503,'Cấu hình AI chưa hợp lệ. Kiểm tra AI_* ở backend.') from None


@router.get('/status')
def agent_status(user: dict | None = Depends(require_current_user)):
    policy = _get_era_overrides()
    capabilities = ['general_conversation', 'project_knowledge']
    if policy["allow_db_tools"]:
        capabilities.append('stored_climate_data')
    hourly_limit = policy["hourly_limit"]
    hourly_reset_at = None
    if get_settings().auth_enabled and user is not None:
        hourly_unlimited = bool(user.get("is_admin") or hourly_limit <= 0)
        if hourly_unlimited:
            hourly_used = 0
        else:
            since = int(time.time()) - 3600
            repo = get_auth_service()._repository
            hourly_used = repo.count_user_era_requests_since(user["id"], since)
            if hourly_used > 0:
                earliest = repo.earliest_user_era_request_since(user["id"], since)
                hourly_reset_at = (earliest + 3600) if earliest is not None else None
    else:
        hourly_unlimited = hourly_limit <= 0
        hourly_used = 0
    hourly_remaining = None if hourly_unlimited else max(0, hourly_limit - hourly_used)
    era_status = dict(era_enabled=policy["enabled"], hourly_limit=hourly_limit,
                      hourly_used=hourly_used, hourly_remaining=hourly_remaining,
                      hourly_unlimited=hourly_unlimited, hourly_reset_at=hourly_reset_at,
                      allow_db_tools=policy["allow_db_tools"], allow_ui_actions=policy["allow_ui_actions"],
                      query_mode='db_only' if policy["allow_db_tools"] else 'general_only',
                      capabilities=capabilities, **era_key_metadata(policy))
    try:
        settings = AISettings(**era_settings_kwargs(policy))
        return {**era_settings_status(settings, policy), **era_status}
    except ValidationError:
        return dict(configured=False, model=None, max_output_tokens=None, timeout_seconds=None, **era_status)


@router.post('/chat')
def chat(
    request: AgentRequest,
    user: dict | None = Depends(require_current_user),
    era_control=Depends(require_era_enabled),
    agent=Depends(get_agent),
):
    repository, policy = era_control
    if repository is None:
        return agent.run(request)

    now = int(time.time())
    user_id = user["id"] if user else None
    username = user["username"] if user else "Guest"
    hourly_limit = policy["hourly_limit"]
    usage_id = None
    if user is not None and not user.get("is_admin") and hourly_limit > 0:
        usage_id = repository.reserve_era_request(user_id, username, hourly_limit=hourly_limit, now=now)
        if usage_id is None:
            raise HTTPException(
                429, f"Bạn đã đạt giới hạn {hourly_limit} câu hỏi ERA trong 1 giờ. Vui lòng thử lại sau.",
            )

    started = time.perf_counter()
    ok, error = False, None
    try:
        result = agent.run(request)
        if not policy["allow_ui_actions"]:
            result = {**result, "actions": [], "allow_ui_actions": False}
        ok = result.get("completed", True)
        if not ok:
            error = result.get("stop_reason") or "incomplete"
        return result
    except Exception as exc:
        # Log the error type without storing provider exception messages or prompt content.
        error = type(exc).__name__
        raise
    finally:
        latency_ms = round((time.perf_counter() - started) * 1000)
        if usage_id is None:
            repository.record_era_usage(user_id, username, latency_ms=latency_ms, ok=ok, error=error, now=now)
        else:
            repository.finish_era_request(usage_id, latency_ms=latency_ms, ok=ok, error=error)


@router.post('/resolve-action')
def resolve(request: UIAction, era_control=Depends(require_era_enabled), stored=Depends(get_stored_climate_service)):
    _, policy = era_control
    if not policy["allow_ui_actions"] or not policy["allow_db_tools"]:
        raise HTTPException(403, "Quản trị viên đã tắt tính năng này của Trợ lý ERA.")
    return resolve_action(DatabaseTools(CollectionService(stored)),request)
