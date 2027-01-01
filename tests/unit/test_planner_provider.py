"""Unit tests for T027: Planner provider adapter, 7 Gold tools, feasibility, free-time, cache, and fault guards."""

from __future__ import annotations

import json
import sys
import uuid
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
API_DIR = ROOT / "services" / "api"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(API_DIR) not in sys.path:
    sys.path.insert(0, str(API_DIR))

from app.core.config import Settings, get_settings
from app.core.errors import register_exception_handlers
from app.core.security import AuthContext, get_current_user
from app.modules.demo_ai import provider as demo_ai_provider
from app.modules.demo_ai import router as demo_ai_router
from app.modules.demo_ai.tools import GroundedTravelTools


class _FakeRedis:
    def __init__(self) -> None:
        self.store: dict[str, Any] = {}

    def get_json(self, key: str) -> Any | None:
        return self.store.get(key)

    def set_json(self, key: str, value: Any, ttl_seconds: int = 60) -> None:
        self.store[key] = value


class _PlannerDB:
    def __init__(self, *, unit_found: bool = True, spend_usd: float = 0.0) -> None:
        self.unit_found = unit_found
        self.spend_usd = spend_usd
        self.usage_rows: list[tuple[Any, ...]] = []
        self.drafts: list[dict[str, Any]] = []
        self.queries: list[tuple[str, tuple[Any, ...]]] = []
        self.poi_1 = str(uuid.uuid4())
        self.poi_2 = str(uuid.uuid4())
        self.poi_planb = str(uuid.uuid4())
        self.poi_freetime = str(uuid.uuid4())

    def fetch_one(self, sql: str, params: tuple[Any, ...] = ()) -> dict[str, Any] | None:
        self.queries.append((sql, params))
        if "SUM(estimated_cost_usd)" in sql:
            return {"total_usd": self.spend_usd}
        if "FROM gold_publication" in sql:
            return {"release_id": "rel-2026-12-16"}
        if "FROM demo_trips" in sql:
            return {"id": params[0], "owner_user_id": params[0]}
        if "COUNT(*)" in sql and "demo_itinerary_drafts" in sql:
            return {"cnt": len(self.drafts)}
        return None

    def fetch_all(self, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        self.queries.append((sql, params))
        if "FROM administrative_units" in sql:
            unit = {"label": "Đà Nẵng", "id": "u48", "unit_code": "48", "name": "Đà Nẵng", "level_type": "PROVINCE_CITY",
                    "province_id": "u48", "province_code": "48", "province_name": "Đà Nẵng", "places": 0}
            return [unit] if self.unit_found else []
        if "SELECT id::text AS id FROM destinations" in sql:
            return [{"id": self.poi_1}, {"id": self.poi_2}]
        if "CROSS JOIN" in sql:
            return [
                {
                    "destination_id": self.poi_planb,
                    "canonical_name": "Plan B Museum",
                    "category": "CULTURE",
                    "latitude": 16.062,
                    "longitude": 108.229,
                    "province_code": "48",
                    "estimated_ticket_price_vnd": 40000,
                    "data_quality_score": 88,
                    "verification_status": "VERIFIED",
                    "distance_km": 0.6,
                }
            ]
        if "ST_DWithin" in sql:
            return [
                {
                    "destination_id": self.poi_freetime,
                    "canonical_name": "Riverside Cafe",
                    "category": "FOOD",
                    "latitude": 16.058,
                    "longitude": 108.225,
                    "province_code": "48",
                    "opening_hours_json": {"daily": "07:00-22:00"},
                    "estimated_ticket_price_vnd": 50000,
                    "verification_status": "VERIFIED",
                    "data_quality_score": 86,
                    "primary_source": "OSM",
                    "updated_at": "2026-12-15T00:00:00Z",
                    "distance_km": 0.4,
                }
            ]
        if "FROM destinations d" in sql:
            return [
                {
                    "destination_id": self.poi_1,
                    "canonical_name": "Dragon Bridge",
                    "category": "CULTURE",
                    "latitude": 16.061,
                    "longitude": 108.227,
                    "province_code": "48",
                    "opening_hours_json": {"daily": "00:00-23:59"},
                    "estimated_ticket_price_vnd": 0,
                    "verification_status": "VERIFIED",
                    "data_quality_score": 92,
                    "primary_source": "OSM",
                    "updated_at": "2026-12-15T00:00:00Z",
                },
                {
                    "destination_id": self.poi_2,
                    "canonical_name": "Cham Museum",
                    "category": "CULTURE",
                    "latitude": 16.060,
                    "longitude": 108.223,
                    "province_code": "48",
                    "opening_hours_json": None,
                    "estimated_ticket_price_vnd": 60000,
                    "verification_status": "VERIFIED",
                    "data_quality_score": 90,
                    "primary_source": "WIKIDATA",
                    "updated_at": "2026-12-14T00:00:00Z",
                },
            ]
        return []

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> int:
        self.queries.append((sql, params))
        if "INSERT INTO llm_usage_metrics" in sql:
            self.usage_rows.append(params)
        return 1

    @contextmanager
    def connection(self):
        db = self

        class _Cur:
            def __enter__(self):
                return self

            def __exit__(self, *args: Any) -> None:
                pass

            def execute(self, sql: str, params: tuple[Any, ...] = ()) -> None:
                if "SELECT owner_user_id" in sql:
                    self._res = {"owner_user_id": params[0]}
                elif "COUNT(*)" in sql:
                    self._res = {"cnt": len(db.drafts)}
                elif "INSERT INTO demo_itinerary_drafts" in sql:
                    db.drafts.append(json.loads(params[1]))
                    self._res = None
                else:
                    self._res = None

            def fetchone(self) -> Any:
                return self._res

        yield SimpleNamespace(cursor=_Cur, commit=lambda: None)


def _build_app(db: _PlannerDB, settings: Settings, redis_store: Any = None) -> TestClient:
    app = FastAPI()
    app.state.db = db
    app.state.redis = redis_store
    register_exception_handlers(app)
    app.include_router(demo_ai_router.router)
    user_id = str(uuid.uuid4())
    app.dependency_overrides[get_current_user] = lambda: AuthContext("USER", user_id, "TRAVELER")
    app.dependency_overrides[get_settings] = lambda: settings
    return TestClient(app)


def test_unknown_region_rejected_without_fake_nationwide_top4() -> None:
    db = _PlannerDB(unit_found=False)
    settings = Settings(llm_provider="mock")
    client = _build_app(db, settings)

    resp = client.post("/api/v1/demo/agent/plan", json={"prompt": "Đi đâu đó vui vui", "transport_mode": "CAR"})
    assert resp.status_code == 422
    assert resp.json()["error_code"] == "UNKNOWN_DESTINATION_REGION"
    assert db.drafts == []
    assert db.usage_rows == []


def test_seven_gold_tools_feasibility_freetime_and_internal_only_guard() -> None:
    db = _PlannerDB()
    tools = GroundedTravelTools(db=db, valhalla_url="http://127.0.0.1:59999")

    pois = tools.search_gold_destinations(admin_unit_code="48", limit=4)
    assert len(pois) == 2
    search_sql = next(sql for sql, _ in db.queries if "FROM destinations d" in sql and "ST_DWithin" not in sql)
    assert "COALESCE(d.redistribution_policy, 'PUBLIC_OK') <> 'INTERNAL_ONLY'" in search_sql
    assert "d.updated_at" in search_sql

    feasibility = tools.check_opening_hours_feasibility(pois, num_days=2)
    assert feasibility["feasible"] is True
    assert [s["day_number"] for s in feasibility["scheduled_stops"]] == [1, 2]
    assert feasibility["scheduled_stops"][0]["hours_verified"] is True
    assert feasibility["scheduled_stops"][1]["hours_verified"] is False
    assert any("Cham Museum" in w for w in feasibility["warnings"])

    free_time = tools.suggest_free_time_near_stay(
        stay_lat=16.059,
        stay_lng=108.224,
        exclude_ids=[db.poi_1, db.poi_2],
        free_minutes=120,
    )
    assert len(free_time) == 1
    assert free_time[0]["destination_id"] == db.poi_freetime
    ft_sql = next(sql for sql, _ in db.queries if "ST_DWithin" in sql)
    assert "COALESCE(d.redistribution_policy, 'PUBLIC_OK') <> 'INTERNAL_ONLY'" in ft_sql


def test_real_openai_provider_adapter_tracks_usage_and_handles_faults(monkeypatch: pytest.MonkeyPatch) -> None:
    db = _PlannerDB()
    settings = Settings(llm_provider="openai", llm_api_key="sk-test-valid", llm_model="gpt-4o-mini")
    client = _build_app(db, settings)

    def fake_valhalla_post(url: str, json: dict[str, Any], timeout: float) -> Any:
        class _ValResp:
            status_code = 200

            def json(self) -> dict[str, Any]:
                return {"trip": {"summary": {"length": 1.2, "time": 240.0}, "legs": []}}

        return _ValResp()

    def fake_llm_post(url: str, headers: dict[str, Any], json: dict[str, Any], timeout: float) -> Any:
        class _LlmResp:
            status_code = 200

            def json(self) -> dict[str, Any]:
                return {
                    "choices": [
                        {
                            "message": {
                                "content": '{"ordered_destination_ids":["'
                                + db.poi_2
                                + '","'
                                + db.poi_1
                                + '","hallucinated-id"],"summary":"Lịch trình Đà Nẵng 2 ngày"}'
                            }
                        }
                    ],
                    "usage": {"prompt_tokens": 210, "completion_tokens": 55},
                }

        return _LlmResp()

    def fake_dispatch_post(url: str, **kwargs: Any) -> Any:
        if "/route" in url:
            return fake_valhalla_post(url, kwargs["json"], kwargs["timeout"])
        return fake_llm_post(url, kwargs["headers"], kwargs["json"], kwargs["timeout"])

    monkeypatch.setattr(httpx, "post", fake_dispatch_post)

    res = client.post(
        "/api/v1/demo/agent/plan",
        json={
            "prompt": "Đà Nẵng 2 ngày",
            "transport_mode": "CAR",
            "num_days": 2,
            "stay_lat": 16.059,
            "stay_lng": 108.224,
            "free_time_minutes": 120,
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["routing_status"] == "OK"
    assert body["grounded_100_pct"] is True
    assert [s["destination_id"] for s in body["stops"]] == [db.poi_2, db.poi_1]
    assert all(s["primary_source"] and s["updated_at"] for s in body["stops"])
    assert body["feasibility"]["feasible"] is True
    assert len(body["plan_b_alternatives"]) == 1
    assert len(body["free_time_suggestions"]) == 1
    assert body["tool_loops_used"] <= settings.llm_max_tool_loops
    assert body["usage"]["provider"] == "openai"
    assert body["usage"]["prompt_tokens"] == 210
    assert body["usage"]["completion_tokens"] == 55
    assert body["usage"]["estimated_cost_usd"] > 0

    # HTTP 503 from provider -> structured 503 AI_UNAVAILABLE + usage recorded as ERROR
    def fake_llm_503(*args: Any, **kwargs: Any) -> Any:
        class _ErrResp:
            status_code = 503

            def json(self) -> dict[str, Any]:
                return {}

        return _ErrResp()

    monkeypatch.setattr(demo_ai_provider.httpx, "post", fake_llm_503)
    err = client.post("/api/v1/demo/agent/plan", json={"prompt": "Đà Nẵng", "transport_mode": "CAR"})
    assert err.status_code == 503
    assert err.json()["error_code"] == "AI_UNAVAILABLE"
    assert db.usage_rows[-1][-1] == "ERROR"
    assert db.drafts == []

    # Timeout from provider -> structured 503 AI_UNAVAILABLE + usage recorded as TIMEOUT
    def fake_llm_timeout(*args: Any, **kwargs: Any) -> Any:
        raise httpx.ReadTimeout("timeout")

    monkeypatch.setattr(demo_ai_provider.httpx, "post", fake_llm_timeout)
    tout = client.post("/api/v1/demo/agent/plan", json={"prompt": "Đà Nẵng", "transport_mode": "CAR"})
    assert tout.status_code == 503
    assert tout.json()["error_code"] == "AI_UNAVAILABLE"
    assert db.usage_rows[-1][-1] == "TIMEOUT"


def test_spend_cap_loop_limit_and_popular_itinerary_cache(monkeypatch: pytest.MonkeyPatch) -> None:
    # 1. Spend cap enforced before provider/tool calls
    capped_db = _PlannerDB(spend_usd=5.0)
    settings = Settings(llm_provider="openai", llm_api_key="sk-test", llm_daily_spend_cap_usd=5.0)
    called_provider = False

    def fail_if_called(*args: Any, **kwargs: Any) -> Any:
        nonlocal called_provider
        called_provider = True
        raise AssertionError("Provider must not be called when spend cap reached")

    monkeypatch.setattr(demo_ai_provider.httpx, "post", fail_if_called)
    capped_client = _build_app(capped_db, settings)
    cap_res = capped_client.post("/api/v1/demo/agent/plan", json={"prompt": "Đà Nẵng"})
    assert cap_res.status_code == 429
    assert cap_res.json()["error_code"] == "LLM_SPEND_CAP_EXCEEDED"
    assert called_provider is False

    # 2. Versioned popular itinerary cache avoids duplicate LLM provider calls
    db = _PlannerDB()
    redis = _FakeRedis()
    provider_calls = 0

    def fake_llm_ok(*args: Any, **kwargs: Any) -> Any:
        nonlocal provider_calls
        provider_calls += 1

        class _LlmResp:
            status_code = 200

            def json(self) -> dict[str, Any]:
                return {
                    "choices": [{"message": {"content": '{"ordered_destination_ids":[],"summary":"OK"}'}}],
                    "usage": {"prompt_tokens": 100, "completion_tokens": 30},
                }

        return _LlmResp()

    def fake_http_post(url: str, **kwargs: Any) -> Any:
        if "/route" in url:
            return type(
                "R",
                (),
                {"status_code": 200, "json": lambda self: {"trip": {"summary": {"length": 1.0, "time": 120.0}, "legs": []}}},
            )()
        return fake_llm_ok(url, **kwargs)

    monkeypatch.setattr(httpx, "post", fake_http_post)
    cached_client = _build_app(db, Settings(llm_provider="openai", llm_api_key="sk-test"), redis_store=redis)
    first = cached_client.post("/api/v1/demo/agent/plan", json={"prompt": "Đà Nẵng", "num_days": 1})
    assert first.status_code == 200
    assert first.json()["cache_hit"] is False
    assert provider_calls == 1

    second = cached_client.post("/api/v1/demo/agent/plan", json={"prompt": "Đà Nẵng", "num_days": 1})
    assert second.status_code == 200
    assert second.json()["cache_hit"] is True
    assert provider_calls == 1
