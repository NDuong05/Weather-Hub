"""Public poster configuration and administrator-managed poster assets."""
import json
import re
from pathlib import Path
from threading import RLock
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, field_validator

from backend.app.api.auth import require_admin
from backend.app.core.config import get_settings

router = APIRouter(prefix="/api/v1/poster", tags=["poster"])
_admin = APIRouter(prefix="/api/v1/auth/admin/poster", tags=["admin poster"])
_lock = RLock()
_DEFAULT_LIGHT_IMAGE = "/era5_home_poster.webp"
_DEFAULT_DARK_IMAGE = "/era5_home_poster_night.webp"
_DEFAULT_TRANSFORM = {"zoom": 1.0, "position_x": 100.0, "position_y": 50.0}
_DEFAULT = {
    "image_url": _DEFAULT_LIGHT_IMAGE,
    "dark_image_url": _DEFAULT_DARK_IMAGE,
    "light_transform": dict(_DEFAULT_TRANSFORM),
    "dark_transform": dict(_DEFAULT_TRANSFORM),
    "transition_seconds": 0.75,
    "cards": [
        {"id": "welcome", "title": "Khám phá dữ liệu khí tượng", "subtitle": "Chọn địa điểm và khoảng thời gian để xem dữ liệu khí hậu theo giờ.", "duration_seconds": 8},
        {"id": "remember", "title": "Ngày ấy, nơi ấy, trời thế nào?", "subtitle": "Chọn một nơi quen thuộc và một ngày bạn nhớ để xem lại nhiệt độ, lượng mưa và gió theo từng giờ.", "duration_seconds": 8},
    ],
}


def _directory() -> Path:
    path = get_settings().data_dir / "poster"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _config_path() -> Path:
    return _directory() / "config.json"


def _load() -> dict:
    path = _config_path()
    with _lock:
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
            return PosterConfig.model_validate(value).model_dump()
        except FileNotFoundError:
            return PosterConfig.model_validate(_DEFAULT).model_dump()
        except (ValueError, OSError):
            return PosterConfig.model_validate(_DEFAULT).model_dump()


class PosterCard(BaseModel):
    id: str = Field(min_length=1, max_length=48, pattern=r"^[a-zA-Z0-9_-]+$")
    title: str = Field(max_length=180)
    subtitle: str = Field(max_length=500)
    duration_seconds: float = Field(ge=1, le=120)


class PosterTransform(BaseModel):
    zoom: float = Field(default=1.0, ge=0.8, le=2.5)
    position_x: float = Field(default=100.0, ge=0.0, le=100.0)
    position_y: float = Field(default=50.0, ge=0.0, le=100.0)


class PosterConfig(BaseModel):
    image_url: str = Field(default=_DEFAULT_LIGHT_IMAGE, max_length=500)
    dark_image_url: str = Field(default=_DEFAULT_DARK_IMAGE, max_length=500)
    light_transform: PosterTransform = Field(default_factory=PosterTransform)
    dark_transform: PosterTransform = Field(default_factory=PosterTransform)
    transition_seconds: float = Field(default=0.75, ge=0.1, le=5)
    cards: list[PosterCard] = Field(min_length=1, max_length=12)

    @field_validator("image_url", "dark_image_url")
    @classmethod
    def valid_image_url(cls, value: str) -> str:
        allowed_defaults = {_DEFAULT_LIGHT_IMAGE, _DEFAULT_DARK_IMAGE}
        if value not in allowed_defaults and not re.fullmatch(r"/api/v1/poster/image/[a-f0-9]{32}\.(?:png|jpg|webp)", value):
            raise ValueError("Ảnh poster không hợp lệ.")
        return value

    @field_validator("cards")
    @classmethod
    def unique_ids(cls, value: list[PosterCard]) -> list[PosterCard]:
        ids = [card.id for card in value]
        if len(ids) != len(set(ids)):
            raise ValueError("Mã thẻ poster không được trùng nhau.")
        return value


@router.get("")
def get_poster_config():
    return _load()


@router.get("/image/{filename}")
def get_poster_image(filename: str):
    if not re.fullmatch(r"[a-f0-9]{32}\.(?:png|jpg|webp)", filename):
        raise HTTPException(404, "Không tìm thấy ảnh poster.")
    path = _directory() / filename
    if not path.is_file():
        raise HTTPException(404, "Không tìm thấy ảnh poster.")
    media = {"png": "image/png", "jpg": "image/jpeg", "webp": "image/webp"}[path.suffix[1:]]
    return FileResponse(path, media_type=media, headers={"Cache-Control": "public, max-age=31536000, immutable"})


@_admin.get("", dependencies=[Depends(require_admin)])
def admin_get_poster_config():
    return _load()


@_admin.put("", dependencies=[Depends(require_admin)])
def update_poster_config(body: PosterConfig):
    payload = body.model_dump()
    path = _config_path()
    temporary = path.with_suffix(".tmp")
    with _lock:
        temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        temporary.replace(path)
    return payload


@_admin.post("/image", dependencies=[Depends(require_admin)])
async def upload_poster_image(request: Request):
    content_type = request.headers.get("content-type", "").split(";", 1)[0].lower()
    extension = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp"}.get(content_type)
    if not extension:
        raise HTTPException(415, "Tải ảnh PNG, JPG hoặc WebP lên.")
    body = await request.body()
    if not body or len(body) > 5 * 1024 * 1024:
        raise HTTPException(413, "Ảnh poster phải nhỏ hơn hoặc bằng 5 MB.")
    signatures = {"png": body.startswith(b"\x89PNG\r\n\x1a\n"), "jpg": body.startswith(b"\xff\xd8\xff"), "webp": len(body) >= 12 and body[:4] == b"RIFF" and body[8:12] == b"WEBP"}
    if not signatures[extension]:
        raise HTTPException(415, "Nội dung ảnh không khớp định dạng đã chọn.")
    filename = f"{uuid4().hex}.{extension}"
    (_directory() / filename).write_bytes(body)
    return {"image_url": f"/api/v1/poster/image/{filename}"}


admin_router = _admin
