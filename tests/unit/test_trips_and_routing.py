"""Unit tests for APP-1-09 User Trips & Route Builder, APP-1-07 Valhalla Redis Cache, and Auth Register."""

from __future__ import annotations

import json
import sys
import uuid
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

ROOT = Path(__file__).resolve().parents[2]
API_DIR = ROOT / "services" / "api"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(API_DIR) not in sys.path:
    sys.path.insert(0, str(API_DIR))

from app.core.config import get_settings
from app.core.errors import register_exception_handlers
from app.core.security import AuthContext, get_current_user
from app.modules.auth.router import RegisterRequest
from app.modules.demo_ai import router as demo_ai_router
from app.modules.demo_ai import tools as demo_ai_tools
from app.modules.demo_ai.tools import GroundedTravelTools, decode_valhalla_polyline6
from app.modules.destinations.router import search_destinations
from app.modules.finance.service import summarize_budget
from app.modules.trips import router as trips_router
from app.modules.trips.service import build_itinerary_snapshot, compute_trip_route, normalize_and_validate_stops


class _FakeRedis:
    def __init__(self) -> None:
        self.store: dict[str, Any] = {}

    def get_json(self, key: str) -> Any | None:
        return self.store.get(key)

    def set_json(self, key: str, value: Any, ttl_seconds: int = 120) -> None:
        self.store[key] = value


def test_normalize_and_validate_stops_orders_and_rejects_duplicates() -> None:
    d1, d2, d3 = str(uuid.uuid4()), str(uuid.uuid4()), str(uuid.uuid4())
    ordered = normalize_and_validate_stops(
        [
            {"destination_id": d3, "day_number": 2, "stop_order": 1},
            {"destination_id": d2, "day_number": 1, "stop_order": 2},
            {"destination_id": d1, "day_number": 1, "stop_order": 1},
        ]
    )
    assert [s["destination_id"] for s in ordered] == [d1, d2, d3]

    with pytest.raises(ValueError, match="Duplicate stop slot"):
        normalize_and_validate_stops(
            [
                {"destination_id": d1, "day_number": 1, "stop_order": 1},
                {"destination_id": d2, "day_number": 1, "stop_order": 1},
            ]
        )


def test_replace_trip_stops_rejects_an_unknown_gold_id_before_writing() -> None:
    trip_id, user_id, unknown_id = (str(uuid.uuid4()) for _ in range(3))
    app = FastAPI()
    register_exception_handlers(app)
    app.include_router(trips_router.router)
    app.dependency_overrides[get_current_user] = lambda: AuthContext("USER", user_id, "TRAVELER")
    app.state.db = SimpleNamespace(
        fetch_one=lambda *_: {"owner_user_id": user_id},
        fetch_all=lambda *_: [],
    )
    response = TestClient(app).put(
        f"/api/v1/trips/{trip_id}/stops",
        json={"stops": [{"destination_id": unknown_id, "stop_order": 1}]},
    )
    assert response.status_code == 422
    assert response.json()["error_code"] == "INVALID_GOLD_DESTINATIONS"


