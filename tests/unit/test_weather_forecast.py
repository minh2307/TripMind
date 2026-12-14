"""Unit tests for TripMind Weather Forecast service & API (Guest daily + Guide hourly)."""

from __future__ import annotations

import sys
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
API_DIR = ROOT / "services" / "api"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(API_DIR) not in sys.path:
    sys.path.insert(0, str(API_DIR))

from auth_helpers import FakeSecurityRedis, issue_test_token
from app.core.security import hash_api_key
from app.main import create_app
from app.modules.weather.service import fetch_daily_forecast, fetch_hourly_forecast


class _FakeRedis(FakeSecurityRedis):
    def __init__(self) -> None:
        super().__init__()
        self.json_store: dict[str, Any] = {}

    def get_json(self, key: str) -> Any | None:
        return self.json_store.get(key)

    def set_json(self, key: str, value: Any, ttl_seconds: int = 120) -> None:
        self.json_store[key] = value


def test_fetch_daily_forecast_parses_and_caches_in_redis() -> None:
    today = date(2026, 12, 14)
    calls = 0

    def _fake_fetcher(_url: str, params: dict[str, Any]) -> dict[str, Any]:
        nonlocal calls
        calls += 1
        assert params["start_date"] == "2026-12-15"
        assert params["end_date"] == "2026-12-16"
        return {
            "daily": {
                "time": ["2026-12-15", "2026-12-16"],
                "weather_code": [1, 63],
                "temperature_2m_min": [21.2, 20.0],
                "temperature_2m_max": [28.4, 24.1],
                "precipitation_probability_max": [15, 85],
            }
        }

    redis = _FakeRedis()
    first = fetch_daily_forecast(
        16.0544,
        108.2022,
        date(2026, 12, 15),
        date(2026, 12, 16),
        redis_store=redis,
        fetcher=_fake_fetcher,
        today=today,
    )
    assert first["status"] == "AVAILABLE"
    assert first["cache_hit"] is False
    assert len(first["days"]) == 2
    assert first["days"][0]["is_rain_warning"] is False
    assert first["days"][0]["icon"] == "cloud_sun"
    assert first["days"][1]["is_rain_warning"] is True
    assert first["days"][1]["precip_prob_pct"] == 85
    assert first["days"][1]["icon"] == "rain"

    second = fetch_daily_forecast(
        16.0544,
        108.2022,
        date(2026, 12, 15),
        date(2026, 12, 16),
        redis_store=redis,
        fetcher=_fake_fetcher,
        today=today,
    )
    assert second["cache_hit"] is True
    assert calls == 1


def test_fetch_daily_forecast_out_of_range_and_unavailable_graceful() -> None:
    today = date(2026, 12, 14)
    out = fetch_daily_forecast(
        16.0544,
        108.2022,
        today + timedelta(days=20),
        today + timedelta(days=22),
        fetcher=lambda _u, _p: (_ for _ in ()).throw(AssertionError("should not fetch")),
        today=today,
    )
    assert out["status"] == "OUT_OF_RANGE"
    assert out["days"] == []

    partial = fetch_daily_forecast(
        16.0544,
        108.2022,
        today + timedelta(days=14),
        today + timedelta(days=20),
        fetcher=lambda _u, p: {
            "daily": {
                "time": [p["start_date"], p["end_date"]],
                "weather_code": [0, 3],
                "temperature_2m_min": [22.0, 21.0],
                "temperature_2m_max": [29.0, 28.0],
                "precipitation_probability_max": [10, 20],
            }
        },
        today=today,
    )
    assert partial["status"] == "PARTIAL"
    assert len(partial["days"]) == 2

    def _boom(_url: str, _params: dict[str, Any]) -> dict[str, Any]:
        raise RuntimeError("network timeout")

    unavailable = fetch_daily_forecast(
        16.0544,
        108.2022,
        today,
        today + timedelta(days=1),
        fetcher=_boom,
        today=today,
    )
    assert unavailable["status"] == "UNAVAILABLE"
    assert unavailable["days"] == []


def test_fetch_hourly_forecast_filters_from_current_hour() -> None:
    now_vn = datetime(2026, 12, 14, 14, 20, tzinfo=timezone(timedelta(hours=7)))
    res = fetch_hourly_forecast(
        15.8770,
        108.3260,
        target_date=now_vn.date(),
        hours=3,
        fetcher=lambda _u, _p: {
            "hourly": {
                "time": [
                    "2026-12-14T13:00",
                    "2026-12-14T14:00",
                    "2026-12-14T15:00",
                    "2026-12-14T16:00",
                    "2026-12-14T17:00",
                ],
                "weather_code": [1, 2, 80, 95, 3],
                "temperature_2m": [28.0, 27.5, 25.0, 24.0, 24.5],
                "precipitation_probability": [10, 20, 85, 90, 30],
            }
        },
        now_local=now_vn,
    )
    assert res["status"] == "AVAILABLE"
    assert [s["time"] for s in res["slots"]] == ["14:00", "15:00", "16:00"]
    assert res["slots"][1]["is_rain_warning"] is True
    assert res["has_rain_warning"] is True


