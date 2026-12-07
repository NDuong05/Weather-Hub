"""Admin operations routes: overview, live schedules, collection jobs & history."""
from collections import Counter
from datetime import datetime
import json
import re
import sqlite3
import time

from fastapi import APIRouter, Depends, HTTPException

from backend.app.api.admin_common import (
    activity_at,
    admin_shared_cache,
    read_database,
    record_audit,
    require_admin,
    user_storage_stats,
)
from backend.app.core.config import Settings, get_settings
from backend.app.core.user_settings import get_settings_for_user
from backend.app.domain.auth import AdminEnableLiveRequest
from backend.app.domain.live_refresh import INACTIVE_AFTER_SECONDS
from backend.app.domain.schemas import DownloadJob
from backend.app.domain.time_utils import to_utc_naive
from backend.app.services.auth_service import AuthService
from backend.app.services.dependencies import get_auth_service, get_download_job_service_for_user
from backend.app.services.live_refresh_service import (
    collection_lock,
    get_scheduler_health,
    refresh_collection,
    require_open_meteo,
)
from backend.app.storage import postgres
from backend.app.storage.auth_repository import LiveScheduleLimitError
from backend.app.storage.collection_repository import CollectionRepository

router = APIRouter()


def _clean_place(value: str | None, fallback: str) -> str:
    text = str(value or "").strip()
    cleaned = re.sub(r"\s*\(-?\d+(?:\.\d+)?\s*,\s*-?\d+(?:\.\d+)?\)\s*$", "", text).strip()
    return cleaned or text or fallback


@router.get("/admin/overview")
def admin_overview(_: dict = Depends(require_admin), service: AuthService = Depends(get_auth_service)):
    repository = service.repository
    now = int(time.time())
    settings = get_settings()
    users = repository.list_users()
    totals = Counter()
    for user in users:
        totals.update(user_storage_stats(user["id"], settings))
    return {
        **repository.get_admin_overview(),
        "active_7d_users": sum(activity_at(user) > now - INACTIVE_AFTER_SECONDS for user in users),
        "active_sessions": repository.count_active_sessions(now),
        "total_collections": totals["collections_count"],
        "total_observations": totals["observations_count"],
        "total_storage_bytes": totals["storage_bytes"],
        "scheduler_status": get_scheduler_health(),
        "recent_audit_logs": repository.list_audit_logs(15),
        "shared_cache": admin_shared_cache(settings).stats(),
    }


@router.get("/admin/live-schedules")
def admin_live_schedules(_: dict = Depends(require_admin), service: AuthService = Depends(get_auth_service)):
    return {"schedules": service.list_live_schedules(int(time.time()))}


@router.post("/admin/live-schedules/{user_id}/{collection_id}/disable")
def admin_disable_live_schedule(
    user_id: int,
    collection_id: str,
    admin: dict = Depends(require_admin),
    service: AuthService = Depends(get_auth_service),
):
    place = _clean_place(service.repository.get_live_schedule_place_name(user_id, collection_id), collection_id)
    now = int(time.time())
    if not service.repository.disable_live_schedule(user_id, collection_id, now):
        raise HTTPException(404, "Không tìm thấy lịch tự động cập nhật.")
    record_audit(service, admin, "disable_live_schedule", "live_schedule", collection_id, user_id=user_id)
    if user_id != admin["id"]:
        service.repository.create_system_notification(
            user_id,
            title="Lịch cập nhật tự động đã bị tạm tắt",
            message=f"Quản trị viên đã tạm tắt lịch tự động cập nhật cho bộ dữ liệu “{place}”.",
            level="warning",
            event_type="admin_disable_live",
            now=now,
        )
    return service.get_live_schedule(user_id, collection_id, now)


@router.post("/admin/jobs/{user_id}/{job_id}/cancel", response_model=DownloadJob)
def admin_cancel_job(
    user_id: int,
    job_id: str,
    admin: dict = Depends(require_admin),
    service: AuthService = Depends(get_auth_service),
):
    if not postgres.storage_exists(get_settings_for_user(user_id).job_metadata_db_path):
        raise HTTPException(404, "Không tìm thấy tác vụ.")
    job = get_download_job_service_for_user(user_id).cancel_job(job_id)
    record_audit(service, admin, "cancel_job", "job", job_id, user_id=user_id, status=job.status)
    if user_id != admin["id"]:
        service.repository.create_system_notification(
            user_id,
            title="Tác vụ thu thập đã bị quản trị viên hủy",
            message=f"Quản trị viên đã hủy tác vụ thu thập ({job.start_date} → {job.end_date}) trên tài khoản của bạn.",
            level="warning",
            event_type="admin_cancel_job",
        )
    return job


