"""Unit & HTTP contract tests for user portal features:
- 7-day Open-Meteo forecast proxy & TTL cache
- Personal weather threshold alert evaluation & cooldown
- Alerts, chart presets, collection metadata, and batch delete endpoints
"""
import io
import json
from unittest.mock import Mock
from urllib.error import URLError

import pytest
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient

from backend.app.api import user_features
from backend.app.api.collections import live_user_id, service
from backend.app.providers.errors import ClimateProviderError
from backend.app.services import forecast_service, weather_alerts_service
from backend.app.storage.user_features_repository import FeatureLimitError, _normalize_tags


class FakeFeaturesRepo:
    def __init__(self):
        self.alerts = []
        self.presets = []
        self.meta = {}
        self._next_id = 1

    def list_alert_rules(self, user_id, *, collection_id=None, enabled_only=False):
        return [
            r for r in self.alerts
            if r["user_id"] == user_id
            and (collection_id is None or r["collection_id"] == collection_id)
            and (not enabled_only or r["enabled"])
        ]

    def create_alert_rule(self, user_id, **kwargs):
        if len(self.list_alert_rules(user_id)) >= 20:
            raise FeatureLimitError("limit")
        rid = self._next_id
        self._next_id += 1
        rule = {
            "id": rid,
            "user_id": user_id,
            "collection_id": kwargs["collection_id"],
            "place_name": kwargs["place_name"],
            "variable": kwargs["variable"],
            "operator": kwargs["operator"],
            "threshold": float(kwargs["threshold"]),
            "enabled": bool(kwargs.get("enabled", True)),
            "cooldown_minutes": int(kwargs.get("cooldown_minutes", 180)),
            "last_triggered_at": None,
            "last_triggered_value": None,
            "created_at": 1700000000,
            "updated_at": 1700000000,
        }
        self.alerts.append(rule)
        return rule

    def update_alert_rule(self, user_id, rule_id, **kwargs):
        for rule in self.alerts:
            if rule["user_id"] == user_id and rule["id"] == rule_id:
                for k, v in kwargs.items():
                    if v is not None:
                        rule[k] = v
                return rule
        return None

    def delete_alert_rule(self, user_id, rule_id):
        before = len(self.alerts)
        self.alerts = [r for r in self.alerts if not (r["user_id"] == user_id and r["id"] == rule_id)]
        return len(self.alerts) < before

    def delete_alerts_for_collection(self, user_id, collection_id):
        before = len(self.alerts)
        self.alerts = [r for r in self.alerts if not (r["user_id"] == user_id and r["collection_id"] == collection_id)]
        return before - len(self.alerts)

    def mark_alert_triggered(self, user_id, rule_id, value, triggered_at):
        for rule in self.alerts:
            if rule["user_id"] == user_id and rule["id"] == rule_id:
                rule["last_triggered_at"] = triggered_at
                rule["last_triggered_value"] = value

    def list_chart_presets(self, user_id):
        return [p for p in self.presets if p["user_id"] == user_id]

    def create_chart_preset(self, user_id, *, name, config):
        clean = name.strip()
        if not clean:
            raise ValueError("empty name")
        pid = self._next_id
        self._next_id += 1
        preset = {"id": pid, "user_id": user_id, "name": clean, "config": config, "created_at": 1700000000, "updated_at": 1700000000}
        self.presets.append(preset)
        return preset

    def delete_chart_preset(self, user_id, preset_id):
        before = len(self.presets)
        self.presets = [p for p in self.presets if not (p["user_id"] == user_id and p["id"] == preset_id)]
        return len(self.presets) < before

    def list_collection_meta(self, user_id):
        return {k[1]: v for k, v in self.meta.items() if k[0] == user_id}

    def upsert_collection_meta(self, user_id, collection_id, *, custom_name="", note="", tags=None):
        entry = {
            "collection_id": collection_id,
            "custom_name": custom_name.strip(),
            "note": note.strip(),
            "tags": _normalize_tags(tags),
            "updated_at": 1700000000,
        }
        self.meta[(user_id, collection_id)] = entry
        return entry

    def delete_collection_meta(self, user_id, collection_id):
        self.meta.pop((user_id, collection_id), None)