def test_weather_endpoints_ownership_province_lookup_and_shared_expiry(monkeypatch: Any) -> None:
    owner_id = str(uuid.uuid4())
    other_id = str(uuid.uuid4())
    trip_id = str(uuid.uuid4())

    class _FakeDB:
        def fetch_one(self, sql: str, params: tuple = ()):
            if "FROM demo_trips" in sql:
                return {
                    "id": trip_id,
                    "owner_user_id": owner_id,
                    "title": "Da Nang Trip",
                    "start_date": date.today(),
                    "end_date": date.today() + timedelta(days=1),
                    "transport_mode": "CAR",
                    "created_at": datetime.now(timezone.utc),
                }
            if "AVG(ST_Y" in sql:
                return {"latitude": 16.0544, "longitude": 108.2022}
            if "FROM demo_share_links" in sql:
                token_hash = params[0]
                if token_hash == hash_api_key("expired_token_xyz"):
                    return {
                        "trip_id": trip_id,
                        "start_date": date.today(),
                        "end_date": date.today(),
                        "revoked_at": None,
                        "is_expired": True,
                    }
                if token_hash == hash_api_key("valid_token_abc"):
                    return {
                        "trip_id": trip_id,
                        "start_date": date.today(),
                        "end_date": date.today(),
                        "revoked_at": None,
                        "is_expired": False,
                        "itinerary_json": {
                            "stops": [{"latitude": 16.0544, "longitude": 108.2450}]
                        },
                    }
                return None
            if "FROM itinerary_clones_and_live" in sql:
                return None
            return None

        def fetch_all(self, sql: str, _params: tuple = ()):
            if "FROM trip_stops" in sql:
                return [
                    {
                        "stop_id": str(uuid.uuid4()),
                        "destination_id": str(uuid.uuid4()),
                        "canonical_name": "Bãi biển Mỹ Khê",
                        "category": "BEACH",
                        "latitude": 16.0544,
                        "longitude": 108.2450,
                        "province_code": "48",
                        "estimated_ticket_price_vnd": 0,
                        "verification_status": "VERIFIED",
                        "data_quality_score": 95,
                        "day_number": 1,
                        "stop_order": 1,
                        "planned_time": "09:00",
                        "duration_minutes": 60,
                        "note": None,
                    }
                ]
            return []

    def _mock_open_meteo(_url: str, params: dict[str, Any]) -> dict[str, Any]:
        if "hourly" in params:
            today_str = date.today().isoformat()
            return {
                "hourly": {
                    "time": [f"{today_str}T{h:02d}:00" for h in range(24)],
                    "weather_code": [80 if h == 15 else 1 for h in range(24)],
                    "temperature_2m": [26.0 for _ in range(24)],
                    "precipitation_probability": [80 if h == 15 else 15 for h in range(24)],
                }
            }
        start = date.fromisoformat(params["start_date"])
        end = date.fromisoformat(params["end_date"])
        days = []
        cur = start
        while cur <= end:
            days.append(cur.isoformat())
            cur += timedelta(days=1)
        return {
            "daily": {
                "time": days,
                "weather_code": [63 for _ in days],
                "temperature_2m_min": [21.0 for _ in days],
                "temperature_2m_max": [27.0 for _ in days],
                "precipitation_probability_max": [75 for _ in days],
            }
        }

    monkeypatch.setattr("app.modules.weather.service._default_open_meteo_get", _mock_open_meteo)

    app = create_app()
    app.state.redis = _FakeRedis()
    app.state.db = _FakeDB()
    client = TestClient(app)

    owner_token = issue_test_token(app, owner_id, "TRAVELER")
    other_token = issue_test_token(app, other_id, "TRAVELER")

    # 1. Ownership check on /trips/{id}/weather
    forbidden = client.get(
        f"/api/v1/trips/{trip_id}/weather",
        headers={"Authorization": f"Bearer {other_token}"},
    )
    assert forbidden.status_code == 403

    trip_weather = client.get(
        f"/api/v1/trips/{trip_id}/weather",
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert trip_weather.status_code == 200
    body = trip_weather.json()
    assert body["status"] == "AVAILABLE"
    assert len(body["days"]) == 2
    assert body["days"][0]["is_rain_warning"] is True

    # 2. Province hourly weather for Guide Studio
    hourly = client.get("/api/v1/weather/forecast?province_code=48&mode=hourly&hours=6")
    assert hourly.status_code == 200
    assert hourly.json()["status"] == "AVAILABLE"
    assert len(hourly.json()["slots"]) > 0

    # 3. Shared trip weather (valid vs expired 410 vs missing 404)
    shared_ok = client.get("/api/v1/shared/valid_token_abc/weather")
    assert shared_ok.status_code == 200
    assert shared_ok.json()["status"] == "AVAILABLE"

    shared_gone = client.get("/api/v1/shared/expired_token_xyz/weather")
    assert shared_gone.status_code == 410

    shared_missing = client.get("/api/v1/shared/unknown_token/weather")
    assert shared_missing.status_code == 404