@router.delete("/admin/collections/{user_id}/{collection_id}")
def admin_delete_collection(
    user_id: int,
    collection_id: str,
    admin: dict = Depends(require_admin),
    service: AuthService = Depends(get_auth_service),
):
    settings = get_settings_for_user(user_id)
    place = collection_id
    try:
        with collection_lock(user_id, collection_id):
            if not postgres.storage_exists(settings.climate_data_db_path):
                raise LookupError("Không tìm thấy bộ dữ liệu.")
            collections = CollectionRepository(settings.climate_data_db_path)
            existing = collections.get(collection_id)
            if existing is not None:
                place = _clean_place(existing.get("metadata", {}).get("place_name"), collection_id)
            result = collections.delete(collection_id, settings.job_metadata_db_path)
            service.delete_live_schedule(user_id, collection_id)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    record_audit(service, admin, "delete_collection", "collection", collection_id, user_id=user_id)
    if user_id != admin["id"]:
        service.repository.create_system_notification(
            user_id,
            title="Bộ dữ liệu đã bị quản trị viên xóa",
            message=f"Quản trị viên đã xóa bộ dữ liệu “{place}” khỏi kho dữ liệu của bạn.",
            level="warning",
            event_type="admin_delete_collection",
        )
    return result


def _failed_collection_candidates(settings: Settings, *, limit: int | None = None):
    path = settings.climate_data_db_path
    if not postgres.storage_exists(path):
        path = settings.job_metadata_db_path
    return CollectionRepository(path, read_only=True).cleanup_candidates(
        settings.job_metadata_db_path, limit=limit,
    )


@router.delete("/admin/collections/cleanup-failed")
def admin_cleanup_failed_collections(
    admin: dict = Depends(require_admin),
    service: AuthService = Depends(get_auth_service),
):
    repository = service.repository
    settings = get_settings()
    deleted = 0
    for account in repository.list_users():
        user_id = account["id"]
        user_settings = get_settings_for_user(user_id, settings)
        candidates = _failed_collection_candidates(user_settings)
        if not candidates:
            continue
        collections = CollectionRepository(user_settings.climate_data_db_path)
        for collection_id, job_id in candidates:
            with collection_lock(user_id, collection_id if collection_id is not None else job_id):
                try:
                    collections.delete(
                        collection_id, user_settings.job_metadata_db_path,
                        cleanup_failed=True, orphan_job_id=job_id,
                    )
                except (LookupError, ValueError):
                    continue
                service.delete_live_schedule(user_id, collection_id if collection_id is not None else job_id)
                deleted += 1
    record_audit(service, admin, "cleanup_failed_collections", "collection", "all", deleted=deleted)
    return {"deleted": deleted}


@router.post("/admin/live-schedules/disable-all")
def admin_disable_all_live_schedules(
    user_id: int | None = None,
    admin: dict = Depends(require_admin),
    service: AuthService = Depends(get_auth_service),
):
    now = int(time.time())
    affected = service.repository.disable_all_live_schedules_for_admin(now, user_id)
    disabled = sum(affected.values())
    record_audit(
        service, admin, "disable_all_live_schedules", "live_schedule",
        user_id if user_id is not None else "all", disabled=disabled,
    )
    for uid, count in affected.items():
        if uid != admin["id"] and count > 0:
            service.repository.create_system_notification(
                uid,
                title="Lịch cập nhật tự động đã bị tạm tắt",
                message=f"Quản trị viên đã tạm tắt {count} lịch tự động cập nhật trên tài khoản của bạn.",
                level="warning",
                event_type="admin_disable_live",
                now=now,
            )
    return {"disabled": disabled}


