"""Unit tests for APP-1-09 User Trips & Route Builder, APP-1-07 Valhalla Redis Cache, and Auth Register."""

from __future__ import annotations

import sys
import uuid
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

ROOT = Path(__file__).resolve().parents[2]
API_DIR = ROOT / "services" / "api"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(API_DIR) not in sys.path:
    sys.path.insert(0, str(API_DIR))

from app.modules.auth.router import RegisterRequest
from app.modules.demo_ai.tools import GroundedTravelTools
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
        lambda o, d, m: {"distance_km": 3.25, "duration_minutes": 6.5, "routing_engine": "fallback_haversine"},
        "MOTORCYCLE",
    )
    assert len(summary["route_segments"]) == 2
    assert summary["total_distance_km"] == 6.5
    assert summary["total_duration_minutes"] == 13.0
    assert summary["routing_engines"] == ["fallback_haversine"]

    snap = build_itinerary_snapshot(
        {"id": "t1", "title": "Da Nang", "transport_mode": "MOTORCYCLE"},
        stops,
        summary,
    )
    assert snap["grounded_100_pct"] is True
    assert snap["status"] == "PROPOSED"
    assert len(snap["stops"]) == 3


def test_valhalla_route_segment_redis_cache_hit_and_fallback() -> None:
    redis = _FakeRedis()
    tools = GroundedTravelTools(db=None, valhalla_url="http://127.0.0.1:59999", redis_store=redis)

    first = tools.route_segment((16.0544, 108.2022), (15.8801, 108.3380), "CAR")
    assert first["routing_engine"] == "fallback_haversine"
    assert first["cache_hit"] is False
    assert first["distance_km"] > 15.0
    assert len(redis.store) == 1

    second = tools.route_segment((16.0544, 108.2022), (15.8801, 108.3380), "CAR")
    assert second["cache_hit"] is True
    assert second["distance_km"] == first["distance_km"]
    assert second["duration_minutes"] == first["duration_minutes"]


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
