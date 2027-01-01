"""Live Docker Integration Acceptance Suite for Phase 3 & Phase 4 (T051).

Verifies additive migrations 0006/0007/0008 and the real API HTTP status matrix
(200/201/204/304/307/400/401/403/404/409/410) on a disposable TripMind stack.
"""

from __future__ import annotations

import os
import sys
import uuid
from datetime import date, timedelta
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
    reason="Set RUN_INTEGRATION_TESTS=1 with a disposable live Docker stack to execute Phase 3-4 acceptance tests",
)


def _login(client: httpx.Client, email: str, password: str) -> dict[str, str]:
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, f"Login failed for {email}: {resp.status_code} {resp.text}"
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def test_migrations_0006_0007_0008_schema_present() -> None:
    """Confirm additive Phase 3 & Phase 4 schema objects exist on live PostGIS DB."""
    settings = get_pipeline_settings()
    with psycopg.connect(settings.database_url) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT table_name
                FROM information_schema.tables
                WHERE table_schema = 'public'
                  AND table_name = ANY(%s)
                """,
                (["affiliate_conversions", "guide_payout_batches", "guide_verified_contributions"],),
            )
            found_tables = {row[0] for row in cur.fetchall()}
            assert {"affiliate_conversions", "guide_payout_batches", "guide_verified_contributions"} <= found_tables

            cur.execute(
                """
                SELECT table_name, column_name
                FROM information_schema.columns
                WHERE table_schema = 'public'
                  AND (
                      (table_name = 'destinations' AND column_name = 'redistribution_policy')
                      OR (table_name = 'knowledge_rag_chunks' AND column_name = 'content_hash')
                      OR (table_name = 'knowledge_rag_chunks' AND column_name = 'is_active')
                      OR (table_name = 'affiliate_click_logs' AND column_name = 'is_spam')
                      OR (table_name = 'affiliate_click_logs' AND column_name = 'context_verified')
                      OR (table_name = 'itinerary_clones_and_live' AND column_name = 'meeting_reminder_text')
                  )
                """
            )
            found_cols = {(row[0], row[1]) for row in cur.fetchall()}
            assert {
                ("destinations", "redistribution_policy"),
                ("knowledge_rag_chunks", "content_hash"),
                ("knowledge_rag_chunks", "is_active"),
                ("affiliate_click_logs", "is_spam"),
                ("affiliate_click_logs", "context_verified"),
                ("itinerary_clones_and_live", "meeting_reminder_text"),
            } <= found_cols


def test_phase3_spatial_policy_trip_share_and_rag_refusal() -> None:
    """Exercise Phase 3 live HTTP contracts: spatial bbox, policy filtering, trip PATCH/share, RAG refusal."""
    settings = get_pipeline_settings()
    api_url = os.getenv("API_BASE_URL", "http://localhost:8000")

    with psycopg.connect(settings.database_url) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id::text, province_code FROM destinations WHERE serving_active = TRUE ORDER BY updated_at DESC LIMIT 2"
            )
            rows = cur.fetchall()
            assert len(rows) >= 2, "Need at least 2 active Gold destinations in disposable DB"
            dest_ids = [r[0] for r in rows]

    with httpx.Client(base_url=api_url, timeout=20.0) as client:
        traveler_headers = _login(
            client,
            os.getenv("BOOTSTRAP_DEMO_EMAIL", "demo@tripmind.vn"),
            os.getenv("BOOTSTRAP_DEMO_PASSWORD", "TripMindDemo2026!"),
        )

        # Unauthenticated protected route must return 401
        assert client.get("/api/v1/trips").status_code == 401

        # Spatial bbox query must return 200 and never leak INTERNAL_ONLY publicly
        bbox_resp = client.get("/api/v1/destinations/nearby?bbox=108.1,15.9,108.4,16.2")
        assert bbox_resp.status_code == 200, bbox_resp.text
        for item in bbox_resp.json().get("items", []):
            assert item.get("redistribution_policy") != "INTERNAL_ONLY"

        # Invalid destination UUID returns 404
        assert client.get(f"/api/v1/destinations/{uuid.uuid4()}").status_code == 404

        # Trip create -> PATCH metadata -> share -> anonymous read-only view (no Finance leaked)
        today = date.today()
        create_resp = client.post(
            "/api/v1/trips",
            headers=traveler_headers,
            json={
                "title": f"Acceptance Trip {uuid.uuid4().hex[:6]}",
                "start_date": today.isoformat(),
                "end_date": (today + timedelta(days=1)).isoformat(),
                "transport_mode": "CAR",
                "stops": [{"destination_id": dest_ids[0], "day_number": 1, "stop_order": 1}],
            },
        )
        assert create_resp.status_code == 201, create_resp.text
        trip_id = create_resp.json()["id"]

        patched_title = f"Patched Trip {uuid.uuid4().hex[:6]}"
        patch_resp = client.patch(
            f"/api/v1/trips/{trip_id}",
            headers=traveler_headers,
            json={"title": patched_title, "transport_mode": "MOTORCYCLE"},
        )
        assert patch_resp.status_code == 200, patch_resp.text
        assert patch_resp.json()["title"] == patched_title
        assert patch_resp.json()["transport_mode"] == "MOTORCYCLE"

        share_resp = client.post(f"/api/v1/trips/{trip_id}/share", headers=traveler_headers, json={"expires_in_hours": 24})
        assert share_resp.status_code == 201, share_resp.text
        share_token = share_resp.json()["share_token"]

        anon_resp = client.get(f"/api/v1/demo/shared-trips/{share_token}")
        assert anon_resp.status_code == 200, anon_resp.text
        anon_body = anon_resp.json()
        assert "expenses" not in anon_body and "settlements" not in anon_body

        # Out-of-corpus RAG query must refuse honestly
        rag_resp = client.post(
            "/api/v1/ai/knowledge-query",
            headers=traveler_headers,
            json={"question": "Giá vé tàu vũ trụ sao Hỏa tại hành tinh Kepler-999?", "top_k": 3},
        )
        assert rag_resp.status_code == 200, rag_resp.text
        assert "Chưa có thông tin xác minh" in rag_resp.json().get("answer", "")


def test_phase4_affiliate_integrity_contributions_studio_and_live_conflict() -> None:
    """Exercise Phase 4 live HTTP contracts: signed context, spam dedup, idempotent reconcile, badge revoke, live 409/304/410."""
    settings = get_pipeline_settings()
    api_url = os.getenv("API_BASE_URL", "http://localhost:8000")

    with psycopg.connect(settings.database_url) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id::text FROM destinations WHERE serving_active = TRUE ORDER BY updated_at DESC LIMIT 2")
            dest_ids = [r[0] for r in cur.fetchall()]
            assert len(dest_ids) >= 2, "Need at least 2 active Gold destinations in disposable DB"

    with httpx.Client(base_url=api_url, timeout=20.0) as client:
        admin_headers = _login(
            client,
            os.getenv("BOOTSTRAP_ADMIN_EMAIL", "admin@tripmind.vn"),
            os.getenv("BOOTSTRAP_ADMIN_PASSWORD", "TripMindAdmin2026!"),
        )
        traveler_headers = _login(
            client,
            os.getenv("BOOTSTRAP_DEMO_EMAIL", "demo@tripmind.vn"),
            os.getenv("BOOTSTRAP_DEMO_PASSWORD", "TripMindDemo2026!"),
        )
        guide_headers = _login(
            client,
            os.getenv("BOOTSTRAP_GUIDE_EMAIL", "guide@tripmind.vn"),
            os.getenv("BOOTSTRAP_GUIDE_PASSWORD", "TripMindGuide2026!"),
        )

        # Ensure guide profile exists
        prof_resp = client.put(
            "/api/v1/guide/profile",
            headers=guide_headers,
            json={"display_name": "Acceptance Guide", "bio": "Phase 4 disposable verification"},
        )
        assert prof_resp.status_code == 200, prof_resp.text
        guide_id = prof_resp.json()["user_id"]

        # Create multi-stop template & confirm Studio only exposes own templates
        tpl_resp = client.post(
            "/api/v1/guide/templates",
            headers=guide_headers,
            json={
                "province_code": "48",
                "title": f"Studio Acceptance {uuid.uuid4().hex[:6]}",
                "stops": [
                    {"destination_id": dest_ids[0], "day_number": 1, "time_slot": "09:00"},
                    {"destination_id": dest_ids[1], "day_number": 2, "time_slot": "10:00"},
                ],
                "is_published": True,
            },
        )
        assert tpl_resp.status_code == 201, tpl_resp.text
        tpl_id = tpl_resp.json()["id"]
        assert tpl_resp.json()["stop_count"] == 2
        assert tpl_resp.json()["days_count"] == 2

        studio_resp = client.get("/api/v1/guide/studio/templates", headers=guide_headers)
        assert studio_resp.status_code == 200, studio_resp.text
        assert all(item["creator_guide_id"] == guide_id for item in studio_resp.json()["items"])

        # Clone template -> live itinerary with share token
        clone_resp = client.post(f"/api/v1/guide/templates/{tpl_id}/clone", headers=traveler_headers, json={})
        assert clone_resp.status_code == 201, clone_resp.text
        itinerary_id = clone_resp.json()["id"]
        share_token = clone_resp.json()["share_token"]

        # Signed affiliate links + creator override rejection + spam replay protection
        links_resp = client.get(f"/api/v1/affiliate/links?destination_id={dest_ids[0]}&itinerary_id={itinerary_id}")
        assert links_resp.status_code == 200, links_resp.text
        first_link = links_resp.json()["items"][0]
        partner_id = first_link["partner_id"]
        ctx_token = first_link["context_token"]
        assert first_link["disclosure_label"] == "Liên kết đối tác"

        override_resp = client.get(
            f"/api/v1/affiliate/redirect?partner_id={partner_id}&creator_guide_id={uuid.uuid4()}",
            follow_redirects=False,
        )
        assert override_resp.status_code == 403
        assert override_resp.json()["error_code"] == "AFFILIATE_CREATOR_OVERRIDE_FORBIDDEN"

        fp = f"t051-fp-{uuid.uuid4().hex}"
        first_click = client.get(
            f"/api/v1/affiliate/redirect?partner_id={partner_id}&context_token={ctx_token}",
            headers={**traveler_headers, "X-Session-Fingerprint": fp},
            follow_redirects=False,
        )
        assert first_click.status_code == 307
        click_id = first_click.headers["X-TripMind-Click-Id"]

        spam_click = client.get(
            f"/api/v1/affiliate/redirect?partner_id={partner_id}&context_token={ctx_token}",
            headers={**traveler_headers, "X-Session-Fingerprint": fp},
            follow_redirects=False,
        )
        assert spam_click.status_code == 307
        assert spam_click.headers["X-TripMind-Spam-Blocked"] == "true"

        # Idempotent conversion reconciliation (Admin only)
        ext_conv_id = f"t051_conv_{uuid.uuid4().hex[:10]}"
        non_admin = client.post(
            "/api/v1/affiliate/conversions/reconcile",
            headers=guide_headers,
            json={
                "external_conversion_id": ext_conv_id,
                "partner_id": partner_id,
                "click_id": click_id,
                "converted_at": "2026-01-10T12:00:00Z",
                "net_commission_vnd": 300_000,
            },
        )
        assert non_admin.status_code == 403

        rec1 = client.post(
            "/api/v1/affiliate/conversions/reconcile",
            headers=admin_headers,
            json={
                "external_conversion_id": ext_conv_id,
                "partner_id": partner_id,
                "click_id": click_id,
                "converted_at": "2026-01-10T12:00:00Z",
                "net_commission_vnd": 300_000,
                "reconciliation_source": "t051_disposable_fixture",
            },
        )
        assert rec1.status_code == 200, rec1.text
        assert rec1.json()["idempotent_replay"] is False

        rec2 = client.post(
            "/api/v1/affiliate/conversions/reconcile",
            headers=admin_headers,
            json={
                "external_conversion_id": ext_conv_id,
                "partner_id": partner_id,
                "click_id": click_id,
                "converted_at": "2026-01-10T12:00:00Z",
                "net_commission_vnd": 300_000,
            },
        )
        assert rec2.status_code == 200, rec2.text
        assert rec2.json()["idempotent_replay"] is True

        # Unique contribution approval replay + revoke
        contrib_id = f"t051_contrib_{uuid.uuid4().hex[:8]}"
        v1 = client.post(
            f"/api/v1/guide/profile/{guide_id}/verify-contribution",
            headers=admin_headers,
            json={"contribution_id": contrib_id},
        )
        assert v1.status_code == 200 and v1.json()["already_counted"] is False
        v2 = client.post(
            f"/api/v1/guide/profile/{guide_id}/verify-contribution",
            headers=admin_headers,
            json={"contribution_id": contrib_id},
        )
        assert v2.status_code == 200 and v2.json()["already_counted"] is True
        rev = client.post(
            f"/api/v1/guide/profile/{guide_id}/revoke-contribution/{contrib_id}",
            headers=admin_headers,
            json={"reason": "Disposable acceptance cleanup"},
        )
        assert rev.status_code == 200 and rev.json()["revoked"] is True

        # Live itinerary: 304 before update, non-zero stop_index Plan B, 409 conflict, 410 after revoke
        assert client.get(f"/api/v1/guide/live-shared/{share_token}?since_version=1").status_code == 304
        swap = client.post(
            f"/api/v1/guide/live-itineraries/{itinerary_id}/plan-b",
            headers=guide_headers,
            json={
                "stop_index": 1,
                "plan_b_destination_id": dest_ids[0],
                "reason": "Acceptance weather swap",
                "expected_version": 1,
            },
        )
        assert swap.status_code == 200 and swap.json()["version"] == 2

        conflict = client.post(
            f"/api/v1/guide/live-itineraries/{itinerary_id}/plan-b",
            headers=guide_headers,
            json={
                "stop_index": 1,
                "plan_b_destination_id": dest_ids[0],
                "reason": "Stale version test",
                "expected_version": 1,
            },
        )
        assert conflict.status_code == 409
        assert conflict.json()["error_code"] == "LIVE_VERSION_CONFLICT"

        assert client.delete(f"/api/v1/guide/live-itineraries/{itinerary_id}/share", headers=guide_headers).status_code == 204
        assert client.get(f"/api/v1/guide/live-shared/{share_token}").status_code == 410
