"""Poster public configuration and administrator API contracts."""
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.api import poster
from backend.app.api.auth import require_admin
from backend.app.core.config import get_settings


@pytest.fixture
def client(tmp_path, monkeypatch):
    app = FastAPI()
    app.include_router(poster.router)
    app.include_router(poster.admin_router)
    app.dependency_overrides[require_admin] = lambda: {"id": 1, "is_admin": True}
    settings = get_settings().model_copy(update={"data_dir": tmp_path})
    monkeypatch.setattr(poster, "get_settings", lambda: settings)
    with TestClient(app) as test_client:
        yield test_client


def test_default_poster_contains_current_two_cards(client):
    response = client.get("/api/v1/poster")
    assert response.status_code == 200
    payload = response.json()
    assert payload["image_url"] == "/era5_home_poster.webp"
    assert payload["dark_image_url"] == "/era5_home_poster_night.webp"
    assert payload["transition_seconds"] == .75
    assert [card["title"] for card in payload["cards"]] == [
        "Khám phá dữ liệu khí tượng", "Ngày ấy, nơi ấy, trời thế nào?"
    ]
    assert all(card["duration_seconds"] == 8 for card in payload["cards"])


def test_admin_can_persist_light_and_dark_images(client):
    png_light = b"\x89PNG\r\n\x1a\n" + b"light"
    png_dark = b"\x89PNG\r\n\x1a\n" + b"dark"
    light_url = client.post("/api/v1/auth/admin/poster/image", content=png_light, headers={"content-type": "image/png"}).json()["image_url"]
    dark_url = client.post("/api/v1/auth/admin/poster/image", content=png_dark, headers={"content-type": "image/png"}).json()["image_url"]
    config = client.get("/api/v1/poster").json()
    config["image_url"] = light_url
    config["dark_image_url"] = dark_url
    config["light_transform"] = {"zoom": 1.35, "position_x": 72.5, "position_y": 40.0}
    config["dark_transform"] = {"zoom": 1.15, "position_x": 85.0, "position_y": 55.0}
    saved = client.put("/api/v1/auth/admin/poster", json=config)
    assert saved.status_code == 200
    reloaded = client.get("/api/v1/poster").json()
    assert reloaded["image_url"] == light_url
    assert reloaded["dark_image_url"] == dark_url
    assert reloaded["light_transform"] == {"zoom": 1.35, "position_x": 72.5, "position_y": 40.0}
    assert reloaded["dark_transform"] == {"zoom": 1.15, "position_x": 85.0, "position_y": 55.0}

    invalid = {**config, "dark_image_url": "https://evil.example/a.png"}
    assert client.put("/api/v1/auth/admin/poster", json=invalid).status_code == 422
    invalid_zoom = {**config, "light_transform": {"zoom": 5.0, "position_x": 50.0, "position_y": 50.0}}
    assert client.put("/api/v1/auth/admin/poster", json=invalid_zoom).status_code == 422


def test_admin_can_persist_cards_for_public_readback(client):
    config = client.get("/api/v1/poster").json()
    config["cards"].append({"id": "third", "title": "Thẻ ba", "subtitle": "Dòng nhỏ", "duration_seconds": 12})
    saved = client.put("/api/v1/auth/admin/poster", json=config)
    assert saved.status_code == 200
    assert client.get("/api/v1/poster").json()["cards"][-1]["title"] == "Thẻ ba"


def test_upload_checks_mime_and_image_signature(client):
    png = b"\x89PNG\r\n\x1a\n" + b"poster"
    uploaded = client.post("/api/v1/auth/admin/poster/image", content=png, headers={"content-type": "image/png"})
    assert uploaded.status_code == 200
    image_url = uploaded.json()["image_url"]
    image = client.get(image_url)
    assert image.status_code == 200
    assert image.content == png
    invalid = client.post("/api/v1/auth/admin/poster/image", content=b"not png", headers={"content-type": "image/png"})
    assert invalid.status_code == 415


def test_admin_poster_requires_admin_role(tmp_path, monkeypatch):
    app = FastAPI()
    app.include_router(poster.admin_router)
    settings = get_settings().model_copy(update={"data_dir": tmp_path})
    monkeypatch.setattr(poster, "get_settings", lambda: settings)
    with TestClient(app) as client:
        assert client.get("/api/v1/auth/admin/poster").status_code == 401
