"""Pure domain services for M6 Trip Budget (VND) and M8 Zero-Sum Group Settlement."""

from __future__ import annotations

from typing import Any

from app.core.errors import ProblemException

BUDGET_CATEGORIES: tuple[str, ...] = ("ACCOMMODATION", "FOOD", "ACTIVITY", "TRANSPORT")


def compute_alert_status(limit_vnd: int, spent_vnd: int) -> str:
    """Determine exact integer-VND budget threshold status (OK, WARNING_80_PERCENT, BUDGET_EXCEEDED)."""
    if limit_vnd < 0 or spent_vnd < 0:
        raise ValueError("Budget limit and spent amounts must be non-negative integers.")
    if limit_vnd == 0:
        return "BUDGET_EXCEEDED" if spent_vnd > 0 else "OK"
    if spent_vnd >= limit_vnd:
        return "BUDGET_EXCEEDED"
    if spent_vnd * 100 >= limit_vnd * 80:
        return "WARNING_80_PERCENT"
    return "OK"


def summarize_budget(
    limits_by_cat: dict[str, int],
    spent_by_cat: dict[str, int],
) -> dict[str, Any]:
    """Build per-category and overall VND budget summary with 80%/100% alert flags."""
    categories: list[dict[str, Any]] = []
    total_limit = 0
    total_spent = 0

    for cat in BUDGET_CATEGORIES:
        limit_vnd = int(limits_by_cat.get(cat, 0))
        spent_vnd = int(spent_by_cat.get(cat, 0))
        total_limit += limit_vnd
        total_spent += spent_vnd
        utilization_pct = round((spent_vnd * 100.0) / limit_vnd, 2) if limit_vnd > 0 else (100.0 if spent_vnd > 0 else 0.0)
        categories.append(
            {
                "category": cat,
                "limit_vnd": limit_vnd,
                "spent_vnd": spent_vnd,
                "remaining_vnd": limit_vnd - spent_vnd,
                "utilization_pct": utilization_pct,
                "alert_status": compute_alert_status(limit_vnd, spent_vnd),
            }
        )

    overall_pct = round((total_spent * 100.0) / total_limit, 2) if total_limit > 0 else (100.0 if total_spent > 0 else 0.0)
    return {
        "currency": "VND",
        "categories": categories,
        "total_limit_vnd": total_limit,
        "total_spent_vnd": total_spent,
        "total_remaining_vnd": total_limit - total_spent,
        "overall_utilization_pct": overall_pct,
        "overall_alert_status": compute_alert_status(total_limit, total_spent),
    }


def split_equal_vnd(
    amount_vnd: int,
    participant_ids: list[str],
    payer_id: str,
) -> dict[str, int]:
    """Split integer VND equally, assigning remainder units deterministically starting with payer (RSK-015)."""
    if type(amount_vnd) is not int or amount_vnd <= 0:
        raise ProblemException(
            status=400,
            title="Invalid Expense Amount",
            error_code="INVALID_EXPENSE_AMOUNT",
            detail="Expense amount_vnd must be a positive integer.",
        )

    unique_ids: list[str] = []
    seen: set[str] = set()
    for mid in participant_ids:
        if mid not in seen:
            seen.add(mid)
            unique_ids.append(mid)

    if not unique_ids:
        raise ProblemException(
            status=400,
            title="Missing Participants",
            error_code="MISSING_PARTICIPANTS",
            detail="At least one group member is required to split an expense.",
        )

    n = len(unique_ids)
    base, remainder = divmod(amount_vnd, n)

    ordered = ([payer_id] if payer_id in seen else []) + [mid for mid in unique_ids if mid != payer_id]
    splits = {mid: base + (1 if idx < remainder else 0) for idx, mid in enumerate(ordered)}
    assert sum(splits.values()) == amount_vnd
    return splits