def test_compute_trip_route_multi_and_single_stop() -> None:
    single = compute_trip_route(
        [{"destination_id": "a", "latitude": 16.05, "longitude": 108.2, "canonical_name": "A"}],
        lambda o, d, m: {"distance_km": 1.0, "duration_minutes": 2.0, "routing_engine": "valhalla"},
        "CAR",
    )
    assert single["route_segments"] == []
    assert single["total_distance_km"] == 0.0
    assert single["total_duration_minutes"] == 0.0

    stops = [
        {"destination_id": "a", "latitude": 16.05, "longitude": 108.20, "canonical_name": "Stop A"},
        {"destination_id": "b", "latitude": 16.07, "longitude": 108.22, "canonical_name": "Stop B"},
        {"destination_id": "c", "latitude": 16.10, "longitude": 108.25, "canonical_name": "Stop C"},
    ]
    summary = compute_trip_route(
        stops,
        lambda o, d, m: {
            "distance_km": 3.25,
            "duration_minutes": 6.5,
            "routing_engine": "valhalla",
            "routing_status": "OK",
            "is_estimated": False,
        },
        "MOTORCYCLE",
    )
    assert len(summary["route_segments"]) == 2
    assert summary["total_distance_km"] == 6.5
    assert summary["total_duration_minutes"] == 13.0
    assert summary["routing_engines"] == ["valhalla"]
    assert summary["routing_status"] == "OK"
    assert summary["routing_degraded"] is False
    assert summary["routing_error_code"] is None

    snap = build_itinerary_snapshot(
        {"id": "t1", "title": "Da Nang", "transport_mode": "MOTORCYCLE"},
        stops,
        summary,
    )
    assert snap["grounded_100_pct"] is True
    assert snap["routing_status"] == "OK"
    assert snap["routing_degraded"] is False
    assert snap["status"] == "PROPOSED"
    assert len(snap["stops"]) == 3


def test_degraded_trip_route_and_snapshot_are_not_certified() -> None:
    stops = [
        {"destination_id": "a", "latitude": 16.05, "longitude": 108.20, "canonical_name": "Stop A"},
        {"destination_id": "b", "latitude": 16.07, "longitude": 108.22, "canonical_name": "Stop B"},
    ]
    summary = compute_trip_route(
        stops,
        lambda o, d, m: {
            "distance_km": None,
            "duration_minutes": None,
            "estimated_distance_km": 3.25,
            "estimated_duration_minutes": 6.5,
            "routing_engine": "unavailable",
            "routing_status": "ROUTING_UNAVAILABLE",
            "is_estimated": True,
            "geometry": None,
            "error_code": "ROUTING_UNAVAILABLE",
        },
        "CAR",
    )
    assert summary["routing_status"] == "ROUTING_UNAVAILABLE"
    assert summary["routing_degraded"] is True
    assert summary["routing_error_code"] == "ROUTING_UNAVAILABLE"
    assert summary["total_distance_km"] is None
    assert summary["total_duration_minutes"] is None
    assert summary["estimated_total_distance_km"] == 3.25
    assert summary["estimated_total_duration_minutes"] == 6.5

    snap = build_itinerary_snapshot(
        {"id": "t1", "title": "Da Nang", "transport_mode": "CAR"},
        stops,
        summary,
    )
    assert snap["grounded_100_pct"] is False
    assert snap["routing_status"] == "ROUTING_UNAVAILABLE"
    assert snap["routing_degraded"] is True
    assert snap["routing_error_code"] == "ROUTING_UNAVAILABLE"


def _encode_polyline6(points: list[tuple[float, float]]) -> str:
    """Encode (lat, lng) pairs with 1e-6 precision matching Valhalla shape encoding."""
    out: list[str] = []
    prev_lat = 0
    prev_lng = 0
    for lat, lng in points:
        ilat = int(round(lat * 1_000_000))
        ilng = int(round(lng * 1_000_000))
        for diff in (ilat - prev_lat, ilng - prev_lng):
            v = ~(diff << 1) if diff < 0 else (diff << 1)
            while v >= 0x20:
                out.append(chr((0x20 | (v & 0x1F)) + 63))
                v >>= 5
            out.append(chr(v + 63))
        prev_lat, prev_lng = ilat, ilng
    return "".join(out)


def test_decode_valhalla_polyline6_accuracy() -> None:
    expected = [(16.054400, 108.202200), (16.061234, 108.215678), (15.880100, 108.338000)]
    encoded = _encode_polyline6(expected)
    decoded = decode_valhalla_polyline6(encoded)
    assert decoded == [[108.2022, 16.0544], [108.215678, 16.061234], [108.338, 15.8801]]


