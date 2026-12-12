"""Unit tests for APP-4 Trip Finance (M6 VND Budgets & M8 Zero-Sum Settlement)."""

from __future__ import annotations

import sys
import uuid
from contextlib import nullcontext
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
API_DIR = ROOT / "services" / "api"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(API_DIR) not in sys.path:
    sys.path.insert(0, str(API_DIR))

from app.core.errors import ProblemException
from app.main import create_app
from app.modules.finance.service import (
    compute_alert_status,
    compute_zero_sum_settlements,
    split_equal_vnd,
    summarize_budget,
    validate_custom_splits,
)
from auth_helpers import issue_test_token


def test_m6_alert_thresholds_and_summary() -> None:
    assert compute_alert_status(2_000_000, 1_599_999) == "OK"
    assert compute_alert_status(2_000_000, 1_600_000) == "WARNING_80_PERCENT"
    assert compute_alert_status(2_000_000, 1_700_000) == "WARNING_80_PERCENT"
    assert compute_alert_status(2_000_000, 2_000_000) == "BUDGET_EXCEEDED"
    assert compute_alert_status(2_000_000, 2_250_000) == "BUDGET_EXCEEDED"
    assert compute_alert_status(0, 0) == "OK"
    assert compute_alert_status(0, 10_000) == "BUDGET_EXCEEDED"

    summary = summarize_budget(
        limits_by_cat={"ACCOMMODATION": 3_000_000, "FOOD": 2_000_000, "ACTIVITY": 1_000_000, "TRANSPORT": 1_000_000},
        spent_by_cat={"ACCOMMODATION": 1_500_000, "FOOD": 1_700_000, "ACTIVITY": 1_100_000, "TRANSPORT": 200_000},
    )
    assert summary["currency"] == "VND"
    assert summary["total_limit_vnd"] == 7_000_000
    assert summary["total_spent_vnd"] == 4_500_000
    assert summary["total_remaining_vnd"] == 2_500_000
    by_cat = {c["category"]: c for c in summary["categories"]}
    assert by_cat["ACCOMMODATION"]["alert_status"] == "OK"
    assert by_cat["FOOD"]["alert_status"] == "WARNING_80_PERCENT"
    assert by_cat["ACTIVITY"]["alert_status"] == "BUDGET_EXCEEDED"
    assert by_cat["TRANSPORT"]["alert_status"] == "OK"


def test_m8_equal_split_remainder_and_custom_validation() -> None:
    members = ["m1", "m2", "m3"]
    splits = split_equal_vnd(100_000, members, payer_id="m2")
    assert sum(splits.values()) == 100_000
    assert splits == {"m2": 33_334, "m1": 33_333, "m3": 33_333}

    splits_4 = split_equal_vnd(1_000_003, ["a", "b", "c", "d"], payer_id="c")
    assert sum(splits_4.values()) == 1_000_003
    assert splits_4["c"] == 250_001
    assert splits_4["a"] == 250_001
    assert splits_4["b"] == 250_001
    assert splits_4["d"] == 250_000

    with pytest.raises(ProblemException) as exc_info:
        validate_custom_splits(500_000, {"m1": 200_000, "m2": 299_999})
    assert exc_info.value.error_code == "ZERO_SUM_SPLIT_MISMATCH"