def validate_custom_splits(
    amount_vnd: int,
    splits: dict[str, int],
) -> dict[str, int]:
    """Validate custom VND splits sum to exactly 100% of expense amount_vnd."""
    if type(amount_vnd) is not int or amount_vnd <= 0:
        raise ProblemException(
            status=400,
            title="Invalid Expense Amount",
            error_code="INVALID_EXPENSE_AMOUNT",
            detail="Expense amount_vnd must be a positive integer.",
        )
    if not splits:
        raise ProblemException(
            status=400,
            title="Missing Expense Splits",
            error_code="MISSING_EXPENSE_SPLITS",
            detail="Custom split mode requires at least one member split.",
        )

    for mid, share in splits.items():
        if type(share) is not int:
            raise ProblemException(
                status=400,
                title="Invalid Split Amount",
                error_code="INVALID_SPLIT_AMOUNT",
                detail=f"Split amount for member {mid} must be an integer.",
            )
        if share < 0:
            raise ProblemException(
                status=400,
                title="Negative Split Amount",
                error_code="NEGATIVE_SPLIT_AMOUNT",
                detail=f"Split amount for member {mid} cannot be negative.",
            )

    total = sum(splits.values())
    if total != amount_vnd:
        raise ProblemException(
            status=400,
            title="Zero-Sum Split Mismatch",
            error_code="ZERO_SUM_SPLIT_MISMATCH",
            detail=f"Custom splits sum ({total} VND) must equal expense amount ({amount_vnd} VND).",
        )
    return splits.copy()


def compute_zero_sum_settlements(
    member_ids: list[str],
    expenses: list[dict[str, Any]],
    *,
    settled_transfers: list[dict[str, Any]] | None = None,
) -> tuple[dict[str, int], list[dict[str, Any]]]:
    """Compute remaining zero-sum balances and at most N−1 open transfers."""
    balances: dict[str, int] = {mid: 0 for mid in member_ids}

    for exp in expenses:
        payer_id = str(exp["payer_member_id"])
        amount_vnd = int(exp["amount_vnd"])
        splits: dict[str, int] = exp["splits"]
        if sum(int(v) for v in splits.values()) != amount_vnd:
            raise ProblemException(
                status=400,
                title="Zero-Sum Integrity Error",
                error_code="ZERO_SUM_INVARIANT_VIOLATED",
                detail="Expense splits do not sum to expense amount.",
            )
        balances[payer_id] = balances.get(payer_id, 0) + amount_vnd
        for mid, share in splits.items():
            balances[str(mid)] = balances.get(str(mid), 0) - int(share)

    for transfer in settled_transfers or []:
        debtor_id = transfer["debtor_member_id"]
        creditor_id = transfer["creditor_member_id"]
        amount_vnd = transfer["amount_vnd"]
        balances[debtor_id] = balances.get(debtor_id, 0) + amount_vnd
        balances[creditor_id] = balances.get(creditor_id, 0) - amount_vnd

    if sum(balances.values()) != 0:
        raise ProblemException(
            status=500,
            title="Zero-Sum Integrity Error",
            error_code="ZERO_SUM_INVARIANT_VIOLATED",
            detail=f"Group net balance sum is {sum(balances.values())}, expected 0.",
        )

    debtors: list[list[Any]] = [[mid, -bal] for mid, bal in balances.items() if bal < 0]
    creditors: list[list[Any]] = [[mid, bal] for mid, bal in balances.items() if bal > 0]

    transfers: list[dict[str, Any]] = []
    while debtors and creditors:
        debtors.sort(key=lambda item: (-item[1], item[0]))
        creditors.sort(key=lambda item: (-item[1], item[0]))

        debtor_id, debt_amt = debtors[0]
        creditor_id, credit_amt = creditors[0]
        transfer_vnd = min(debt_amt, credit_amt)

        transfers.append(
            {
                "debtor_member_id": debtor_id,
                "creditor_member_id": creditor_id,
                "amount_vnd": transfer_vnd,
            }
        )

        if debt_amt == transfer_vnd:
            debtors.pop(0)
        else:
            debtors[0][1] -= transfer_vnd

        if credit_amt == transfer_vnd:
            creditors.pop(0)
        else:
            creditors[0][1] -= transfer_vnd

    max_transfers = max(0, len(balances) - 1)
    assert len(transfers) <= max_transfers
    return balances, transfers