def test_valhalla_down_then_up_recovery_no_fallback_cache_poisoning(monkeypatch: pytest.MonkeyPatch) -> None:
    redis = _FakeRedis()
    tools = GroundedTravelTools(db=None, valhalla_url="http://127.0.0.1:59999", redis_store=redis)

    first = tools.route_segment((16.0544, 108.2022), (15.8801, 108.3380), "CAR")
    assert first["routing_engine"] == "unavailable"
    assert first["routing_status"] == "ROUTING_UNAVAILABLE"
    assert first["is_estimated"] is True
    assert first["error_code"] == "ROUTING_UNAVAILABLE"
    assert first["distance_km"] is None
    assert first["duration_minutes"] is None
    assert first["geometry"] is None
    assert first["cache_hit"] is False
    assert first["estimated_distance_km"] > 15.0
    assert len(redis.store) == 0

    shape = _encode_polyline6([(16.0544, 108.2022), (15.96, 108.27), (15.8801, 108.3380)])
    calls: list[dict[str, Any]] = []

    class _FakeResponse:
        status_code = 200

        def json(self) -> dict[str, Any]:
            return {
                "trip": {
                    "summary": {"length": 27.4, "time": 2160.0},
                    "legs": [{"shape": shape}],
                }
            }

    def fake_post(url: str, json: dict[str, Any], timeout: float) -> _FakeResponse:
        calls.append({"url": url, "json": json, "timeout": timeout})
        return _FakeResponse()

    monkeypatch.setattr(demo_ai_tools.httpx, "post", fake_post)

    second = tools.route_segment((16.0544, 108.2022), (15.8801, 108.3380), "CAR")
    assert second["routing_engine"] == "valhalla"
    assert second["routing_status"] == "OK"
    assert second["is_estimated"] is False
    assert second["error_code"] is None
    assert second["distance_km"] == 27.4
    assert second["duration_minutes"] == 36.0
    assert second["geometry"] == {
        "type": "LineString",
        "coordinates": [[108.2022, 16.0544], [108.27, 15.96], [108.338, 15.8801]],
    }
    assert second["cache_hit"] is False
    assert len(redis.store) == 1
    assert len(calls) == 1

    third = tools.route_segment((16.0544, 108.2022), (15.8801, 108.3380), "CAR")
    assert third["cache_hit"] is True
    assert third["distance_km"] == 27.4
    assert third["geometry"] == second["geometry"]
    assert len(calls) == 1


def test_stale_legacy_fallback_cache_entry_is_ignored(monkeypatch: pytest.MonkeyPatch) -> None:
    redis = _FakeRedis()
    cache_key = "route:CAR:16.05440,108.20220:15.88010,108.33800"
    redis.store[cache_key] = {
        "routing_engine": "fallback_haversine",
        "distance_km": 10.0,
        "duration_minutes": 15.0,
    }
    shape = _encode_polyline6([(16.0544, 108.2022), (15.8801, 108.3380)])

    class _FakeResponse:
        status_code = 200

        def json(self) -> dict[str, Any]:
            return {"trip": {"summary": {"length": 26.2, "time": 1920.0}, "legs": [{"shape": shape}]}}

    monkeypatch.setattr(demo_ai_tools.httpx, "post", lambda *args, **kwargs: _FakeResponse())
    tools = GroundedTravelTools(db=None, valhalla_url="http://valhalla.local", redis_store=redis)
    res = tools.route_segment((16.0544, 108.2022), (15.8801, 108.3380), "CAR")
    assert res["cache_hit"] is False
    assert res["routing_engine"] == "valhalla"
    assert res["distance_km"] == 26.2


