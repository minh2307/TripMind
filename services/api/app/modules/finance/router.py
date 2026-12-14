"""FastAPI endpoints for APP-4 Trip Finance (M6 VND Budgets & M8 Zero-Sum Settlement)."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request, Response, status
from pydantic import BaseModel, Field

from app.core.errors import ProblemException
from app.core.pii import normalize_vi_text
from app.core.security import AuthContext, get_current_user
from app.modules.finance.service import (
    BUDGET_CATEGORIES,
    compute_alert_status,
    compute_zero_sum_settlements,
    split_equal_vnd,
    summarize_budget,
    validate_custom_splits,
)

router = APIRouter(prefix="/api/v1/finance", tags=["Trip Finance (M6/M8)"])

NonNegVnd = Annotated[int, Field(strict=True, ge=0)]
PosVnd = Annotated[int, Field(strict=True, gt=0)]
CategoryPattern = "^(ACCOMMODATION|FOOD|ACTIVITY|TRANSPORT)$"


class CreateFinanceTripRequest(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    start_date: date
    end_date: date
    transport_mode: str = Field(default="CAR", pattern="^(CAR|MOTORCYCLE|WALKING)$")


class CategoryBudgetLimit(BaseModel):
    category: str = Field(pattern=CategoryPattern)
    limit_vnd: NonNegVnd


class UpsertBudgetsRequest(BaseModel):
    budgets: list[CategoryBudgetLimit] = Field(min_length=1, max_length=4)


class CreateBudgetItemRequest(BaseModel):
    category: str = Field(pattern=CategoryPattern)
    title: str = Field(min_length=1, max_length=200)
    amount_vnd: PosVnd
    destination_id: uuid.UUID | None = None
    note: str | None = Field(default=None, max_length=500)


class AddGroupMemberRequest(BaseModel):
    display_name: str = Field(min_length=1, max_length=120)
    user_id: uuid.UUID | None = None


class CustomSplitEntry(BaseModel):
    member_id: uuid.UUID
    amount_vnd: NonNegVnd


class CreateGroupExpenseRequest(BaseModel):
    payer_member_id: uuid.UUID
    title: str = Field(min_length=1, max_length=200)
    amount_vnd: PosVnd
    split_mode: str = Field(default="EQUAL", pattern="^(EQUAL|CUSTOM)$")
    participant_member_ids: list[uuid.UUID] | None = None
    custom_splits: list[CustomSplitEntry] | None = None


class UpdateSettlementRequest(BaseModel):
    is_settled: bool


@contextmanager
def _trip_finance_transaction(
    db: Any, trip_id: uuid.UUID, user: AuthContext
) -> Iterator[tuple[Any, dict[str, Any]]]:
    with db.connection() as conn, conn.cursor() as cur:
        # Lock the parent row even when budgets and settlements do not exist yet.
        cur.execute(
            """
            SELECT owner_user_id::text AS owner_user_id, title
            FROM demo_trips
            WHERE id = %s::uuid
            FOR NO KEY UPDATE
            """,
            (str(trip_id),),
        )
        trip = cur.fetchone()
        if not trip:
            raise ProblemException(
                status=404,
                title="Trip Not Found",
                error_code="TRIP_NOT_FOUND",
                detail=f"Trip {trip_id} was not found.",
            )
        if trip["owner_user_id"] != user.user_id and user.role not in {"ADMIN", "DATA_ADMIN"}:
            raise ProblemException(
                status=403,
                title="Forbidden",
                error_code="TRIP_ACCESS_DENIED",
                detail="Only the trip owner or an admin can access trip finance records.",
            )
        yield cur, trip


def _recompute_category_budget_in_tx(cur: Any, trip_id: str, category: str) -> None:
    cur.execute(
        """
        SELECT COALESCE(SUM(amount_vnd), 0)::bigint AS spent_vnd
        FROM budget_items
        WHERE trip_id = %s::uuid AND category = %s
        """,
        (trip_id, category),
    )
    spent_row = cur.fetchone()
    spent_vnd = int(spent_row["spent_vnd"]) if spent_row else 0

    cur.execute(
        """
        SELECT id, limit_vnd
        FROM trip_budgets
        WHERE trip_id = %s::uuid AND category = %s
        """,
        (trip_id, category),
    )
    existing = cur.fetchone()
    if existing:
        limit_vnd = int(existing["limit_vnd"])
        alert_status = compute_alert_status(limit_vnd, spent_vnd)
        cur.execute(
            """
            UPDATE trip_budgets
            SET spent_vnd = %s, alert_status = %s, updated_at = NOW()
            WHERE trip_id = %s::uuid AND category = %s
            """,
            (spent_vnd, alert_status, trip_id, category),
        )
    else:
        alert_status = compute_alert_status(0, spent_vnd)
        cur.execute(
            """
            INSERT INTO trip_budgets (trip_id, category, limit_vnd, spent_vnd, alert_status)
            VALUES (%s::uuid, %s, 0, %s, %s)
            """,
            (trip_id, category, spent_vnd, alert_status),
        )


def _load_settlement_state(
    cur: Any, trip_id: str
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], dict[str, int], list[dict[str, Any]]]:
    cur.execute(
        """
        SELECT id::text AS id, display_name
        FROM trip_group_members
        WHERE trip_id = %s::uuid AND is_active = TRUE
        ORDER BY created_at ASC, id ASC
        """,
        (trip_id,),
    )
    members = cur.fetchall()
    cur.execute(
        """
        SELECT id::text AS id, payer_member_id::text AS payer_member_id, title, amount_vnd, split_mode, created_at
        FROM trip_group_expenses
        WHERE trip_id = %s::uuid
        ORDER BY created_at ASC, id ASC
        """,
        (trip_id,),
    )
    expenses = cur.fetchall()
    cur.execute(
        """
        SELECT s.expense_id::text AS expense_id, s.member_id::text AS member_id, s.amount_vnd
        FROM trip_expense_splits s
        JOIN trip_group_expenses e ON e.id = s.expense_id
        WHERE e.trip_id = %s::uuid
        """,
        (trip_id,),
    )
    split_rows = cur.fetchall()
    cur.execute(
        """
        SELECT st.id::text AS id,
               st.debtor_member_id::text AS debtor_member_id,
               dm.display_name AS debtor_name,
               st.creditor_member_id::text AS creditor_member_id,
               cm.display_name AS creditor_name,
               st.amount_vnd,
               st.is_settled,
               st.settled_at
        FROM trip_settlements st
        JOIN trip_group_members dm ON dm.id = st.debtor_member_id
        JOIN trip_group_members cm ON cm.id = st.creditor_member_id
        WHERE st.trip_id = %s::uuid
        ORDER BY st.amount_vnd DESC, st.id ASC
        """,
        (trip_id,),
    )
    persisted_settlements = cur.fetchall()

    splits_by_expense: dict[str, dict[str, int]] = {}
    for row in split_rows:
        splits_by_expense.setdefault(row["expense_id"], {})[row["member_id"]] = row["amount_vnd"]

    balances, open_transfers = compute_zero_sum_settlements(
        [member["id"] for member in members],
        [{**expense, "splits": splits_by_expense.get(expense["id"], {})} for expense in expenses],
        settled_transfers=[row for row in persisted_settlements if row["is_settled"]],
    )
    return members, expenses, persisted_settlements, balances, open_transfers


def _transfer_key(transfer: dict[str, Any]) -> tuple[str, str, int]:
    return transfer["debtor_member_id"], transfer["creditor_member_id"], transfer["amount_vnd"]


def _recompute_settlements_in_tx(
    cur: Any, trip_id: str, *, reopened: dict[str, Any] | None = None
) -> tuple[dict[str, int], list[dict[str, Any]]]:
    _, _, persisted, balances, transfers = _load_settlement_state(cur, trip_id)
    existing_open = {_transfer_key(row): row for row in persisted if not row["is_settled"]}
    open_settlements: list[dict[str, Any]] = []
    # Preserve unchanged transfers and the target of an explicit reopen for the same pair.
    for transfer in transfers:
        key = _transfer_key(transfer)
        existing = existing_open.get(key)
        if reopened is not None and key[:2] == _transfer_key(reopened)[:2]:
            existing = reopened
            if transfer["amount_vnd"] != reopened["amount_vnd"]:
                cur.execute(
                    "UPDATE trip_settlements SET amount_vnd = %s WHERE id = %s::uuid",
                    (transfer["amount_vnd"], reopened["id"]),
                )
        if existing:
            open_settlements.append({**transfer, "id": existing["id"], "is_settled": False, "settled_at": None})
            continue
        cur.execute(
            """
            INSERT INTO trip_settlements (trip_id, debtor_member_id, creditor_member_id, amount_vnd, is_settled)
            VALUES (%s::uuid, %s::uuid, %s::uuid, %s, FALSE)
            RETURNING id::text AS id, debtor_member_id::text AS debtor_member_id,
                      creditor_member_id::text AS creditor_member_id, amount_vnd, is_settled, settled_at
            """,
            (trip_id, *key),
        )
        open_settlements.append(cur.fetchone())

    cur.execute(
        """
        DELETE FROM trip_settlements
        WHERE trip_id = %s::uuid AND NOT is_settled AND NOT (id = ANY(%s::uuid[]))
        """,
        (trip_id, [row["id"] for row in open_settlements]),
    )
    return balances, open_settlements


@router.post("/trips", status_code=status.HTTP_201_CREATED)
def create_finance_trip(
    body: CreateFinanceTripRequest,
    request: Request,
    user: AuthContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Create a trip context for M6 budget and M8 group expense tracking."""
    if body.end_date < body.start_date:
        raise ProblemException(
            status=400,
            title="Invalid Date Range",
            error_code="INVALID_DATE_RANGE",
            detail="end_date must be greater than or equal to start_date.",
        )

    trip_id = str(uuid.uuid4())
    row = request.app.state.db.execute_returning(
        """
        INSERT INTO demo_trips (id, owner_user_id, title, start_date, end_date, transport_mode)
        VALUES (%s::uuid, %s::uuid, %s, %s, %s, %s)
        RETURNING id::text AS id, owner_user_id::text AS owner_user_id, title,
                  start_date, end_date, transport_mode, created_at
        """,
        (trip_id, user.user_id, body.title, body.start_date, body.end_date, body.transport_mode),
    )
    return row or {"id": trip_id}


