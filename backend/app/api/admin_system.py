"""Admin system routes: announcements, notifications, shared cache, health ping, audit logs."""
import time
from typing import Literal
from urllib.error import HTTPError
from urllib.request import urlopen

from fastapi import APIRouter, Depends, HTTPException, Query, status

from backend.app.api.admin_common import admin_shared_cache, record_audit, require_admin
from backend.app.core.config import get_settings
from backend.app.domain.auth import (
    AdminAnnouncementRequest,
    AdminCreateNotificationRequest,
    AdminUpdateNotificationRequest,
    NotificationId,
)
from backend.app.providers.open_meteo import LIVE_FORECAST_URL
from backend.app.services.auth_service import AuthService
from backend.app.services.dependencies import get_auth_service

router = APIRouter()


@router.put("/admin/announcement")
def admin_update_announcement(
    body: AdminAnnouncementRequest,
    admin: dict = Depends(require_admin),
    service: AuthService = Depends(get_auth_service),
):
    announcement = service.repository.set_system_announcement(**body.model_dump(), now=int(time.time()))
    record_audit(service, admin, "update_system_announcement", "system_settings", "system_announcement", **body.model_dump())
    return announcement


@router.get("/admin/notifications")
def admin_list_notifications(
    scope: Literal["all", "global", "personal"] = "all",
    source: Literal["all", "manual", "system"] = "all",
    recipient_user_id: int | None = Query(default=None, gt=0),
    _: dict = Depends(require_admin),
    service: AuthService = Depends(get_auth_service),
):
    return {
        "notifications": service.repository.list_notifications(
            include_inactive=True,
            limit=-1,
            scope=None if scope == "all" else scope,
            source=None if source == "all" else source,
            recipient_user_id=recipient_user_id,
        )
    }


@router.post("/admin/notifications", status_code=status.HTTP_201_CREATED)
def admin_create_notification(
    body: AdminCreateNotificationRequest,
    admin: dict = Depends(require_admin),
    service: AuthService = Depends(get_auth_service),
):
    target_ids: list[int] = []
    if body.recipient_user_ids is not None:
        target_ids.extend(body.recipient_user_ids)
    if body.recipient_user_id is not None:
        target_ids.append(body.recipient_user_id)
    target_ids = list(dict.fromkeys(target_ids))

    payload = {
        "title": body.title,
        "message": body.message,
        "level": body.level,
        "category": body.category,
        "pinned": body.pinned,
        "author_username": admin["username"],
        "source": "manual",
    }
    try:
        if target_ids:
            created = service.repository.create_notifications_for_users(target_ids, **payload)
        else:
            created = [service.repository.create_notification(**payload)]
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    first = created[0]
    record_audit(
        service,
        admin,
        "create_notification",
        "system_notification",
        first["id"],
        title=first["title"],
        category=first["category"],
        level=first["level"],
        pinned=first["pinned"],
        scope="personal" if target_ids else "global",
        recipient_count=len(target_ids),
    )
    return {**first, "created_count": len(created), "notifications": created}


@router.patch("/admin/notifications/{notification_id}")
def admin_update_notification(
    notification_id: NotificationId,
    body: AdminUpdateNotificationRequest,
    admin: dict = Depends(require_admin),
    service: AuthService = Depends(get_auth_service),
):
    changes = body.model_dump(exclude_none=True)
    notification = service.repository.update_notification(notification_id, **changes)
    if notification is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy thông báo.")
    record_audit(service, admin, "update_notification", "system_notification", notification_id, **changes)
    return notification


@router.delete("/admin/notifications/{notification_id}")
def admin_delete_notification(
    notification_id: NotificationId,
    admin: dict = Depends(require_admin),
    service: AuthService = Depends(get_auth_service),
):
    if not service.repository.delete_notification(notification_id):
        raise HTTPException(status_code=404, detail="Không tìm thấy thông báo.")
    record_audit(service, admin, "delete_notification", "system_notification", notification_id)
    return {"status": "deleted"}


@router.post("/admin/shared-cache/prune")
def admin_prune_shared_cache(admin: dict = Depends(require_admin), service: AuthService = Depends(get_auth_service)):
    cache = admin_shared_cache(get_settings())
    deleted = cache.prune_expired_live()
    record_audit(service, admin, "prune_shared_cache", "shared_cache", "open_meteo", deleted=deleted)
    return {"deleted": deleted, "stats": cache.stats()}


@router.delete("/admin/shared-cache")
def admin_clear_shared_cache(admin: dict = Depends(require_admin), service: AuthService = Depends(get_auth_service)):
    cache = admin_shared_cache(get_settings())
    deleted = cache.clear_all()
    record_audit(service, admin, "clear_shared_cache", "shared_cache", "open_meteo", deleted=deleted)
    return {"deleted": deleted, "stats": cache.stats()}


@router.post("/admin/health/ping")
def admin_ping_services(_: dict = Depends(require_admin)):
    url = f"{LIVE_FORECAST_URL}?latitude=21.02&longitude=105.84&hourly=temperature_2m&forecast_days=1"
    started = time.perf_counter()
    try:
        with urlopen(url, timeout=5) as response:
            code = response.status
        ok, detail = 200 <= code < 300, f"HTTP {code}"
    except HTTPError as exc:
        exc.close()
        ok, detail = False, f"HTTP {exc.code}"
    except OSError:
        ok, detail = False, "Không kết nối được tới Open-Meteo."
    return {"open_meteo": {"ok": ok, "latency_ms": round((time.perf_counter() - started) * 1000, 1), "detail": detail}}


@router.get("/admin/audit-logs")
def admin_audit_logs(
    limit: int = Query(default=50, ge=0),
    admin: dict = Depends(require_admin),
    service: AuthService = Depends(get_auth_service),
):
    logs = service.repository.list_audit_logs(limit)
    record_audit(service, admin, "list_audit_logs", "audit_log", "all", limit=limit)
    return {"logs": logs}