@pytest.mark.parametrize(
    ("mode", "expected_costing"),
    [("CAR", "auto"), ("MOTORCYCLE", "motorcycle"), ("WALKING", "pedestrian")],
)
def test_valhalla_three_modes_send_costing_and_return_geometry(
    monkeypatch: pytest.MonkeyPatch, mode: str, expected_costing: str
) -> None:
    seen_costings: list[str] = []
    shape = _encode_polyline6([(16.0544, 108.2022), (16.0600, 108.2100)])

    class _FakeResponse:
        status_code = 200

        def json(self) -> dict[str, Any]:
            return {"trip": {"summary": {"length": 1.4, "time": 300.0}, "legs": [{"shape": shape}]}}

    def fake_post(url: str, json: dict[str, Any], timeout: float) -> _FakeResponse:
        seen_costings.append(json["costing"])
        return _FakeResponse()

    monkeypatch.setattr(demo_ai_tools.httpx, "post", fake_post)
    tools = GroundedTravelTools(db=None, valhalla_url="http://valhalla.local", redis_store=None)
    res = tools.route_segment((16.0544, 108.2022), (16.0600, 108.2100), mode)
    assert seen_costings == [expected_costing]
    assert res["routing_engine"] == "valhalla"
    assert res["geometry"]["type"] == "LineString"
    assert len(res["geometry"]["coordinates"]) == 2