@router.put("/trips/{tripId}/budgets")
def upsert_trip_budgets(
    tripId: uuid.UUID,
    body: UpsertBudgetsRequest,
    request: Request,
    user: AuthContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Set or update VND limits across the 4 M6 categories (ACCOMMODATION, FOOD, ACTIVITY, TRANSPORT)."""
    db = request.app.state.db

    seen_cats: set[str] = set()
    for item in body.budgets:
        if item.category in seen_cats:
            raise ProblemException(
                status=400,
                title="Duplicate Budget Category",
                error_code="DUPLICATE_BUDGET_CATEGORY",
                detail=f"Category {item.category} appears more than once in request.",
            )
        seen_cats.add(item.category)

    trip_str = str(tripId)
    with _trip_finance_transaction(db, tripId, user) as (cur, trip):
        for item in body.budgets:
            cur.execute(
                """
                SELECT COALESCE(SUM(amount_vnd), 0)::bigint AS spent_vnd
                FROM budget_items
                WHERE trip_id = %s::uuid AND category = %s
                """,
                (trip_str, item.category),
            )
            spent_row = cur.fetchone()
            spent_vnd = int(spent_row["spent_vnd"]) if spent_row else 0
            alert_status = compute_alert_status(item.limit_vnd, spent_vnd)

            cur.execute(
                """
                INSERT INTO trip_budgets (trip_id, category, limit_vnd, spent_vnd, alert_status)
                VALUES (%s::uuid, %s, %s, %s, %s)
                ON CONFLICT (trip_id, category) DO UPDATE SET
                    limit_vnd = EXCLUDED.limit_vnd,
                    spent_vnd = EXCLUDED.spent_vnd,
                    alert_status = EXCLUDED.alert_status,
                    updated_at = NOW()
                """,
                (trip_str, item.category, item.limit_vnd, spent_vnd, alert_status),
            )

        return _get_trip_budgets_in_tx(cur, trip_str, trip["title"])


@router.get("/trips/{tripId}/budgets")
def get_trip_budgets(
    tripId: uuid.UUID,
    request: Request,
    user: AuthContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Retrieve M6 VND budget summary, 80%/100% alerts, and itemized expenses."""
    db = request.app.state.db
    with _trip_finance_transaction(db, tripId, user) as (cur, trip):
        return _get_trip_budgets_in_tx(cur, str(tripId), trip["title"])


def _get_trip_budgets_in_tx(cur: Any, trip_id: str, trip_title: str) -> dict[str, Any]:
    cur.execute(
        """
        SELECT category, limit_vnd, spent_vnd, alert_status
        FROM trip_budgets
        WHERE trip_id = %s::uuid
        """,
        (trip_id,),
    )
    budget_rows = cur.fetchall()
    cur.execute(
        """
        SELECT bi.id::text AS id, bi.category, bi.title, bi.amount_vnd,
               bi.destination_id::text AS destination_id,
               d.canonical_name AS destination_name,
               d.estimated_ticket_price_vnd AS reference_ticket_price_vnd,
               bi.note, bi.spent_at, bi.created_at
        FROM budget_items bi
        LEFT JOIN destinations d ON d.id = bi.destination_id
        WHERE bi.trip_id = %s::uuid
        ORDER BY bi.spent_at DESC, bi.created_at DESC
        """,
        (trip_id,),
    )
    item_rows = cur.fetchall()

    limits_by_cat = {cat: 0 for cat in BUDGET_CATEGORIES}
    spent_by_cat = {cat: 0 for cat in BUDGET_CATEGORIES}
    for row in budget_rows:
        cat = row["category"]
        limits_by_cat[cat] = int(row["limit_vnd"])
        spent_by_cat[cat] = int(row["spent_vnd"])

    if not budget_rows and item_rows:
        for item in item_rows:
            spent_by_cat[item["category"]] += int(item["amount_vnd"])

    summary = summarize_budget(limits_by_cat, spent_by_cat)
    return {
        "trip_id": trip_id,
        "trip_title": trip_title,
        **summary,
        "items": item_rows,
    }


@router.post("/trips/{tripId}/budget-items", status_code=status.HTTP_201_CREATED)
def add_budget_item(
    tripId: uuid.UUID,
    body: CreateBudgetItemRequest,
    request: Request,
    user: AuthContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Record a trip expense item (VND) and atomically recompute category alert_status."""
    db = request.app.state.db
    trip_str = str(tripId)

    item_id = str(uuid.uuid4())
    with _trip_finance_transaction(db, tripId, user) as (cur, _):
        ref_dest = None
        if body.destination_id:
            cur.execute(
                """
                SELECT id::text AS id, canonical_name, estimated_ticket_price_vnd
                FROM destinations
                WHERE id = %s::uuid
                """,
                (str(body.destination_id),),
            )
            ref_dest = cur.fetchone()
            if not ref_dest:
                raise ProblemException(
                    status=404,
                    title="Destination Not Found",
                    error_code="DESTINATION_NOT_FOUND",
                    detail=f"Gold destination {body.destination_id} was not found.",
                )
        cur.execute(
            """
            INSERT INTO budget_items (id, trip_id, user_id, category, title, amount_vnd, destination_id, note)
            VALUES (%s::uuid, %s::uuid, %s::uuid, %s, %s, %s, %s::uuid, %s)
            RETURNING id::text AS id, trip_id::text AS trip_id, category, title, amount_vnd,
                      destination_id::text AS destination_id, note, spent_at, created_at
            """,
            (
                item_id,
                trip_str,
                user.user_id,
                body.category,
                body.title,
                body.amount_vnd,
                str(body.destination_id) if body.destination_id else None,
                body.note,
            ),
        )
        created_item = cur.fetchone()
        _recompute_category_budget_in_tx(cur, trip_str, body.category)
        cur.execute(
            """
            SELECT category, limit_vnd, spent_vnd, alert_status
            FROM trip_budgets
            WHERE trip_id = %s::uuid AND category = %s
            """,
            (trip_str, body.category),
        )
        budget_state = cur.fetchone()

    return {
        "item": created_item,
        "reference_destination": ref_dest,
        "category_budget": budget_state,
    }


@router.delete("/trips/{tripId}/budget-items/{itemId}", status_code=status.HTTP_204_NO_CONTENT)
def delete_budget_item(
    tripId: uuid.UUID,
    itemId: uuid.UUID,
    request: Request,
    user: AuthContext = Depends(get_current_user),
) -> Response:
    """Delete an expense item and atomically recompute category budget status."""
    db = request.app.state.db
    trip_str = str(tripId)

    with _trip_finance_transaction(db, tripId, user) as (cur, _):
        cur.execute(
            """
            DELETE FROM budget_items
            WHERE id = %s::uuid AND trip_id = %s::uuid
            RETURNING category
            """,
            (str(itemId), trip_str),
        )
        deleted = cur.fetchone()
        if not deleted:
            raise ProblemException(
                status=404,
                title="Budget Item Not Found",
                error_code="BUDGET_ITEM_NOT_FOUND",
                detail=f"Budget item {itemId} was not found in trip {tripId}.",
            )
        _recompute_category_budget_in_tx(cur, trip_str, deleted["category"])
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/reference-prices")
def get_gold_reference_prices(
    request: Request,
    province_code: str | None = Query(default=None),
    q: str | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    _user: AuthContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Fetch Gold POI ticket price references (VND) for trip budgeting (FR-FIN-001)."""
    filters = ["serving_active = TRUE"]
    params: list[Any] = []
    if province_code:
        filters.append("province_code = %s")
        params.append(province_code)
    if q:
        filters.append("normalized_name LIKE %s")
        params.append(f"%{normalize_vi_text(q)}%")

    params.append(limit)
    rows = request.app.state.db.fetch_all(
        f"""
        SELECT id::text AS destination_id, canonical_name, category, province_code,
               estimated_ticket_price_vnd, verification_status, primary_source
        FROM destinations
        WHERE {' AND '.join(filters)}
        ORDER BY (estimated_ticket_price_vnd IS NULL) ASC, data_quality_score DESC, canonical_name ASC
        LIMIT %s
        """,
        tuple(params),
    )
    return {"items": rows}


@router.post("/trips/{tripId}/members", status_code=status.HTTP_201_CREATED)
def add_group_member(
    tripId: uuid.UUID,
    body: AddGroupMemberRequest,
    request: Request,
    user: AuthContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Add a participant to a trip group for M8 shared expense splitting."""
    db = request.app.state.db

    member_id = str(uuid.uuid4())
    with _trip_finance_transaction(db, tripId, user) as (cur, _):
        cur.execute(
            """
            INSERT INTO trip_group_members (id, trip_id, user_id, display_name)
            VALUES (%s::uuid, %s::uuid, %s::uuid, %s)
            RETURNING id::text AS id, trip_id::text AS trip_id, user_id::text AS user_id,
                      display_name, is_active, created_at
            """,
            (member_id, str(tripId), str(body.user_id) if body.user_id else None, body.display_name),
        )
        row = cur.fetchone()
    return row or {"id": member_id}


@router.get("/trips/{tripId}/members")
def list_group_members(
    tripId: uuid.UUID,
    request: Request,
    user: AuthContext = Depends(get_current_user),
) -> dict[str, Any]:
    """List active M8 group members for a trip."""
    db = request.app.state.db

    with _trip_finance_transaction(db, tripId, user) as (cur, _):
        cur.execute(
            """
            SELECT id::text AS id, trip_id::text AS trip_id, user_id::text AS user_id,
                   display_name, is_active, created_at
            FROM trip_group_members
            WHERE trip_id = %s::uuid AND is_active = TRUE
            ORDER BY created_at ASC, id ASC
            """,
            (str(tripId),),
        )
        rows = cur.fetchall()
    return {"items": rows}


@router.post("/trips/{tripId}/group-expenses", status_code=status.HTTP_201_CREATED)
def create_group_expense(
    tripId: uuid.UUID,
    body: CreateGroupExpenseRequest,
    request: Request,
    user: AuthContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Record an M8 group expense (EQUAL or CUSTOM VND split) and recompute Zero-Sum settlements."""
    db = request.app.state.db
    trip_str = str(tripId)

    with _trip_finance_transaction(db, tripId, user) as (cur, _):
        cur.execute(
            """
            SELECT id::text AS id, display_name
            FROM trip_group_members
            WHERE trip_id = %s::uuid AND is_active = TRUE
            ORDER BY created_at ASC, id ASC
            """,
            (trip_str,),
        )
        active_member_ids = [m["id"] for m in cur.fetchall()]
        active_set = set(active_member_ids)
        payer_str = str(body.payer_member_id)

        if payer_str not in active_set:
            raise ProblemException(
                status=400,
                title="Invalid Payer Member",
                error_code="INVALID_PAYER_MEMBER",
                detail="payer_member_id must belong to an active member of this trip.",
            )

        if body.split_mode == "EQUAL":
            if body.participant_member_ids:
                participants = [str(mid) for mid in body.participant_member_ids]
                invalid = [mid for mid in participants if mid not in active_set]
                if invalid:
                    raise ProblemException(
                        status=400,
                        title="Invalid Participant Member",
                        error_code="INVALID_PARTICIPANT_MEMBER",
                        detail=f"Participants not in trip group: {invalid}",
                    )
            else:
                participants = active_member_ids
            splits_map = split_equal_vnd(body.amount_vnd, participants, payer_str)
        else:
            if not body.custom_splits:
                raise ProblemException(
                    status=400,
                    title="Missing Custom Splits",
                    error_code="MISSING_EXPENSE_SPLITS",
                    detail="custom_splits is required when split_mode is CUSTOM.",
                )
            raw_splits: dict[str, int] = {}
            for entry in body.custom_splits:
                mid = str(entry.member_id)
                if mid not in active_set:
                    raise ProblemException(
                        status=400,
                        title="Invalid Participant Member",
                        error_code="INVALID_PARTICIPANT_MEMBER",
                        detail=f"Split member {mid} is not an active member of this trip.",
                    )
                if mid in raw_splits:
                    raise ProblemException(
                        status=400,
                        title="Duplicate Split Member",
                        error_code="DUPLICATE_SPLIT_MEMBER",
                        detail=f"Member {mid} appears multiple times in custom_splits.",
                    )
                raw_splits[mid] = entry.amount_vnd
            splits_map = validate_custom_splits(body.amount_vnd, raw_splits)

        expense_id = str(uuid.uuid4())
        cur.execute(
            """
            INSERT INTO trip_group_expenses (id, trip_id, payer_member_id, title, amount_vnd, split_mode, created_by)
            VALUES (%s::uuid, %s::uuid, %s::uuid, %s, %s, %s, %s::uuid)
            RETURNING id::text AS id, trip_id::text AS trip_id, payer_member_id::text AS payer_member_id,
                      title, amount_vnd, split_mode, created_at
            """,
            (expense_id, trip_str, payer_str, body.title, body.amount_vnd, body.split_mode, user.user_id),
        )
        created_expense = cur.fetchone()

        for mid, share_vnd in splits_map.items():
            cur.execute(
                """
                INSERT INTO trip_expense_splits (expense_id, member_id, amount_vnd)
                VALUES (%s::uuid, %s::uuid, %s)
                """,
                (expense_id, mid, share_vnd),
            )

        balances, settlements = _recompute_settlements_in_tx(cur, trip_str)

    return {
        "expense": created_expense,
        "splits": [{"member_id": mid, "amount_vnd": amt} for mid, amt in splits_map.items()],
        "zero_sum_balance_check": sum(balances.values()),
        "settlements": settlements,
    }


@router.get("/trips/{tripId}/settlements")
def get_trip_settlements(
    tripId: uuid.UUID,
    request: Request,
    user: AuthContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Return net balances, paid history, and at most N−1 open transfers."""
    db = request.app.state.db
    trip_str = str(tripId)

    with _trip_finance_transaction(db, tripId, user) as (cur, _):
        members, expenses, persisted_settlements, balances, _ = _load_settlement_state(cur, trip_str)

    return {
        "trip_id": trip_str,
        "currency": "VND",
        "non_ota_notice": "Tripmind records debt settlement status only and never collects or transfers money.",
        "member_count": len(members),
        "transfer_count": len(persisted_settlements),
        "open_transfer_count": sum(not row["is_settled"] for row in persisted_settlements),
        "zero_sum_balance_vnd": sum(balances.values()),
        "member_balances": [
            {
                "member_id": member["id"],
                "display_name": member["display_name"],
                "net_balance_vnd": balances[member["id"]],
            }
            for member in members
        ],
        "settlements": persisted_settlements,
        "expenses": expenses,
    }


@router.patch("/trips/{tripId}/settlements/{settlementId}")
def update_settlement_status(
    tripId: uuid.UUID,
    settlementId: uuid.UUID,
    body: UpdateSettlementRequest,
    request: Request,
    user: AuthContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Update settlement status and report supersession if reopening removes the transfer."""
    db = request.app.state.db
    trip_str = str(tripId)

    with _trip_finance_transaction(db, tripId, user) as (cur, _):
        cur.execute(
            """
            UPDATE trip_settlements
            SET is_settled = %s,
                settled_at = CASE WHEN %s THEN COALESCE(settled_at, NOW()) ELSE NULL END
            WHERE id = %s::uuid AND trip_id = %s::uuid
            RETURNING id::text AS id, trip_id::text AS trip_id,
                      debtor_member_id::text AS debtor_member_id,
                      creditor_member_id::text AS creditor_member_id,
                      amount_vnd, is_settled, settled_at
            """,
            (body.is_settled, body.is_settled, str(settlementId), trip_str),
        )
        row = cur.fetchone()
        if not row:
            raise ProblemException(
                status=404,
                title="Settlement Not Found",
                error_code="SETTLEMENT_NOT_FOUND",
                detail=f"Settlement {settlementId} was not found in trip {tripId}.",
            )
        if not body.is_settled:
            _, open_transfers = _recompute_settlements_in_tx(cur, trip_str, reopened=row)
            for transfer in open_transfers:
                if transfer["id"] == row["id"]:
                    return {**transfer, "trip_id": trip_str}
            return {"trip_id": trip_str, "superseded_settlement_id": row["id"]}
    return row