@router.post("/admin/live-schedules/enable-all")
def admin_enable_all_live_schedules(
    user_id: int | None = None,
    admin: dict = Depends(require_admin),
    service: AuthService = Depends(get_auth_service),
):
    now = int(time.time())
    affected = service.repository.enable_all_admin_disabled_live_schedules_for_admin(now, user_id)
    enabled = sum(affected.values())
    record_audit(
        service, admin, "enable_all_live_schedules", "live_schedule",
        user_id if user_id is not None else "all", enabled=enabled,
    )
    for uid, count in affected.items():
        if uid != admin["id"] and count > 0:
            service.repository.create_system_notification(
                uid,
                title="Lịch cập nhật tự động đã được bật lại",
                message=f"Quản trị viên đã bật lại {count} lịch tự động cập nhật trên tài khoản của bạn.",
                level="info",
                event_type="admin_enable_live",
                now=now,
            )
    return {"enabled": enabled}


@router.delete("/admin/live-schedules/cleanup")
def admin_cleanup_live_schedules(admin: dict = Depends(require_admin), service: AuthService = Depends(get_auth_service)):
    deleted = service.repository.cleanup_disabled_live_schedules()
    record_audit(service, admin, "cleanup_live_schedules", "live_schedule", "all", deleted=deleted)
    return {"deleted": deleted}


@router.post("/admin/live-schedules/{user_id}/{collection_id}/refresh")
def admin_refresh_live_schedule(
    user_id: int,
    collection_id: str,
    admin: dict = Depends(require_admin),
    service: AuthService = Depends(get_auth_service),
):
    try:
        result = refresh_collection(service.repository, user_id, collection_id, automatic=False)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    record_audit(
        service, admin, "refresh_live_schedule", "live_schedule", collection_id,
        user_id=user_id, status=result["status"],
    )
    return result


@router.post("/admin/live-schedules/{user_id}/{collection_id}/enable")
def admin_enable_live_schedule(
    user_id: int,
    collection_id: str,
    body: AdminEnableLiveRequest,
    admin: dict = Depends(require_admin),
    service: AuthService = Depends(get_auth_service),
):
    settings = get_settings_for_user(user_id)
    collections = CollectionRepository(settings.climate_data_db_path, read_only=True)
    try:
        with collection_lock(user_id, collection_id):
            entry = require_open_meteo(collections, collection_id)
            schedule = service.repository.enable_live_schedule(
                user_id, collection_id, entry["metadata"]["place_name"], body.interval_hours, int(time.time()),
            )
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except LiveScheduleLimitError as exc:
        raise HTTPException(409, "Tài khoản đã đạt giới hạn lịch tự động cập nhật.") from exc
    record_audit(
        service, admin, "enable_live_schedule", "live_schedule", collection_id,
        user_id=user_id, interval_hours=body.interval_hours,
    )
    if user_id != admin["id"]:
        place = _clean_place(entry["metadata"].get("place_name"), collection_id)
        service.repository.create_system_notification(
            user_id,
            title="Lịch cập nhật tự động đã được bật lại",
            message=f"Quản trị viên đã bật lịch tự động cập nhật (mỗi {body.interval_hours} giờ) cho bộ dữ liệu “{place}”.",
            level="info",
            event_type="admin_enable_live",
        )
    return schedule


def _history_collections(path, jobs):
    job_ids = [job["job_id"] for job in jobs]
    if not job_ids:
        return {}
    try:
        with read_database(path) as connection:
            tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
            if "collections" not in tables:
                return {}
            variables = "'[]'"
            if "collection_variables" in tables:
                variables = """(SELECT json_group_array(variable) FROM (
                    SELECT variable FROM collection_variables WHERE collection_id = collections.id ORDER BY variable
                ))"""
            issues = "0"
            if "collection_quality_issues" in tables:
                issues = "(SELECT COUNT(*) FROM collection_quality_issues WHERE collection_id = collections.id)"
            placeholders = ", ".join("?" for _ in job_ids)
            collection_ids = list({job["collection_id"] or job["job_id"] for job in jobs})
            targets = ", ".join("?" for _ in collection_ids)
            rows = connection.execute(
                f"""SELECT collections.*, {variables} AS variables, {issues} AS issues_count
                    FROM collections WHERE job_id IN ({placeholders}) OR id IN ({targets})""",
                (*job_ids, *collection_ids),
            ).fetchall()
            by_id = {row["id"]: dict(row) for row in rows}
            by_job = {row["job_id"]: by_id[row["id"]] for row in rows}
            return {job["job_id"]: by_id.get(job["collection_id"]) or by_job.get(job["job_id"], {})
                    for job in jobs}
    except (OSError, sqlite3.Error):
        return {}