@pytest.fixture
def api_setup():
    forecast_service.clear_forecast_cache()
    repo = FakeFeaturesRepo()
    col_service = Mock()
    col_service.get.side_effect = lambda cid: (
        {"id": cid, "metadata": {"place_name": "Đà Nẵng, Việt Nam (16.0544, 108.2022)"}}
        if cid in {"col-1", "col-2"}
        else (_ for _ in ()).throw(LookupError("not found"))
    )
    auth_service = Mock()
    auth_service.repository = Mock(db_path="fake")

    app = FastAPI()
    app.include_router(user_features.router)
    app.add_exception_handler(
        ClimateProviderError,
        lambda _, exc: JSONResponse(status_code=502, content={"detail": str(exc)}),
    )
    app.dependency_overrides[live_user_id] = lambda: 7
    app.dependency_overrides[user_features.get_features_repo] = lambda: repo
    app.dependency_overrides[service] = lambda: col_service
    app.dependency_overrides[user_features.get_auth_service] = lambda: auth_service

    with TestClient(app) as client:
        yield client, repo, col_service, auth_service


def test_forecast_parses_and_caches_response(api_setup, monkeypatch):
    client, *_ = api_setup
    payload = {
        "latitude": 16.06,
        "longitude": 108.22,
        "timezone": "Asia/Bangkok",
        "current": {
            "time": "2026-12-07T14:00",
            "temperature_2m": 28.4,
            "apparent_temperature": 30.1,
            "relative_humidity_2m": 72,
            "precipitation": 0.2,
            "weather_code": 61,
            "wind_speed_10m": 11.5,
        },
        "daily": {
            "time": ["2026-12-07", "2026-12-08"],
            "weather_code": [61, 0],
            "temperature_2m_max": [30.0, 31.2],
            "temperature_2m_min": [23.1, 22.8],
            "apparent_temperature_max": [34.0, 35.1],
            "apparent_temperature_min": [25.2, 24.9],
            "sunrise": ["2026-12-07T05:54", "2026-12-08T05:55"],
            "sunset": ["2026-12-07T17:22", "2026-12-08T17:22"],
            "uv_index_max": [7.5, 8.1],
            "precipitation_sum": [4.5, 0.0],
            "precipitation_probability_max": [80, 10],
            "wind_speed_10m_max": [18.2, 12.0],
        },
        "hourly": {
            "time": ["2026-12-07T13:00", "2026-12-07T14:00", "2026-12-08T08:00"],
            "temperature_2m": [28.0, 28.4, 26.2],
            "apparent_temperature": [30.0, 30.1, 27.5],
            "relative_humidity_2m": [74, 72, 68],
            "precipitation_probability": [60, 80, 10],
            "precipitation": [0.1, 0.4, 0.0],
            "weather_code": [61, 63, 0],
            "wind_speed_10m": [10.2, 11.5, 8.4],
        },
    }
    fetch = Mock(side_effect=lambda *a, **kw: io.BytesIO(json.dumps(payload).encode()))
    monkeypatch.setattr(forecast_service.urllib.request, "urlopen", fetch)

    r1 = client.get("/api/v1/forecast", params={"latitude": 16.0544, "longitude": 108.2022, "days": 7})
    assert r1.status_code == 200
    body = r1.json()
    assert body["current"]["temperature_2m"] == 28.4
    assert body["current"]["weather_label"] == "Mưa nhẹ"
    assert len(body["daily"]) == 2
    assert body["daily"][0]["sunrise"] == "05:54"
    assert body["daily"][0]["sunset"] == "17:22"
    assert body["daily"][0]["uv_index_max"] == 7.5
    assert body["daily"][1]["weather_icon"] == "sun"
    assert len(body["hourly"]) == 3
    assert body["hourly"][1]["date"] == "2026-12-07"
    assert body["hourly"][1]["hour"] == "14:00"
    assert body["hourly"][1]["weather_label"] == "Mưa vừa"

    # Second call within TTL hits memory cache
    r2 = client.get("/api/v1/forecast", params={"latitude": 16.0541, "longitude": 108.2019, "days": 7})
    assert r2.status_code == 200
    assert fetch.call_count == 1