def test_router_and_planner_propagate_degraded_routing_and_keep_gold_finance_independent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user_id = str(uuid.uuid4())
    trip_id = str(uuid.uuid4())
    poi_1 = str(uuid.uuid4())
    poi_2 = str(uuid.uuid4())
    poi_3 = str(uuid.uuid4())

    class _MockDB:
        def fetch_one(self, sql: str, params: tuple[Any, ...] = ()) -> dict[str, Any] | None:
            if "SUM(estimated_cost_usd)" in sql:
                return {"total_usd": 0.0}
            if "FROM demo_trips" in sql:
                return {
                    "id": trip_id,
                    "owner_user_id": user_id,
                    "title": "Da Nang Trip",
                    "start_date": "2026-12-20",
                    "end_date": "2026-12-21",
                    "transport_mode": "CAR",
                    "created_at": "2026-12-16T00:00:00Z",
                }
            if "COUNT(*) AS cnt FROM destinations" in sql:
                return {"cnt": 1}
            return None

        def fetch_all(self, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
            if "FROM administrative_units" in sql:
                return [{"label": "Đà Nẵng", "id": "u48", "unit_code": "48", "name": "Đà Nẵng", "level_type": "PROVINCE_CITY",
                         "province_id": "u48", "province_code": "48", "province_name": "Đà Nẵng", "places": 0}]
            if "SELECT id::text AS id FROM destinations" in sql:
                return [{"id": poi_1}, {"id": poi_2}]
            if "FROM trip_stops ts" in sql:
                return [
                    {
                        "stop_id": str(uuid.uuid4()),
                        "destination_id": poi_1,
                        "day_number": 1,
                        "stop_order": 1,
                        "planned_time": "09:00",
                        "duration_minutes": 60,
                        "note": None,
                        "canonical_name": "Bridge",
                        "category": "CULTURE",
                        "latitude": 16.061,
                        "longitude": 108.227,
                        "province_code": "48",
                        "verification_status": "VERIFIED",
                        "data_quality_score": 90,
                    },
                    {
                        "stop_id": str(uuid.uuid4()),
                        "destination_id": poi_2,
                        "day_number": 1,
                        "stop_order": 2,
                        "planned_time": "11:00",
                        "duration_minutes": 60,
                        "note": None,
                        "canonical_name": "Beach",
                        "category": "BEACH",
                        "latitude": 16.059,
                        "longitude": 108.248,
                        "province_code": "48",
                        "verification_status": "VERIFIED",
                        "data_quality_score": 90,
                    },
                ]
            if "FROM destinations d" in sql and "CROSS JOIN" in sql:
                return [{"destination_id": poi_3}]
            if "FROM destinations d" in sql:
                return [
                    {
                        "destination_id": poi_1,
                        "canonical_name": "Bridge",
                        "category": "CULTURE",
                        "latitude": 16.061,
                        "longitude": 108.227,
                        "province_code": "48",
                        "opening_hours_json": None,
                        "estimated_ticket_price_vnd": None,
                        "verification_status": "VERIFIED",
                        "data_quality_score": 90,
                        "primary_source": "OSM",
                    },
                    {
                        "destination_id": poi_2,
                        "canonical_name": "Beach",
                        "category": "BEACH",
                        "latitude": 16.059,
                        "longitude": 108.248,
                        "province_code": "48",
                        "opening_hours_json": None,
                        "estimated_ticket_price_vnd": None,
                        "verification_status": "VERIFIED",
                        "data_quality_score": 90,
                        "primary_source": "OSM",
                    },
                ]
            return []

        def execute(self, sql: str, params: tuple[Any, ...] = ()) -> int:
            return 1

        def execute_returning(self, sql: str, params: tuple[Any, ...] = ()) -> dict[str, Any]:
            return {
                "id": trip_id,
                "owner_user_id": user_id,
                "title": "Da Nang Trip",
                "start_date": "2026-12-20",
                "end_date": "2026-12-21",
                "transport_mode": "CAR",
                "created_at": "2026-12-16T00:00:00Z",
            }

    def raise_connect(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("Valhalla down")

    monkeypatch.setattr(demo_ai_tools.httpx, "post", raise_connect)

    app = FastAPI()
    app.state.db = _MockDB()
    app.state.redis = None
    register_exception_handlers(app)
    app.include_router(trips_router.router)
    app.include_router(demo_ai_router.router)
    app.dependency_overrides[get_current_user] = lambda: AuthContext("USER", user_id, "TRAVELER")
    settings = get_settings()
    settings.valhalla_url = "http://127.0.0.1:59999"
    app.dependency_overrides[get_settings] = lambda: settings

    client = TestClient(app)

    trip_resp = client.get(f"/api/v1/trips/{trip_id}")
    assert trip_resp.status_code == 200
    trip_body = trip_resp.json()
    assert trip_body["routing_status"] == "ROUTING_UNAVAILABLE"
    assert trip_body["routing_degraded"] is True
    assert trip_body["routing_error_code"] == "ROUTING_UNAVAILABLE"
    assert trip_body["grounded_100_pct"] is False
    assert trip_body["total_distance_km"] is None

    plan_resp = client.post("/api/v1/demo/agent/plan", json={"prompt": "Da Nang", "transport_mode": "CAR"})
    assert plan_resp.status_code == 200
    plan_body = plan_resp.json()
    assert plan_body["routing_status"] == "ROUTING_UNAVAILABLE"
    assert plan_body["routing_degraded"] is True
    assert plan_body["grounded_100_pct"] is False

    # Gold search & Finance alerts remain completely independent of Valhalla.
    gold_res = search_destinations(
        type("Req", (), {"app": app})(),
        q=None,
        admin_unit=None,
        category=None,
        min_dq_score=None,
        page=1,
        page_size=10,
        _caller=None,
    )
    assert gold_res["total"] == 1
    alerts = summarize_budget({"FOOD": 2_000_000}, {"FOOD": 1_700_000})
    food_row = next(c for c in alerts["categories"] if c["category"] == "FOOD")
    assert food_row["alert_status"] == "WARNING_80_PERCENT"


def test_register_request_rejects_admin_roles() -> None:
    req = RegisterRequest(
        email="traveler@tripmind.vn",
        password="Password123!",
        display_name="Traveler One",
        role="TRAVELER",
    )
    assert req.role == "TRAVELER"

    for forbidden_role in ("ADMIN", "DATA_ADMIN", "B2B_ANALYST"):
        with pytest.raises(ValidationError):
            RegisterRequest(
                email="bad@tripmind.vn",
                password="Password123!",
                display_name="Bad Actor",
                role=forbidden_role,
            )


def test_patch_trip_metadata_recomputes_route_and_syncs_latest_draft(monkeypatch: pytest.MonkeyPatch) -> None:
    user_id = str(uuid.uuid4())
    trip_id = str(uuid.uuid4())
    poi_1 = str(uuid.uuid4())
    poi_2 = str(uuid.uuid4())
    shape = _encode_polyline6([(16.061, 108.227), (16.059, 108.248)])
    seen_costings: list[str] = []

    class _FakeResponse:
        status_code = 200

        def json(self) -> dict[str, Any]:
            return {"trip": {"summary": {"length": 2.4, "time": 1800.0}, "legs": [{"shape": shape}]}}

    def fake_post(url: str, json: dict[str, Any], timeout: float) -> _FakeResponse:
        seen_costings.append(json["costing"])
        return _FakeResponse()

    monkeypatch.setattr(demo_ai_tools.httpx, "post", fake_post)

    class _CoherenceDB:
        def __init__(self) -> None:
            self.trip = {
                "id": trip_id,
                "owner_user_id": user_id,
                "title": "Old Title",
                "start_date": "2026-12-20",
                "end_date": "2026-12-21",
                "transport_mode": "CAR",
                "created_at": "2026-12-16T00:00:00Z",
            }
            self.draft = {
                "id": "draft-1",
                "itinerary_json": {
                    "status": "PROPOSED",
                    "trip_id": trip_id,
                    "title": "Old Title",
                    "start_date": "2026-12-20",
                    "end_date": "2026-12-21",
                    "transport_mode": "CAR",
                    "snapshot_version": 1,
                    "stops": [],
                    "route_segments": [],
                },
            }

        def fetch_one(self, sql: str, params: tuple[Any, ...] = ()) -> dict[str, Any] | None:
            if "FROM demo_trips" in sql:
                return dict(self.trip)
            if "FROM demo_itinerary_drafts" in sql:
                return dict(self.draft)
            return None

        def fetch_all(self, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
            if "FROM trip_stops ts" in sql:
                return [
                    {
                        "stop_id": str(uuid.uuid4()),
                        "destination_id": poi_1,
                        "day_number": 1,
                        "stop_order": 1,
                        "planned_time": "09:00",
                        "duration_minutes": 60,
                        "note": None,
                        "canonical_name": "Bridge",
                        "category": "CULTURE",
                        "latitude": 16.061,
                        "longitude": 108.227,
                        "province_code": "48",
                        "verification_status": "VERIFIED",
                        "data_quality_score": 90,
                    },
                    {
                        "stop_id": str(uuid.uuid4()),
                        "destination_id": poi_2,
                        "day_number": 1,
                        "stop_order": 2,
                        "planned_time": "11:00",
                        "duration_minutes": 60,
                        "note": None,
                        "canonical_name": "Beach",
                        "category": "BEACH",
                        "latitude": 16.059,
                        "longitude": 108.248,
                        "province_code": "48",
                        "verification_status": "VERIFIED",
                        "data_quality_score": 90,
                    },
                ]
            return []

        def execute_returning(self, sql: str, params: tuple[Any, ...] = ()) -> dict[str, Any]:
            if "UPDATE demo_trips" in sql:
                self.trip["title"] = params[0]
                self.trip["start_date"] = str(params[1])
                self.trip["end_date"] = str(params[2])
                self.trip["transport_mode"] = params[3]
                return dict(self.trip)
            return {}

        @contextmanager
        def connection(self):
            db = self

            class _Cur:
                def __enter__(self):
                    return self

                def __exit__(self, *args: Any) -> None:
                    pass

                def execute(self, sql: str, params: tuple[Any, ...] = ()) -> None:
                    if "SELECT id FROM demo_trips" in sql:
                        self._res = {"id": trip_id}
                    elif "FROM demo_itinerary_drafts" in sql:
                        self._res = dict(db.draft)
                    elif "UPDATE demo_itinerary_drafts" in sql:
                        db.draft["itinerary_json"] = json.loads(params[0])
                        self._res = None
                    else:
                        self._res = None

                def fetchone(self) -> Any:
                    return self._res

            yield SimpleNamespace(cursor=_Cur, commit=lambda: None)

    db = _CoherenceDB()
    app = FastAPI()
    app.state.db = db
    app.state.redis = None
    register_exception_handlers(app)
    app.include_router(trips_router.router)
    app.dependency_overrides[get_current_user] = lambda: AuthContext("USER", user_id, "TRAVELER")
    settings = get_settings()
    settings.valhalla_url = "http://valhalla.local"
    app.dependency_overrides[get_settings] = lambda: settings

    client = TestClient(app)
    resp = client.patch(
        f"/api/v1/trips/{trip_id}",
        json={
            "title": "New Walking Title",
            "start_date": "2026-12-22",
            "end_date": "2026-12-23",
            "transport_mode": "WALKING",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["title"] == "New Walking Title"
    assert body["start_date"] == "2026-12-22"
    assert body["end_date"] == "2026-12-23"
    assert body["transport_mode"] == "WALKING"
    assert body["routing_status"] == "OK"
    assert body["grounded_100_pct"] is True
    assert len(body["route_segments"]) == 1
    assert seen_costings == ["pedestrian"]

    synced = db.draft["itinerary_json"]
    assert synced["title"] == "New Walking Title"
    assert synced["start_date"] == "2026-12-22"
    assert synced["end_date"] == "2026-12-23"
    assert synced["transport_mode"] == "WALKING"
    assert synced["snapshot_version"] == 2
    assert len(synced["route_segments"]) == 1


def test_shared_trip_coherence_legacy_normalization_expiry_and_privacy() -> None:
    class _ShareDB:
        def __init__(self, row: dict[str, Any] | None) -> None:
            self.row = row

        def fetch_one(self, sql: str, params: tuple[Any, ...] = ()) -> dict[str, Any] | None:
            return self.row

    legacy_row = {
        "expires_at": "2026-12-30T00:00:00Z",
        "revoked_at": None,
        "is_expired": False,
        "title": "Synced Title",
        "start_date": "2026-12-22",
        "end_date": "2026-12-23",
        "transport_mode": "WALKING",
        "draft_status": "PROPOSED",
        "itinerary_json": {
            "status": "PROPOSED",
            "title": "Stale Legacy Title",
            "transport_mode": "CAR",
            "stops": [{"destination_id": "poi-1", "canonical_name": "Bridge"}],
            "route_segments": [{"distance_km": 2.4}],
            "budgets": [{"category": "FOOD", "limit_vnd": 1000000}],
            "expenses": [{"amount_vnd": 50000}],
            "settlements": [],
            "owner_user_id": "secret-owner",
        },
    }

    app = FastAPI()
    app.state.db = _ShareDB(legacy_row)
    register_exception_handlers(app)
    app.include_router(demo_ai_router.router)
    client = TestClient(app)

    res = client.get("/api/v1/demo/shared-trips/tm_share_legacy")
    assert res.status_code == 200
    payload = res.json()
    assert payload["read_only"] is True
    assert payload["share_version_policy"] == "LATEST_SYNCED_DRAFT"
    assert payload["snapshot_version"] == 1
    assert payload["title"] == "Synced Title"
    assert payload["itinerary"]["title"] == "Synced Title"
    assert payload["itinerary"]["start_date"] == "2026-12-22"
    assert payload["itinerary"]["end_date"] == "2026-12-23"
    assert payload["itinerary"]["transport_mode"] == "WALKING"
    assert payload["itinerary"]["stops"] == [{"destination_id": "poi-1", "canonical_name": "Bridge"}]
    for sensitive_key in ("budgets", "expenses", "settlements", "owner_user_id"):
        assert sensitive_key not in payload
        assert sensitive_key not in payload["itinerary"]

    app.state.db = _ShareDB({**legacy_row, "is_expired": True})
    expired = client.get("/api/v1/demo/shared-trips/tm_share_legacy")
    assert expired.status_code == 410
    assert expired.json()["error_code"] == "SHARE_LINK_EXPIRED_OR_REVOKED"