def _history_object(collection, field):
    try:
        value = json.loads(collection.get(field) or "{}")
    except (TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def _history_details(job, collection, live_ids):
    metadata = _history_object(collection, "metadata")
    summary = _history_object(collection, "summary")
    variables = json.loads(collection.get("variables") or "[]")
    location = metadata.get("location") or {}
    place_name = metadata.get("place_name")
    latitude, longitude = location.get("latitude"), location.get("longitude")
    if collection:
        place_name = job["place_name"] if job["place_name"] is not None else place_name
        latitude = job["location_latitude"] if job["location_latitude"] is not None else latitude
        longitude = job["location_longitude"] if job["location_longitude"] is not None else longitude
    duration = None
    if job["created_at"] and job["completed_at"]:
        try:
            start = to_utc_naive(datetime.fromisoformat(job["created_at"]))
            end = to_utc_naive(datetime.fromisoformat(job["completed_at"]))
            duration = (end - start).total_seconds()
        except (TypeError, ValueError):
            pass
    return {
        "place_name": place_name,
        "latitude": latitude,
        "longitude": longitude,
        "dataset": metadata.get("dataset"),
        "variables": variables,
        "variables_count": len(variables),
        "collection_status": collection.get("status"),
        "expected_count": summary.get("expected_count"),
        "available_count": summary.get("available_count"),
        "coverage": summary.get("coverage"),
        "imported_values": summary.get("imported_values", 0),
        "quality_issues_count": collection.get("issues_count", 0),
        "duration_seconds": duration,
        "has_live_schedule": collection.get("id") in live_ids,
    }


@router.get("/admin/collection-history")
def admin_collection_history(
    user_id: int | None = None,
    _: dict = Depends(require_admin),
    service: AuthService = Depends(get_auth_service),
):
    repository = service.repository
    users = repository.list_users()
    if user_id is not None:
        users = [account for account in users if account["id"] == user_id]
    live_ids = {}
    for schedule in service.list_live_schedules(int(time.time())):
        live_ids.setdefault(schedule["user_id"], set()).add(schedule["collection_id"])
    settings = get_settings()
    history = []
    status_counts = Counter()
    cleanup_available = False
    history_fields = (
        "job_id", "source", "variable", "start_date", "end_date", "frequency", "status",
        "progress", "created_at", "updated_at", "completed_at", "error",
    )
    wanted = (*history_fields, "collection_id", "place_name", "location_latitude", "location_longitude", "merged")
    for account in users:
        user_settings = get_settings_for_user(account["id"], settings)
        if not cleanup_available:
            try:
                cleanup_available = bool(_failed_collection_candidates(user_settings, limit=1))
            except (OSError, sqlite3.Error):
                pass
        try:
            with read_database(user_settings.job_metadata_db_path) as connection:
                columns = {row[1] for row in connection.execute("PRAGMA table_info(download_jobs)")}
                if not columns:
                    continue
                select = ", ".join(name if name in columns else f"NULL AS {name}" for name in wanted)
                rows = connection.execute(f"SELECT {select} FROM download_jobs ORDER BY created_at DESC LIMIT 200").fetchall()
                status_column = "status" if "status" in columns else "NULL AS status"
                counts = connection.execute(
                    f"SELECT {status_column}, COUNT(*) FROM download_jobs GROUP BY status"
                ).fetchall()
        except (OSError, sqlite3.Error):
            continue
        status_counts.update(dict(counts))
        collections = _history_collections(user_settings.climate_data_db_path, rows)
        scheduled = live_ids.get(account["id"], set())
        for row in rows:
            job_fields = {key: row[key] for key in history_fields}
            if row["merged"]:
                job_fields.update(collection_id=row["collection_id"], merged=True)
            history.append({
                "user_id": account["id"], "username": account["username"], **job_fields,
                **_history_details(row, collections.get(row["job_id"], {}), scheduled),
            })
    history.sort(key=lambda item: item.get("created_at") or "", reverse=True)
    return {
        "history": history[:1000],
        "cleanup_available": cleanup_available,
        "totals": {
            "total_jobs": sum(status_counts.values()),
            "completed_jobs": status_counts["completed"],
            "running_jobs": status_counts["running"],
            "failed_jobs": status_counts["failed"],
            "cancelled_jobs": status_counts["cancelled"],
        },
    }