def test_forecast_network_failure_returns_502(api_setup, monkeypatch):
    client, *_ = api_setup
    monkeypatch.setattr(forecast_service.urllib.request, "urlopen", Mock(side_effect=URLError("down")))
    resp = client.get("/api/v1/forecast", params={"latitude": 10.78, "longitude": 106.7})
    assert resp.status_code == 502


def test_alerts_crud_and_evaluation_with_derived_wind(api_setup, monkeypatch):
    client, repo, *_ = api_setup

    r = client.post("/api/v1/alerts", json={
        "collection_id": "col-1",
        "variable": "wind_speed_10m",
        "operator": ">=",
        "threshold": 5.0,
        "cooldown_minutes": 120,
    })
    assert r.status_code == 201
    rule_id = r.json()["alert"]["id"]

    # Toggle off then back on
    assert client.patch(f"/api/v1/alerts/{rule_id}", json={"enabled": False}).json()["alert"]["enabled"] is False
    assert client.patch(f"/api/v1/alerts/{rule_id}", json={"enabled": True}).json()["alert"]["enabled"] is True

    # Evaluate against u/v wind observations (3, 4 => speed = 5.0 m/s)
    monkeypatch.setattr(weather_alerts_service, "UserFeaturesRepository", lambda _p: repo)
    fake_auth_repo = Mock(db_path="fake")
    observations = [
        ("col-1", "open_meteo", "u_component_of_wind_10m", 16.0, 108.2, "2026-12-07T07:00:00", "m/s", 3.0),
        ("col-1", "open_meteo", "v_component_of_wind_10m", 16.0, 108.2, "2026-12-07T07:00:00", "m/s", 4.0),
    ]
    triggered = weather_alerts_service.evaluate_collection_alerts(
        fake_auth_repo, 7, "col-1", observations, "Đà Nẵng (16.0, 108.2)", now=2000000,
    )
    assert len(triggered) == 1
    assert triggered[0]["value"] == 5.0
    fake_auth_repo.create_system_notification.assert_called_once()

    # Cooldown prevents duplicate notification within 120 minutes
    triggered_again = weather_alerts_service.evaluate_collection_alerts(
        fake_auth_repo, 7, "col-1", observations, "Đà Nẵng", now=2000000 + 60,
    )
    assert triggered_again == []

    # Delete rule
    assert client.delete(f"/api/v1/alerts/{rule_id}").status_code == 200
    assert client.get("/api/v1/alerts").json()["alerts"] == []


def test_alerts_convert_kelvin_temperature_and_match_pressure_msl(api_setup, monkeypatch):
    client, repo, *_ = api_setup
    monkeypatch.setattr(weather_alerts_service, "UserFeaturesRepository", lambda _p: repo)
    fake_auth_repo = Mock(db_path="fake")

    r_temp = client.post("/api/v1/alerts", json={
        "collection_id": "col-1",
        "variable": "temperature_2m",
        "operator": ">=",
        "threshold": 32.0,
        "cooldown_minutes": 60,
    })
    assert r_temp.status_code == 201
    r_press = client.post("/api/v1/alerts", json={
        "collection_id": "col-1",
        "variable": "surface_pressure",
        "operator": "<=",
        "threshold": 1005.0,
        "cooldown_minutes": 60,
    })
    assert r_press.status_code == 201

    # 302.55 K == 29.4 °C -> must NOT trigger >= 32 °C alert
    cool_obs = [
        ("col-1", "open_meteo", "2m_temperature", 10.78, 106.7, "2026-12-07T09:00:00", "K", 302.55),
        ("col-1", "open_meteo", "pressure_msl", 10.78, 106.7, "2026-12-07T09:00:00", "hPa", 1010.0),
    ]
    assert weather_alerts_service.evaluate_collection_alerts(
        fake_auth_repo, 7, "col-1", cool_obs, "TP. Hồ Chí Minh", now=2000000,
    ) == []

    # 306.65 K == 33.5 °C and 1002.4 hPa -> BOTH must trigger with Celsius value 33.5 °C
    hot_obs = [
        ("col-1", "open_meteo", "2m_temperature", 10.78, 106.7, "2026-12-07T09:00:00", "K", 306.65),
        ("col-1", "open_meteo", "pressure_msl", 10.78, 106.7, "2026-12-07T09:00:00", "hPa", 1002.4),
    ]
    triggered = weather_alerts_service.evaluate_collection_alerts(
        fake_auth_repo, 7, "col-1", hot_obs, "TP. Hồ Chí Minh", now=2000100,
    )
    by_var = {item["variable"]: item for item in triggered}
    assert set(by_var) == {"temperature_2m", "surface_pressure"}
    assert by_var["temperature_2m"]["value"] == 33.5
    assert "33.5 °C" in by_var["temperature_2m"]["message"]
    assert by_var["surface_pressure"]["value"] == 1002.4


