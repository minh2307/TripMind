"""Live Docker Integration Tests for APP-3 (TC-APP-001 & TC-APP-002)."""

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

from pipelines.tripmind_de.gold_dbt_runner import refresh_gold_analytics
from pipelines.tripmind_de.kafka_microbatch import consume_kafka_microbatch
from pipelines.tripmind_de.lakehouse import ensure_lakehouse_tables, get_iceberg_catalog, read_table_rows
from pipelines.tripmind_de.settings import get_pipeline_settings

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_INTEGRATION_TESTS") != "1",
    reason="Set RUN_INTEGRATION_TESTS=1 with live Docker stack to execute E2E Guide & Affiliate tests",
)


def test_tc_app_001_002_affiliate_split_self_click_dbt_and_live_guide_hub() -> None:
    settings = get_pipeline_settings()
    api_url = os.getenv("API_BASE_URL", "http://localhost:8000")

    ensure_lakehouse_tables(settings)
    ddl = (ROOT / "sql" / "postgis" / "05_guide_affiliate_schema.sql").read_text(encoding="utf-8")
    with psycopg.connect(settings.database_url) as conn:
        with conn.cursor() as cur:
            cur.execute(ddl)
            conn.commit()
            cur.execute("SELECT id::text FROM destinations ORDER BY updated_at DESC LIMIT 3")
            dest_ids = [r[0] for r in cur.fetchall()]
            assert len(dest_ids) >= 2, "Need at least 2 Gold destinations seeded"

    with httpx.Client(base_url=api_url, timeout=15.0) as client:
        admin_login = client.post(
            "/api/v1/auth/login",
            json={"email": "admin@tripmind.vn", "password": os.getenv("BOOTSTRAP_ADMIN_PASSWORD", "TripMindAdmin2026!")},
        )
        assert admin_login.status_code == 200, admin_login.text
        admin_headers = {"Authorization": f"Bearer {admin_login.json()['access_token']}"}

        traveler_login = client.post(
            "/api/v1/auth/login",
            json={"email": "demo@tripmind.vn", "password": os.getenv("BOOTSTRAP_DEMO_PASSWORD", "TripMindDemo2026!")},
        )
        assert traveler_login.status_code == 200, traveler_login.text
        traveler_headers = {"Authorization": f"Bearer {traveler_login.json()['access_token']}"}

        guide_login = client.post(
            "/api/v1/auth/login",
            json={"email": "guide@tripmind.vn", "password": os.getenv("BOOTSTRAP_GUIDE_PASSWORD", "TripMindGuide2026!")},
        )
        assert guide_login.status_code == 200, guide_login.text
        guide_headers = {"Authorization": f"Bearer {guide_login.json()['access_token']}"}

        # 1. Verify 4 service groups affiliate links
        links_resp = client.get("/api/v1/affiliate/links")
        assert links_resp.status_code == 200, links_resp.text
        links = links_resp.json()["items"]
        groups = {item["service_group"] for item in links}
        assert {"HOTEL", "FOOD", "ACTIVITY", "TRANSPORT"}.issubset(groups)
        assert all(item["disclosure_label"] == "Liên kết đối tác" and item["non_ota"] is True for item in links)
        hotel_partner_id = next(item["partner_id"] for item in links if item["service_group"] == "HOTEL")

        # 2. TC-APP-002: Guide creates template grounded in Gold POIs
        tpl_resp = client.post(
            "/api/v1/guide/templates",
            headers=guide_headers,
            json={
                "province_code": "48",
                "title": f"Lich trinh Tho dia Da Nang {uuid.uuid4().hex[:6]}",
                "description": "Kham pha ban dia chuan Gold",
                "stops": [
                    {"destination_id": dest_ids[0], "day_number": 1, "time_slot": "08:30", "note": "Diem 1"},
                ],
            },
        )
        assert tpl_resp.status_code == 201, tpl_resp.text
        tpl = tpl_resp.json()
        guide_id = tpl["creator_guide_id"]

        # Ungrounded destination must be rejected
        bad_tpl = client.post(
            "/api/v1/guide/templates",
            headers=guide_headers,
            json={
                "province_code": "48",
                "title": "Fake POI Template",
                "stops": [{"destination_id": str(uuid.uuid4()), "day_number": 1}],
            },
        )
        assert bad_tpl.status_code == 400
        assert bad_tpl.json()["error_code"] == "INVALID_GOLD_DESTINATION"

        # Traveler clones template -> inherits creator_guide_id
        clone_resp = client.post(f"/api/v1/guide/templates/{tpl['id']}/clone", headers=traveler_headers)
        assert clone_resp.status_code == 201, clone_resp.text
        cloned = clone_resp.json()
        assert cloned["creator_guide_id"] == guide_id
        itinerary_id = cloned["id"]
        share_token = cloned["share_token"]

        # Guide triggers one-tap Plan B switch + pickup pin -> version bumps & live-shared updates
        plan_b_resp = client.post(
            f"/api/v1/guide/live-itineraries/{itinerary_id}/plan-b",
            headers=guide_headers,
            json={
                "stop_index": 0,
                "plan_b_destination_id": dest_ids[1],
                "reason": "Troi mua lon tai diem ngoai troi",
                "pickup_pin_lat": 16.0611,
                "pickup_pin_lng": 108.2278,
                "pickup_pin_label": "Cong chinh cho don xe doan",
                "meeting_time_text": "14:15 tap trung",
            },
        )
        assert plan_b_resp.status_code == 200, plan_b_resp.text
        assert plan_b_resp.json()["version"] == 2

        live_shared = client.get(f"/api/v1/guide/live-shared/{share_token}")
        assert live_shared.status_code == 200, live_shared.text
        live_data = live_shared.json()
        assert live_data["version"] == 2
        assert live_data["active_stops_json"][0]["destination_id"] == dest_ids[1]
        assert live_data["pickup_pin_label"] == "Cong chinh cho don xe doan"

        # Micro-tour inquiry (Non-OTA)
        inq_resp = client.post(
            "/api/v1/guide/micro-tour-inquiries",
            headers=traveler_headers,
            json={
                "guide_user_id": guide_id,
                "province_code": "48",
                "preferred_date": "2027-01-10",
                "group_size": 4,
                "message": "Muon thue HDV buoi chieu di cho Han.",
            },
        )
        assert inq_resp.status_code == 201, inq_resp.text
        assert inq_resp.json()["non_ota"] is True

        # Admin verifies 3 unique guide contributions (T034) -> Verified Local Guide badge active
        c1 = f"sprint4_contrib_{uuid.uuid4().hex[:8]}"
        v1 = client.post(
            f"/api/v1/guide/profile/{guide_id}/verify-contribution",
            headers=admin_headers,
            json={"contribution_id": c1},
        )
        assert v1.status_code == 200, v1.text
        assert v1.json()["already_counted"] is False
        v1_dup = client.post(
            f"/api/v1/guide/profile/{guide_id}/verify-contribution",
            headers=admin_headers,
            json={"contribution_id": c1},
        )
        assert v1_dup.status_code == 200 and v1_dup.json()["already_counted"] is True
        for idx in (2, 3):
            vr = client.post(
                f"/api/v1/guide/profile/{guide_id}/verify-contribution",
                headers=admin_headers,
                json={"contribution_id": f"sprint4_contrib_{idx}_{uuid.uuid4().hex[:8]}"},
            )
            assert vr.status_code == 200, vr.text
        verify_resp = vr
        assert verify_resp.json()["is_verified_local_guide"] is True
        assert verify_resp.json()["commission_tier"] == "VERIFIED_45"

        # 3. TC-APP-001: Affiliate Redirects (PLATFORM_DIRECT vs GUIDE_SHARED 45% vs SELF_CLICK)
        # Use distinct session fingerprints so T031 spam dedup (60s window) does not conflate separate scenarios.
        direct_redir = client.get(
            f"/api/v1/affiliate/redirect?partner_id={hotel_partner_id}&destination_id={dest_ids[0]}",
            headers={**traveler_headers, "X-Session-Fingerprint": f"s4-direct-{uuid.uuid4().hex}"},
            follow_redirects=False,
        )
        assert direct_redir.status_code == 307
        assert direct_redir.headers["X-TripMind-Attribution-Type"] == "PLATFORM_DIRECT"
        assert direct_redir.headers["X-TripMind-Guide-Share-Pct"] == "0"

        guide_redir = client.get(
            f"/api/v1/affiliate/redirect?partner_id={hotel_partner_id}&destination_id={dest_ids[0]}&itinerary_id={itinerary_id}",
            headers={**traveler_headers, "X-Session-Fingerprint": f"s4-guide-shared-{uuid.uuid4().hex}"},
            follow_redirects=False,
        )
        assert guide_redir.status_code == 307
        assert guide_redir.headers["X-TripMind-Attribution-Type"] == "GUIDE_SHARED"
        assert guide_redir.headers["X-TripMind-Guide-Share-Pct"] == "45"
        assert guide_redir.headers["X-TripMind-Self-Click"] == "false"

        # Guide self-click must be blocked from commission
        self_redir = client.get(
            f"/api/v1/affiliate/redirect?partner_id={hotel_partner_id}&destination_id={dest_ids[0]}&itinerary_id={itinerary_id}",
            headers={**guide_headers, "X-Session-Fingerprint": f"s4-self-{uuid.uuid4().hex}"},
            follow_redirects=False,
        )
        assert self_redir.status_code == 307
        assert self_redir.headers["X-TripMind-Self-Click"] == "true"
        assert self_redir.headers["X-TripMind-Guide-Share-Pct"] == "0"

        summary_resp = client.get("/api/v1/guide/commission-summary", headers=guide_headers)
        assert summary_resp.status_code == 200, summary_resp.text
        summary = summary_resp.json()
        assert summary["total_valid_clicks"] >= 1
        assert summary["total_blocked_self_clicks"] >= 1
        assert summary["estimated_click_commission_vnd"] > 0
        assert summary["payout_eligible"] is False
        assert summary["min_payout_vnd"] == 200_000

    # 4. Kafka microbatch -> Iceberg bronze.stream_affiliate_clicks -> dbt Gold Marts
    mb_res = consume_kafka_microbatch(
        settings,
        group_id=f"aff-test-{uuid.uuid4().hex[:6]}",
        max_records=200,
        poll_timeout_ms=4000,
        refresh_handler=lambda _eid: None,
    )
    assert mb_res["affiliate_ingested"] >= 3

    with psycopg.connect(settings.database_url) as conn:
        dbt_res = refresh_gold_analytics(conn, settings)
        assert dbt_res["dbt_status"] == "PASSED"

    catalog = get_iceberg_catalog(settings)
    attr_rows = read_table_rows(catalog, "gold.fct_affiliate_attribution_daily")
    assert len(attr_rows) >= 2
    assert any(r["attribution_type"] == "PLATFORM_DIRECT" and r["guide_share_vnd"] == 0 for r in attr_rows)
    assert any(r["attribution_type"] == "GUIDE_SHARED" and r["guide_share_vnd"] > 0 for r in attr_rows)
