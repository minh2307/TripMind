"""Live Docker Integration Test for APP-4 Trip Finance (TC-APP-003: M6 & M8 Zero-Sum)."""

from __future__ import annotations

import os
import sys
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from time import monotonic, sleep

import httpx
import psycopg
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg.conninfo import make_conninfo

ROOT = Path(__file__).resolve().parents[2]
API_DIR = ROOT / "services" / "api"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(API_DIR) not in sys.path:
    sys.path.insert(0, str(API_DIR))

from app.core.errors import register_exception_handlers
from app.core.security import AuthContext, get_current_user
from app.db.postgres import PostgresStore
from app.modules.finance.router import router as finance_router
from app.modules.trips.router import router as trips_router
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


@pytest.fixture
def finance_api():
    dsn = os.getenv("FINANCE_TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("Set FINANCE_TEST_DATABASE_URL to a dedicated database with the PostGIS schema applied")

    app_name = f"finance_test_{uuid.uuid4().hex}"
    store = PostgresStore(make_conninfo(dsn, application_name=app_name))
    store.open()
    try:
        owner = store.execute_returning("INSERT INTO users (display_name) VALUES ('Finance test') RETURNING id::text")
        app = FastAPI()
        register_exception_handlers(app)
        app.include_router(finance_router)
        app.include_router(trips_router)
        app.state.db = store
        app.dependency_overrides[get_current_user] = lambda: AuthContext("USER", owner["id"], "DEMO_USER")
        with TestClient(app, raise_server_exceptions=False) as client:
            trip = client.post(
                "/api/v1/finance/trips",
                json={"title": "Finance transaction test", "start_date": "2026-12-20", "end_date": "2026-12-22"},
            )
            assert trip.status_code == 201, trip.text
            yield client, f"/api/v1/finance/trips/{trip.json()['id']}", dsn, app_name
    finally:
        store.close()


def _create_two_members(client, trip):
    member_ids = []
    for name in ("An", "Binh"):
        response = client.post(f"{trip}/members", json={"display_name": name})
        assert response.status_code == 201, response.text
        member_ids.append(response.json()["id"])
    return member_ids


def test_paid_settlement_survives_new_expense_and_replay(finance_api) -> None:
    client, trip, _, _ = finance_api
    an, binh = _create_two_members(client, trip)
    expense = {"payer_member_id": an, "title": "Dinner", "amount_vnd": 100}
    created = client.post(f"{trip}/group-expenses", json=expense)
    assert created.status_code == 201, created.text
    original = created.json()["settlements"][0]
    settlement_url = f"{trip}/settlements/{original['id']}"

    paid = client.patch(settlement_url, json={"is_settled": True})
    assert paid.status_code == 200, paid.text
    assert paid.json()["settled_at"] is not None
    paid_summary = client.get(f"{trip}/settlements")
    assert paid_summary.status_code == 200, paid_summary.text
    assert all(row["net_balance_vnd"] == 0 for row in paid_summary.json()["member_balances"])
    new_expense = client.post(f"{trip}/group-expenses", json={**expense, "amount_vnd": 40})
    assert new_expense.status_code == 201, new_expense.text

    response = client.get(f"{trip}/settlements")
    assert response.status_code == 200, response.text
    summary = response.json()
    assert {row["member_id"]: row["net_balance_vnd"] for row in summary["member_balances"]} == {an: 20, binh: -20}
    assert summary["zero_sum_balance_vnd"] == 0
    assert [(row["amount_vnd"], row["is_settled"]) for row in summary["settlements"]] == [(50, True), (20, False)]
    assert summary["transfer_count"] == 2
    assert summary["open_transfer_count"] == 1

    replay = client.patch(settlement_url, json={"is_settled": True})
    assert replay.status_code == 200, replay.text
    assert replay.json() == paid.json()

    reopened = client.patch(settlement_url, json={"is_settled": False})
    assert reopened.status_code == 200, reopened.text
    reopened_transfer = reopened.json()
    assert reopened_transfer["id"] == original["id"]
    assert reopened_transfer["amount_vnd"] == 70
    assert reopened_transfer["is_settled"] is False
    assert reopened_transfer["settled_at"] is None
    replay = client.patch(settlement_url, json={"is_settled": False})
    assert replay.status_code == 200, replay.text
    assert replay.json() == reopened_transfer

    response = client.get(f"{trip}/settlements")
    assert response.status_code == 200, response.text
    assert [(row["id"], row["amount_vnd"], row["is_settled"]) for row in response.json()["settlements"]] == [
        (original["id"], 70, False),
    ]


def test_reopen_reports_supersession_when_no_transfer_remains(finance_api) -> None:
    client, trip, _, _ = finance_api
    an, binh = _create_two_members(client, trip)
    expense = {"title": "Dinner", "amount_vnd": 100}
    created = client.post(f"{trip}/group-expenses", json={**expense, "payer_member_id": an})
    assert created.status_code == 201, created.text
    settlement_id = created.json()["settlements"][0]["id"]
    settlement_url = f"{trip}/settlements/{settlement_id}"
    paid = client.patch(settlement_url, json={"is_settled": True})
    assert paid.status_code == 200, paid.text
    opposite_expense = client.post(f"{trip}/group-expenses", json={**expense, "payer_member_id": binh})
    assert opposite_expense.status_code == 201, opposite_expense.text

    reopened = client.patch(settlement_url, json={"is_settled": False})
    assert reopened.status_code == 200, reopened.text
    assert reopened.json() == {
        "trip_id": paid.json()["trip_id"],
        "superseded_settlement_id": settlement_id,
    }
    summary = client.get(f"{trip}/settlements")
    assert summary.status_code == 200, summary.text
    assert summary.json()["settlements"] == []
    assert summary.json()["open_transfer_count"] == 0


def test_trip_with_group_expenses_can_be_deleted(finance_api) -> None:
    # Needs a schema created from sql/postgis: pg_restore reorders the cascades and hides the failure.
    client, trip, dsn, _ = finance_api
    an, _binh = _create_two_members(client, trip)
    expense = client.post(
        f"{trip}/group-expenses",
        json={"payer_member_id": an, "title": "Hotel", "amount_vnd": 100_000, "split_mode": "EQUAL"},
    )
    assert expense.status_code == 201, expense.text
    trip_id = trip.rsplit("/", 1)[-1]
    deleted = client.delete(f"/api/v1/trips/{trip_id}")
    assert deleted.status_code == 204, deleted.text
    with psycopg.connect(dsn) as conn:
        for table in ("trip_group_members", "trip_group_expenses", "trip_settlements"):
            assert conn.execute(
                sql.SQL("SELECT count(*) FROM {} WHERE trip_id = %s").format(sql.Identifier(table)), (trip_id,)
            ).fetchone()[0] == 0


def _run_parallel_writes(dsn, app_name, table, first, second):
    # Block writes after their aggregate SELECT, or at the trip lock if serialization is working.
    with ThreadPoolExecutor(max_workers=2) as threads:
        with psycopg.connect(dsn) as blocker, psycopg.connect(dsn, autocommit=True) as observer:
            blocker.execute(sql.SQL("LOCK TABLE {} IN SHARE MODE").format(sql.Identifier(table)))
            first_future = threads.submit(first)
            second_future = threads.submit(second)
            deadline = monotonic() + 5
            while monotonic() < deadline:
                blocked = observer.execute(
                    """
                    SELECT count(*) FROM pg_stat_activity
                    WHERE application_name = %s AND cardinality(pg_blocking_pids(pid)) > 0
                    """,
                    (app_name,),
                ).fetchone()[0]
                if blocked == 2:
                    break
                sleep(0.01)
            assert blocked == 2, "Both requests must reach a PostgreSQL lock before releasing the gate"
        return first_future.result(timeout=10), second_future.result(timeout=10)


@pytest.mark.parametrize("has_budget", [False, True])
def test_concurrent_budget_items_preserve_total_and_status(finance_api, has_budget) -> None:
    client, trip, dsn, app_name = finance_api
    if has_budget:
        budget = client.put(f"{trip}/budgets", json={"budgets": [{"category": "FOOD", "limit_vnd": 200}]})
        assert budget.status_code == 200, budget.text

    def add_item(amount):
        return client.post(f"{trip}/budget-items", json={"category": "FOOD", "title": "Meal", "amount_vnd": amount})

    results = _run_parallel_writes(dsn, app_name, "trip_budgets", lambda: add_item(70), lambda: add_item(100))
    assert [resp.status_code for resp in results] == [201, 201], [resp.text for resp in results]
    response = client.get(f"{trip}/budgets")
    assert response.status_code == 200, response.text
    summary = response.json()
    food = next(category for category in summary["categories"] if category["category"] == "FOOD")
    assert food["spent_vnd"] == 170
    assert food["alert_status"] == ("WARNING_80_PERCENT" if has_budget else "BUDGET_EXCEEDED")
    assert sorted(row["amount_vnd"] for row in summary["items"]) == [70, 100]


def test_concurrent_group_expenses_leave_one_open_settlement(finance_api) -> None:
    client, trip, dsn, app_name = finance_api
    an, binh = _create_two_members(client, trip)

    def add_expense(amount):
        return client.post(
            f"{trip}/group-expenses", json={"payer_member_id": an, "title": "Meal", "amount_vnd": amount}
        )

    results = _run_parallel_writes(dsn, app_name, "trip_settlements", lambda: add_expense(100), lambda: add_expense(40))
    assert [resp.status_code for resp in results] == [201, 201], [resp.text for resp in results]
    response = client.get(f"{trip}/settlements")
    assert response.status_code == 200, response.text
    summary = response.json()
    assert len(summary["expenses"]) == 2
    assert [(row["debtor_member_id"], row["creditor_member_id"], row["amount_vnd"], row["is_settled"])
            for row in summary["settlements"]] == [(binh, an, 70, False)]


def test_budget_aggregate_failure_rolls_back_new_item(finance_api) -> None:
    client, trip, _, _ = finance_api
    maximum_bigint = (1 << 63) - 1
    item = {"category": "FOOD", "title": "Meal", "amount_vnd": maximum_bigint}
    original = client.post(f"{trip}/budget-items", json=item)
    assert original.status_code == 201, original.text
    overflow = client.post(f"{trip}/budget-items", json={**item, "amount_vnd": 1})
    assert overflow.status_code == 500, overflow.text
    response = client.get(f"{trip}/budgets")
    assert response.status_code == 200, response.text
    assert response.json()["total_spent_vnd"] == maximum_bigint
    assert [row["id"] for row in response.json()["items"]] == [original.json()["item"]["id"]]


def test_settlement_failure_rolls_back_group_expense_and_split(finance_api) -> None:
    client, trip, dsn, _ = finance_api
    an, binh = _create_two_members(client, trip)

    def add_custom_expense(amount):
        return client.post(f"{trip}/group-expenses", json={
            "payer_member_id": an,
            "title": "Meal",
            "amount_vnd": amount,
            "split_mode": "CUSTOM",
            "custom_splits": [{"member_id": binh, "amount_vnd": amount}],
        })

    maximum_bigint = (1 << 63) - 1
    original = add_custom_expense(maximum_bigint)
    assert original.status_code == 201, original.text
    overflow = add_custom_expense(1)
    assert overflow.status_code == 500, overflow.text

    response = client.get(f"{trip}/settlements")
    assert response.status_code == 200, response.text
    summary = response.json()
    assert [row["id"] for row in summary["expenses"]] == [original.json()["expense"]["id"]]
    assert [row["id"] for row in summary["settlements"]] == [original.json()["settlements"][0]["id"]]
    with psycopg.connect(dsn) as conn:
        splits = conn.execute(
            """
            SELECT s.member_id::text, s.amount_vnd
            FROM trip_expense_splits s JOIN trip_group_expenses e ON e.id = s.expense_id
            WHERE e.trip_id = %s::uuid
            """,
            (trip.rsplit("/", 1)[1],),
        ).fetchall()
    assert splits == [(binh, maximum_bigint)]
