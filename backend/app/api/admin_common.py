"""Shared admin dependencies, audit helpers, and read-only storage inspection utilities."""
from contextlib import closing, contextmanager
import json
import os
from pathlib import Path
import sqlite3

from fastapi import Depends, HTTPException

from backend.app.api.auth_dependencies import require_current_user
from backend.app.core.config import Settings
from backend.app.core.user_settings import get_settings_for_user
from backend.app.providers.dependencies import _get_shared_open_meteo_cache
from backend.app.storage import postgres


def require_admin(user: dict = Depends(require_current_user)) -> dict:
    if user is None or not user.get("is_admin"):
        raise HTTPException(status_code=403, detail="Bạn không có quyền quản trị.")
    return user


def record_audit(service, admin: dict, action: str, target_type: str, target_id, **detail) -> None:
    service.repository.record_audit_log(
        admin["id"],
        admin["username"],
        action,
        target_type,
        str(target_id),
        json.dumps(detail, ensure_ascii=False) if detail else "",
    )


def activity_at(user: dict):
    for field in ("last_active_at", "last_login_at", "created_at"):
        if user[field] is not None:
            return user[field]


@contextmanager
def read_database(path: Path):
    if postgres.configured():
        with postgres.session(path, read_only=True) as connection:
            yield connection
        return
    connection = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=5)
    connection.row_factory = sqlite3.Row
    with closing(connection):
        yield connection


def user_storage_stats(user_id: int, base_settings: Settings) -> dict[str, int]:
    settings = get_settings_for_user(user_id, base_settings)
    stats = dict(storage_bytes=0, collections_count=0, observations_count=0)
    for directory, _, files in os.walk(settings.data_dir):
        for name in files:
            path = Path(directory) / name
            try:
                if not path.is_symlink() and path.is_file():
                    stats["storage_bytes"] += path.stat().st_size
            except OSError:
                continue
    try:
        with read_database(settings.climate_data_db_path) as connection:
            tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
            if "collections" in tables:
                stats["collections_count"] = connection.execute("SELECT COUNT(*) FROM collections").fetchone()[0]
            if "collection_observations" in tables:
                stats["observations_count"] = connection.execute(
                    "SELECT COUNT(*) FROM collection_observations"
                ).fetchone()[0]
    except (OSError, sqlite3.Error):
        pass
    return stats


def admin_shared_cache(settings: Settings):
    return _get_shared_open_meteo_cache(settings.data_dir / "cache" / "shared_open_meteo.sqlite3")