def test_check_collection_latest_alerts_endpoint_uses_zero_arg_connect(api_setup, monkeypatch):
    from contextlib import contextmanager

    client, repo, col_service, _ = api_setup
    monkeypatch.setattr(weather_alerts_service, "UserFeaturesRepository", lambda _p: repo)

    assert client.post("/api/v1/alerts", json={
        "collection_id": "col-1",
        "variable": "temperature_2m",
        "operator": "<=",
        "threshold": 25.0,
        "cooldown_minutes": 60,
    }).status_code == 201

    class FakeConn:
        def execute(self, sql, params=()):
            if "MAX(time_utc)" in sql:
                return Mock(fetchone=lambda: {"max_t": "2026-12-07T09:00:00"})
            return Mock(fetchall=lambda: [
                ("col-1", "open_meteo", "2m_temperature", 16.05, 108.2, "2026-12-07T09:00:00", "K", 296.65),
            ])

    class FakeCollectionRepo:
        def get(self, cid):
            return {"id": cid, "metadata": {"place_name": "An Giang, Gia Lai, Việt Nam"}}

        @contextmanager
        def _connect(self):
            yield FakeConn()

    col_service.repository = FakeCollectionRepo()
    resp = client.post("/api/v1/alerts/check/col-1")
    assert resp.status_code == 200
    body = resp.json()
    assert body["checked"] == 1
    assert len(body["triggered"]) == 1
    assert body["triggered"][0]["value"] == 23.5


def test_chart_presets_and_collection_meta_and_batch_delete(api_setup):
    client, repo, col_service, auth_service = api_setup

    # Presets
    created = client.post("/api/v1/chart-presets", json={
        "name": "Nhiệt độ Đà Nẵng",
        "config": {"collection": "col-1", "variables": ["temperature_2m"], "frequency": "daily"},
    })
    assert created.status_code == 201
    pid = created.json()["preset"]["id"]
    assert len(client.get("/api/v1/chart-presets").json()["presets"]) == 1
    assert client.delete(f"/api/v1/chart-presets/{pid}").status_code == 200

    # Collection metadata (tags dedup & trim)
    meta_resp = client.put("/api/v1/collections-meta/col-1", json={
        "custom_name": "Trạm Đà Nẵng",
        "note": "Dữ liệu dùng cho đồ án",
        "tags": ["Đồ án", "  đồ án ", "Miền Trung", ""],
    })
    assert meta_resp.status_code == 200
    saved = meta_resp.json()["meta"]
    assert saved["custom_name"] == "Trạm Đà Nẵng"
    assert saved["tags"] == ["Đồ án", "Miền Trung"]

    # Batch delete
    del_resp = client.post("/api/v1/collections/batch-delete", json={"collection_ids": ["col-1", "col-2"]})
    assert del_resp.status_code == 200
    assert del_resp.json()["deleted_count"] == 2
    assert col_service.delete.call_count == 2
    assert auth_service.delete_live_schedule.call_count == 2
    assert client.get("/api/v1/collections-meta").json()["meta"] == {}
