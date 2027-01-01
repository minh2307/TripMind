"""Live Docker E2E Integration Test for APP-1-09 (User Trips & Route), APP-1-07 (Valhalla Cache), & Auth Register."""

from __future__ import annotations

import os
import sys
import uuid
from pathlib import Path

import httpx
import psycopg
import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pipelines.tripmind_de.settings import get_pipeline_settings

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_INTEGRATION_TESTS") != "1",
    reason="Set RUN_INTEGRATION_TESTS=1 with live Docker stack to execute E2E Trips tests",
)


def test_sprint6_user_trips_route_plan_b_share_and_auth_e2e() -> None:
    settings = get_pipeline_settings()
    api_url = os.getenv("API_BASE_URL", "http://localhost:8000")

    ddl = (ROOT / "sql" / "postgis" / "07_user_trips_stops_schema.sql").read_text(encoding="utf-8")
    with psycopg.connect(settings.database_url) as conn:
        with conn.cursor() as cur:
            cur.execute(ddl)
            conn.commit()

    unique_email = f"traveler_{uuid.uuid4().hex[:8]}@tripmind.vn"
    with httpx.Client(base_url=api_url, timeout=15.0) as client:
        # 1. Verify ADMIN self-register is blocked
        bad_reg = client.post(
            "/api/v1/auth/register",
            json={
                "email": f"admin_{uuid.uuid4().hex[:6]}@tripmind.vn",
                "password": "Password123!",
                "display_name": "Attempt Admin",
                "role": "ADMIN",
            },
        )
        assert bad_reg.status_code == 400
        assert bad_reg.json()["error_code"] == "VALIDATION_ERROR"

        # 2. Register TRAVELER & check /auth/me
        reg = client.post(
            "/api/v1/auth/register",
            json={
                "email": unique_email,
                "password": "Password123!",
                "display_name": "E2E Traveler",
                "role": "TRAVELER",
            },
        )
        assert reg.status_code == 201, reg.text
        token = reg.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        me = client.get("/api/v1/auth/me", headers=headers)
        assert me.status_code == 200, me.text
        assert me.json()["email"] == unique_email
        assert me.json()["role"] == "TRAVELER"

        # 3. Fetch Gold destinations (at least 3)
        dest_resp = client.get("/api/v1/destinations", params={"limit": 10})
        assert dest_resp.status_code == 200, dest_resp.text
        items = dest_resp.json()["items"]
        assert len(items) >= 3
        p1, p2, p3 = items[0]["destination_id"], items[1]["destination_id"], items[2]["destination_id"]

        # 4. Create trip, list trips, patch trip
        create_trip = client.post(
            "/api/v1/trips",
            headers=headers,
            json={
                "title": "Hành trình Đà Nẵng - Hội An E2E",
                "start_date": "2026-12-20",
                "end_date": "2026-12-22",
                "transport_mode": "CAR",
            },
        )
        assert create_trip.status_code == 201, create_trip.text
        trip_id = create_trip.json()["id"]

        listed = client.get("/api/v1/trips", headers=headers)
        assert listed.status_code == 200
        assert any(t["id"] == trip_id for t in listed.json()["items"])

        patched = client.patch(
            f"/api/v1/trips/{trip_id}",
            headers=headers,
            json={"title": "Hành trình Khám phá Miền Trung", "transport_mode": "MOTORCYCLE"},
        )
        assert patched.status_code == 200
        assert patched.json()["transport_mode"] == "MOTORCYCLE"

        # 5. Reject non-Gold destination UUID
        fake_id = str(uuid.uuid4())
        bad_stops = client.put(
            f"/api/v1/trips/{trip_id}/stops",
            headers=headers,
            json={"stops": [{"destination_id": fake_id, "day_number": 1, "stop_order": 1}]},
        )
        assert bad_stops.status_code == 422, bad_stops.text
        assert bad_stops.json()["error_code"] == "INVALID_GOLD_DESTINATIONS"

        # 6. PUT 3 Gold stops & verify route_segments + Redis cache_hit on repeat pair
        put_stops = client.put(
            f"/api/v1/trips/{trip_id}/stops",
            headers=headers,
            json={
                "stops": [
                    {"destination_id": p1, "day_number": 1, "stop_order": 1, "planned_time": "08:30"},
                    {"destination_id": p2, "day_number": 1, "stop_order": 2, "planned_time": "10:30"},
                    {"destination_id": p3, "day_number": 1, "stop_order": 3, "planned_time": "14:00"},
                ]
            },
        )
        assert put_stops.status_code == 200, put_stops.text
        stops_body = put_stops.json()
        assert len(stops_body["stops"]) == 3
        assert len(stops_body["route_segments"]) == 2
        if stops_body.get("routing_status") == "OK":
            assert stops_body["grounded_100_pct"] is True
        else:
            # T025: fallback routing when Valhalla is offline must not be certified or cached as grounded
            assert stops_body["grounded_100_pct"] is False

        # Reorder stops preserving p1->p2 segment to verify Redis route caching contract (T025)
        reorder_stops = client.put(
            f"/api/v1/trips/{trip_id}/stops",
            headers=headers,
            json={
                "stops": [
                    {"destination_id": p1, "day_number": 1, "stop_order": 1},
                    {"destination_id": p2, "day_number": 1, "stop_order": 2},
                ]
            },
        )
        assert reorder_stops.status_code == 200, reorder_stops.text
        seg0 = reorder_stops.json()["route_segments"][0]
        if stops_body.get("routing_status") == "OK":
            assert seg0["cache_hit"] is True
        else:
            assert seg0["cache_hit"] is False

        # 7. Plan B lookup (wider radius so at least 1 nearby POI exists in seed)
        plan_b = client.post(
            f"/api/v1/trips/{trip_id}/plan-b",
            headers=headers,
            json={"destination_id": p2, "radius_km": 50.0, "apply_swap": False},
        )
        assert plan_b.status_code == 200, plan_b.text
        alts = plan_b.json()["alternatives"]
        if alts:
            swapped = client.post(
                f"/api/v1/trips/{trip_id}/plan-b",
                headers=headers,
                json={"destination_id": p2, "radius_km": 50.0, "apply_swap": True},
            )
            assert swapped.status_code == 200, swapped.text
            assert swapped.json()["swapped"] is True

        # 8. Share link & read-only view
        share_resp = client.post(
            f"/api/v1/trips/{trip_id}/share",
            headers=headers,
            json={"expires_in_hours": 24},
        )
        assert share_resp.status_code == 201, share_resp.text
        share_token = share_resp.json()["share_token"]

        shared_view = client.get(f"/api/v1/demo/shared-trips/{share_token}")
        assert shared_view.status_code == 200, shared_view.text
        assert shared_view.json()["read_only"] is True
        assert len(shared_view.json()["itinerary"]["stops"]) == 2

        # 9. Delete trip & confirm 404
        deleted = client.delete(f"/api/v1/trips/{trip_id}", headers=headers)
        assert deleted.status_code == 204
        missing = client.get(f"/api/v1/trips/{trip_id}", headers=headers)
        assert missing.status_code == 404