def test_m8_zero_sum_settlement_tc_app_003_four_members_five_expenses() -> None:
    members = ["an", "binh", "chi", "dung"]
    expenses = [
        # 1. An pays 1_200_000 equally (300k each)
        {"payer_member_id": "an", "amount_vnd": 1_200_000, "splits": split_equal_vnd(1_200_000, members, "an")},
        # 2. Binh pays 800_003 equally (remainder -> Binh +3? No, 800003 % 4 = 3)
        {"payer_member_id": "binh", "amount_vnd": 800_003, "splits": split_equal_vnd(800_003, members, "binh")},
        # 3. Chi pays 450_000 custom
        {
            "payer_member_id": "chi",
            "amount_vnd": 450_000,
            "splits": validate_custom_splits(450_000, {"an": 150_000, "binh": 100_000, "chi": 100_000, "dung": 100_000}),
        },
        # 4. Dung pays 300_001 equally for 3 people (an, binh, dung)
        {
            "payer_member_id": "dung",
            "amount_vnd": 300_001,
            "splits": split_equal_vnd(300_001, ["an", "binh", "dung"], "dung"),
        },
        # 5. An pays 250_000 equally for 2 people (an, chi)
        {
            "payer_member_id": "an",
            "amount_vnd": 250_000,
            "splits": split_equal_vnd(250_000, ["an", "chi"], "an"),
        },
    ]

    balances, transfers = compute_zero_sum_settlements(members, expenses)
    assert sum(balances.values()) == 0
    assert len(transfers) <= len(members) - 1  # <= 3 transfers for 4 members
    assert all(isinstance(t["amount_vnd"], int) and t["amount_vnd"] > 0 for t in transfers)

    # Verify applying transfers settles every member balance to exact 0 VND
    settled = dict(balances)
    for t in transfers:
        settled[t["debtor_member_id"]] += t["amount_vnd"]
        settled[t["creditor_member_id"]] -= t["amount_vnd"]
    assert settled == {m: 0 for m in members}


def test_m8_paid_transfer_offsets_new_expense() -> None:
    members = ["an", "binh"]
    expenses = [
        {"payer_member_id": "an", "amount_vnd": 100, "splits": {"an": 50, "binh": 50}},
        {"payer_member_id": "an", "amount_vnd": 40, "splits": {"an": 20, "binh": 20}},
    ]
    paid = [{"debtor_member_id": "binh", "creditor_member_id": "an", "amount_vnd": 50}]

    balances, transfers = compute_zero_sum_settlements(members, expenses, settled_transfers=paid)

    assert balances == {"an": 20, "binh": -20}
    assert transfers == [{"debtor_member_id": "binh", "creditor_member_id": "an", "amount_vnd": 20}]


@pytest.mark.parametrize("share", [50.5, "50", True])
def test_m8_custom_share_requires_integer_vnd(share: object) -> None:
    with pytest.raises(ProblemException) as exc_info:
        validate_custom_splits(50, {"an": share})
    assert exc_info.value.error_code == "INVALID_SPLIT_AMOUNT"


def test_finance_api_rejects_float_vnd_and_enforces_trip_owner() -> None:
    class _FakeFinanceDB:
        def __init__(self, owner_id: str) -> None:
            self.owner_id = owner_id

        def connection(self):
            return nullcontext(self)

        def cursor(self):
            return nullcontext(self)

        def execute(self, query, params):
            self.row = self.fetch_one(query, params)

        def fetchone(self):
            return self.row

        def fetchall(self):
            return []

        def fetch_one(self, sql: str, params: tuple = ()):
            if "FROM demo_trips" in sql:
                return {
                    "id": params[0],
                    "owner_user_id": self.owner_id,
                    "title": "Da Nang Trip",
                    "start_date": "2026-12-20",
                    "end_date": "2026-12-22",
                    "transport_mode": "CAR",
                }
            return None

    owner_id = str(uuid.uuid4())
    other_id = str(uuid.uuid4())
    trip_id = str(uuid.uuid4())

    app = create_app()
    app.state.db = _FakeFinanceDB(owner_id)
    owner_token = issue_test_token(app, owner_id, "DEMO_USER")
    other_token = issue_test_token(app, other_id, "DEMO_USER")
    client = TestClient(app)

    budgets_url = f"/api/v1/finance/trips/{trip_id}/budgets"
    owner_headers = {"Authorization": f"Bearer {owner_token}"}
    bad_resp = client.put(
        budgets_url,
        headers=owner_headers,
        json={"budgets": [{"category": "FOOD", "limit_vnd": 1500000.5}]},
    )
    assert bad_resp.status_code == 400
    assert bad_resp.json()["error_code"] == "VALIDATION_ERROR"

    forbidden_resp = client.get(budgets_url, headers={"Authorization": f"Bearer {other_token}"})
    assert forbidden_resp.status_code == 403
    assert forbidden_resp.json()["error_code"] == "TRIP_ACCESS_DENIED"

    allowed_resp = client.get(budgets_url, headers=owner_headers)
    assert allowed_resp.status_code == 200
