"""Contract tests for ERA v2 endpoints: status, chart analysis, chat, fallback & admin cards."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import math
from unittest.mock import Mock

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from backend.app.api import admin_common, auth_dependencies, collections, era
from backend.app.services import era_llm_service
from backend.app.storage.era_repository import BUILTIN_KNOWLEDGE_CARDS


class FakeEraRepo:
    def __init__(self):
        self.cards = [
            {**card, "is_active": True, "is_builtin": True, "updated_at": 1700000000}
            for card in BUILTIN_KNOWLEDGE_CARDS
        ]
        self.usage_logs: list[dict] = []

    def ensure_builtin_cards(self) -> int:
        return len(self.cards)

    def list_cards(self, *, active_only: bool = False) -> list[dict]:
        return [c for c in self.cards if (not active_only or c["is_active"])]

    def search_cards(self, query: str, *, limit: int = 3) -> list[dict]:
        q = query.casefold()
        if "độ phủ" in q or "coverage" in q:
            return [c for c in self.cards if c["id"] == "builtin-coverage"][:limit]
        return []

    def upsert_card(self, card_id: str, *, title: str, keywords: str, summary: str, is_active: bool = True, is_builtin: bool = False) -> dict:
        item = {
            "id": card_id,
            "title": title,
            "keywords": keywords,
            "summary": summary,
            "is_active": is_active,
            "is_builtin": is_builtin,
            "updated_at": 1700000100,
        }
        self.cards = [c for c in self.cards if c["id"] != card_id] + [item]
        return item

    def delete_card(self, card_id: str) -> bool:
        before = len(self.cards)
        self.cards = [c for c in self.cards if c["id"] != card_id]
        return len(self.cards) < before

    def record_usage(self, *, user_id, username, latency_ms, ok, error=None, now=None) -> None:
        self.usage_logs.append({
            "id": len(self.usage_logs) + 1,
            "user_id": user_id,
            "username": username,
            "latency_ms": latency_ms,
            "ok": ok,
            "error": error,
            "created_at": now or 1700000000,
        })

    def get_usage_summary(self, *, days: int = 7) -> dict:
        total = len(self.usage_logs)
        ok_count = sum(1 for item in self.usage_logs if item["ok"])
        return {
            "days": days,
            "total_requests": total,
            "success_count": ok_count,
            "error_count": total - ok_count,
            "success_rate_pct": round(100.0 * ok_count / total, 2) if total else 100.0,
            "avg_latency_ms": 12.5 if total else 0.0,
            "recent_logs": self.usage_logs,
        }


def _make_series(coverage: float = 1.0, *, inject_spike: bool = True) -> dict:
    vn = timezone(timedelta(hours=7))
    start = datetime(2026, 11, 1, 0, 0, tzinfo=vn)
    expected = 240
    count = int(round(expected * coverage))
    data = []
    for h in range(count):
        ts = start + timedelta(hours=h)
        val = 26.0 + 3.0 * math.sin(2.0 * math.pi * (h - 8) / 24.0)
        if inject_spike and h == 120:
            val += 9.5
        data.append({"time": ts.isoformat(), "value": round(val, 2)})
    return {
        "variable": "2m_temperature",
        "unit": "°C",
        "place_name": "Đà Nẵng, Việt Nam (16.0544, 108.2022)",
        "source": "open_meteo",
        "expected_count": expected,
        "available_count": count,
        "coverage": coverage,
        "complete": coverage >= 1.0,
        "data": data,
    }


@pytest.fixture
def era_client(monkeypatch):
    repo = FakeEraRepo()
    state = {"payload": _make_series(1.0, inject_spike=True)}

    col_service = Mock()
    col_service.repository = None
    col_service.query.side_effect = lambda *a, **kw: state["payload"]

    offline_ollama = lambda **kw: {"llm_ready": False, "llm_model": "weatherhub-era", "base_url": "http://localhost:11434"}
    monkeypatch.setattr(era_llm_service, "check_ollama_health", offline_ollama)
    monkeypatch.setattr(era, "check_ollama_health", offline_ollama)

    app = FastAPI()
    app.include_router(era.router)
    app.include_router(era.admin_router)
    app.dependency_overrides[collections.live_user_id] = lambda: 7
    app.dependency_overrides[collections.service] = lambda: col_service
    app.dependency_overrides[era.get_era_repo] = lambda: repo
    app.dependency_overrides[auth_dependencies.require_current_user] = lambda: {"id": 7, "username": "nduong2", "is_admin": False}
    app.dependency_overrides[admin_common.require_admin] = lambda: {"id": 1, "username": "admin", "is_admin": True}

    with TestClient(app) as client:
        yield client, repo, state


def test_era_status_reports_ml_and_fallback_mode(era_client):
    client, _, _ = era_client
    resp = client.get("/api/v1/era/status")
    assert resp.status_code == 200
    body = resp.json()
    assert body["mode"] == "ml_fallback"
    assert body["knowledge_cards_count"] >= 1


def test_analyze_chart_computes_stats_anomalies_and_logs_usage(era_client):
    client, repo, _ = era_client
    resp = client.post("/api/v1/era/analyze-chart", json={"collection_id": "col-1", "variable": "2m_temperature"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["engine"] == "ml_fallback"
    ctx = body["context"]
    assert ctx["place"] == "Đà Nẵng, Việt Nam"
    assert ctx["quality"]["grade"] == "A"
    assert len(ctx["anomalies"]) >= 1
    assert ctx["anomalies"][0]["time_iso"].endswith("+07:00")
    assert ctx["anomalies"][0]["reason_vi"]
    assert str(ctx["stats"]["max"]["value"]) in body["narrative"]
    assert len(repo.usage_logs) == 1
    assert repo.usage_logs[0]["ok"] is True


def test_analyze_chart_low_coverage_flags_grade_d_and_warning(era_client):
    client, _, state = era_client
    state["payload"] = _make_series(0.60, inject_spike=False)
    resp = client.post("/api/v1/era/analyze-chart", json={"collection_id": "col-1", "variable": "2m_temperature"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["context"]["quality"]["grade"] == "D"
    assert body["context"]["quality"]["coverage_pct"] == 60.0
    assert len(body["context"]["quality"]["warnings"]) >= 1
    assert "60.0%" in body["narrative"]


def test_era_chat_answers_chart_question_and_knowledge_card(era_client):
    client, _, _ = era_client
    analyzed = client.post("/api/v1/era/analyze-chart", json={"collection_id": "col-1", "variable": "2m_temperature"}).json()

    r_chart = client.post("/api/v1/era/chat", json={
        "message": "Giá trị cao nhất là bao nhiêu và có bất thường nào không?",
        "chart_context": analyzed["context"],
    })
    assert r_chart.status_code == 200
    reply = r_chart.json()["reply"]
    assert str(analyzed["context"]["stats"]["max"]["value"]) in reply
    assert "bất thường" in reply.lower()

    r_kb = client.post("/api/v1/era/chat", json={"message": "Cách đọc độ phủ dữ liệu?"})
    assert r_kb.status_code == 200
    kb_body = r_kb.json()
    assert any(c["id"] == "builtin-coverage" for c in kb_body["matched_cards"])


def test_era_chat_refuses_unknown_topic_gracefully(era_client):
    client, _, _ = era_client
    resp = client.post("/api/v1/era/chat", json={"message": "Giá cổ phiếu hôm nay là bao nhiêu?"})
    assert resp.status_code == 200
    reply = resp.json()["reply"].lower()
    assert "chưa có dữ liệu" in reply


def test_admin_era_knowledge_cards_crud_and_usage(era_client):
    client, _, _ = era_client
    assert client.get("/api/v1/admin/era/knowledge-cards").status_code == 200

    created = client.post("/api/v1/admin/era/knowledge-cards", json={
        "id": "custom-test-card",
        "title": "Thẻ hướng dẫn mới",
        "keywords": "huong dan test",
        "summary": "Nội dung hướng dẫn mẫu.",
    })
    assert created.status_code == 201
    assert created.json()["card"]["id"] == "custom-test-card"

    updated = client.put("/api/v1/admin/era/knowledge-cards/custom-test-card", json={
        "title": "Thẻ đã cập nhật",
        "keywords": "huong dan cap nhat",
        "summary": "Nội dung mới.",
    })
    assert updated.status_code == 200
    assert updated.json()["card"]["title"] == "Thẻ đã cập nhật"

    assert client.delete("/api/v1/admin/era/knowledge-cards/custom-test-card").status_code == 200
    assert client.delete("/api/v1/admin/era/knowledge-cards/does-not-exist").status_code == 404

    usage = client.get("/api/v1/admin/era/usage")
    assert usage.status_code == 200
    assert "total_requests" in usage.json()
