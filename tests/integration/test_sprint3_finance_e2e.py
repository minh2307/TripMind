"""Live Docker Integration Test for APP-4 Trip Finance (TC-APP-003: M6 & M8 Zero-Sum)."""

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
    reason="Set RUN_INTEGRATION_TESTS=1 with live Docker stack to execute E2E finance tests",
)


def test_tc_app_003_m6_budget_alerts_and_m8_zero_sum_settlement() -> None:
    settings = get_pipeline_settings()
    api_url = os.getenv("API_BASE_URL", "http://localhost:8000")

    # Apply finance DDL idempotently to ensure live Postgres has M6/M8 tables
    ddl = (ROOT / "sql" / "postgis" / "04_finance_m6_m8_schema.sql").read_text(encoding="utf-8")
    with psycopg.connect(settings.database_url) as conn:
        with conn.cursor() as cur:
            cur.execute(ddl)
            conn.commit()
            cur.execute("SELECT id::text FROM destinations LIMIT 1")
            dest_row = cur.fetchone()
            sample_dest_id = dest_row[0] if dest_row else None

    with httpx.Client(base_url=api_url, timeout=15.0) as client:
        login = client.post(
            "/api/v1/auth/login",
            json={"email": "demo@tripmind.vn", "password": os.getenv("BOOTSTRAP_DEMO_PASSWORD", "TripMindDemo2026!")},
        )
        assert login.status_code == 200, login.text
        headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

        # 1. Create trip context
        trip_resp = client.post(
            "/api/v1/finance/trips",
            headers=headers,
            json={
                "title": f"TC-APP-003 Hoi An {uuid.uuid4().hex[:6]}",
                "start_date": "2026-12-20",
                "end_date": "2026-12-22",
                "transport_mode": "CAR",
            },
        )
        assert trip_resp.status_code == 201, trip_resp.text
        trip_id = trip_resp.json()["id"]

        # 2. M6: Set 4 VND category budgets (FR-FIN-001)
        put_budget = client.put(
            f"/api/v1/finance/trips/{trip_id}/budgets",
            headers=headers,
            json={
                "budgets": [
                    {"category": "ACCOMMODATION", "limit_vnd": 3_000_000},
                    {"category": "FOOD", "limit_vnd": 2_000_000},
                    {"category": "ACTIVITY", "limit_vnd": 500_000},
                    {"category": "TRANSPORT", "limit_vnd": 1_000_000},
                ]
            },
        )
        assert put_budget.status_code == 200, put_budget.text

        # Add 1,700,000 VND in FOOD -> 85% -> WARNING_80_PERCENT
        food_item = client.post(
            f"/api/v1/finance/trips/{trip_id}/budget-items",
            headers=headers,
            json={"category": "FOOD", "title": "Cao lau & Com ga", "amount_vnd": 1_700_000},
        )
        assert food_item.status_code == 201, food_item.text
        assert food_item.json()["category_budget"]["alert_status"] == "WARNING_80_PERCENT"

        # Add 550,000 VND in ACTIVITY (with Gold destination ref if seeded) -> 110% -> BUDGET_EXCEEDED
        act_payload = {"category": "ACTIVITY", "title": "Ve tham quan pho co", "amount_vnd": 550_000}
        if sample_dest_id:
            act_payload["destination_id"] = sample_dest_id
        act_item = client.post(
            f"/api/v1/finance/trips/{trip_id}/budget-items",
            headers=headers,
            json=act_payload,
        )
        assert act_item.status_code == 201, act_item.text
        assert act_item.json()["category_budget"]["alert_status"] == "BUDGET_EXCEEDED"

        # Verify reference prices endpoint returns 200
        ref_prices = client.get("/api/v1/finance/reference-prices", headers=headers)
        assert ref_prices.status_code == 200

        # 3. M8: Add 4 group members & 5 cross-paid expenses (TC-APP-003)
        member_ids = []
        for name in ("An", "Binh", "Chi", "Dung"):
            m_resp = client.post(
                f"/api/v1/finance/trips/{trip_id}/members",
                headers=headers,
                json={"display_name": name},
            )
            assert m_resp.status_code == 201, m_resp.text
            member_ids.append(m_resp.json()["id"])

        m_an, m_binh, m_chi, m_dung = member_ids
        cross_expenses = [
            {"payer_member_id": m_an, "title": "Khach san", "amount_vnd": 2_400_000, "split_mode": "EQUAL"},
            {"payer_member_id": m_binh, "title": "Bua toi le", "amount_vnd": 800_003, "split_mode": "EQUAL"},
            {
                "payer_member_id": m_chi,
                "title": "Ve khu vui choi",
                "amount_vnd": 600_000,
                "split_mode": "CUSTOM",
                "custom_splits": [
                    {"member_id": m_an, "amount_vnd": 200_000},
                    {"member_id": m_binh, "amount_vnd": 150_000},
                    {"member_id": m_chi, "amount_vnd": 150_000},
                    {"member_id": m_dung, "amount_vnd": 100_000},
                ],
            },
            {
                "payer_member_id": m_dung,
                "title": "Thue xe may",
                "amount_vnd": 300_001,
                "split_mode": "EQUAL",
                "participant_member_ids": [m_an, m_binh, m_dung],
            },
            {
                "payer_member_id": m_an,
                "title": "Ca phe",
                "amount_vnd": 120_000,
                "split_mode": "EQUAL",
                "participant_member_ids": [m_an, m_chi],
            },
        ]

        for exp in cross_expenses:
            e_resp = client.post(
                f"/api/v1/finance/trips/{trip_id}/group-expenses",
                headers=headers,
                json=exp,
            )
            assert e_resp.status_code == 201, e_resp.text
            assert e_resp.json()["zero_sum_balance_check"] == 0

        settlements_resp = client.get(f"/api/v1/finance/trips/{trip_id}/settlements", headers=headers)
        assert settlements_resp.status_code == 200, settlements_resp.text
        data = settlements_resp.json()
        assert data["zero_sum_balance_vnd"] == 0
        assert data["transfer_count"] <= 3
        assert len(data["settlements"]) == data["transfer_count"]

        # Verify settlements mathematically cancel out all member balances
        net_by_member = {m["member_id"]: m["net_balance_vnd"] for m in data["member_balances"]}
        assert sum(net_by_member.values()) == 0
        for s in data["settlements"]:
            net_by_member[s["debtor_member_id"]] += s["amount_vnd"]
            net_by_member[s["creditor_member_id"]] -= s["amount_vnd"]
        assert all(v == 0 for v in net_by_member.values())

        # Mark first settlement as settled (Non-OTA status tracking)
        if data["settlements"]:
            first_id = data["settlements"][0]["id"]
            patch_resp = client.patch(
                f"/api/v1/finance/trips/{trip_id}/settlements/{first_id}",
                headers=headers,
                json={"is_settled": True},
            )
            assert patch_resp.status_code == 200, patch_resp.text
            assert patch_resp.json()["is_settled"] is True
