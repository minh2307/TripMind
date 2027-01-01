"""FastAPI endpoints for User Trips & Route Builder (APP-1-09 / FR-API-004)."""

from __future__ import annotations

import json
import secrets
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Depends, Request, Response, status
from pydantic import BaseModel, Field

from app.core.config import Settings, get_settings
from app.core.errors import ProblemException
from app.core.security import AuthContext, get_current_user, hash_api_key
from app.modules.demo_ai.tools import GroundedTravelTools
from app.modules.trips.service import (
    build_itinerary_snapshot,
    compute_trip_route,
    normalize_and_validate_stops,
)
from app.modules.weather.service import fetch_daily_forecast, resolve_stops_coords

router = APIRouter(prefix="/api/v1", tags=["User Trips & Route"])


class TripStopInput(BaseModel):
    destination_id: uuid.UUID
    day_number: int = Field(default=1, ge=1, le=30)
    stop_order: int = Field(ge=1, le=100)
    planned_time: str | None = Field(default=None, max_length=20)
    duration_minutes: int = Field(default=60, ge=5, le=1440)
    note: str | None = Field(default=None, max_length=500)


class CreateTripRequest(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    start_date: date
    end_date: date
    transport_mode: str = Field(default="CAR", pattern="^(CAR|MOTORCYCLE|WALKING)$")
    stops: list[TripStopInput] = Field(default_factory=list, max_length=100)


class UpdateTripRequest(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=200)
    start_date: date | None = None
    end_date: date | None = None
    transport_mode: str | None = Field(default=None, pattern="^(CAR|MOTORCYCLE|WALKING)$")


class ReplaceStopsRequest(BaseModel):
    stops: list[TripStopInput] = Field(max_length=100)


class PlanBRequest(BaseModel):
    destination_id: uuid.UUID
    radius_km: float = Field(default=5.0, ge=0.5, le=50.0)
    apply_swap: bool = False
    replacement_destination_id: uuid.UUID | None = None


class CreateShareLinkRequest(BaseModel):
    expires_in_hours: int = Field(default=168, ge=1, le=720)


def _get_owned_trip(db: Any, trip_id: str, user: AuthContext) -> dict[str, Any]:
    row = db.fetch_one(
        """
        SELECT id::text AS id, owner_user_id::text AS owner_user_id, title,
               start_date, end_date, transport_mode, created_at
        FROM demo_trips
        WHERE id = %s::uuid
        """,
        (trip_id,),
    )
    if not row:
        raise ProblemException(
            status=404,
            title="Not Found",
            error_code="TRIP_NOT_FOUND",
            detail=f"Trip {trip_id} was not found.",
        )
    if row["owner_user_id"] != user.user_id and user.role not in {"ADMIN", "DATA_ADMIN"}:
        raise ProblemException(
            status=403,
            title="Forbidden",
            error_code="TRIP_ACCESS_DENIED",
            detail="You do not have permission to access or modify this trip.",
        )
    return row


def _validate_gold_destinations(db: Any, destination_ids: list[str]) -> None:
    if not destination_ids:
        return
    unique_ids = list(dict.fromkeys(destination_ids))
    rows = db.fetch_all(
        "SELECT id::text AS id FROM destinations WHERE id::text = ANY(%s) AND serving_active = TRUE",
        (unique_ids,),
    )
    found = {r["id"] for r in rows}
    missing = [did for did in unique_ids if did not in found]
    if missing:
        raise ProblemException(
            status=422,
            title="Unprocessable Entity",
            error_code="INVALID_GOLD_DESTINATIONS",
            detail=f"Non-Gold destination IDs rejected: {missing}",
        )


def _hydrate_trip_stops(db: Any, trip_id: str) -> list[dict[str, Any]]:
    return db.fetch_all(
        """
        SELECT
            ts.id::text AS stop_id,
            ts.destination_id::text AS destination_id,
            d.canonical_name,
            d.category,
            ST_Y(d.location::geometry) AS latitude,
            ST_X(d.location::geometry) AS longitude,
            d.province_code,
            d.opening_hours_json,
            d.estimated_ticket_price_vnd,
            d.verification_status,
            d.data_quality_score,
            ts.day_number,
            ts.stop_order,
            ts.planned_time,
            ts.duration_minutes,
            ts.note
        FROM trip_stops ts
        JOIN destinations d ON d.id = ts.destination_id
        WHERE ts.trip_id = %s::uuid
        ORDER BY ts.day_number ASC, ts.stop_order ASC
        """,
        (trip_id,),
    )


def _replace_stops_tx(db: Any, trip_id: str, normalized_stops: list[dict[str, Any]]) -> None:
    with db.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM trip_stops WHERE trip_id = %s::uuid", (trip_id,))
            for stop in normalized_stops:
                cur.execute(
                    """
                    INSERT INTO trip_stops (
                        trip_id, destination_id, day_number, stop_order,
                        planned_time, duration_minutes, note
                    )
                    VALUES (%s::uuid, %s::uuid, %s, %s, %s, %s, %s)
                    """,
                    (
                        trip_id,
                        stop["destination_id"],
                        stop["day_number"],
                        stop["stop_order"],
                        stop["planned_time"],
                        stop["duration_minutes"],
                        stop["note"],
                    ),
                )
            conn.commit()


def _upsert_latest_draft_snapshot(db: Any, trip_id: str, snapshot: dict[str, Any], create_if_missing: bool) -> str | None:
    # Share creation and Planner must use the same trip lock before inspecting drafts.
    with db.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM demo_trips WHERE id = %s::uuid FOR UPDATE", (trip_id,))
            if cur.fetchone() is None:
                raise ProblemException(404, "Not Found", "TRIP_NOT_FOUND", "Trip was not found.")
            cur.execute(
                "SELECT id::text AS id, itinerary_json FROM demo_itinerary_drafts WHERE trip_id = %s::uuid ORDER BY created_at DESC LIMIT 1",
                (trip_id,),
            )
            latest = cur.fetchone()
            if latest:
                prev_json = latest.get("itinerary_json")
                if isinstance(prev_json, str):
                    try:
                        prev_json = json.loads(prev_json)
                    except json.JSONDecodeError:
                        prev_json = {}
                prev_version = int(prev_json.get("snapshot_version", 0)) if isinstance(prev_json, dict) else 0
                synced_snapshot = {**snapshot, "snapshot_version": max(1, prev_version + 1)}
                payload = json.dumps(synced_snapshot, default=str)
                cur.execute("UPDATE demo_itinerary_drafts SET itinerary_json = %s::jsonb WHERE id = %s::uuid", (payload, latest["id"]))
                draft_id = latest["id"]
            elif create_if_missing:
                synced_snapshot = {**snapshot, "snapshot_version": max(1, int(snapshot.get("snapshot_version", 1)))}
                payload = json.dumps(synced_snapshot, default=str)
                cur.execute(
                    "INSERT INTO demo_itinerary_drafts (trip_id, status, itinerary_json) VALUES (%s::uuid, 'PROPOSED', %s::jsonb) RETURNING id::text AS id",
                    (trip_id, payload),
                )
                draft_id = cur.fetchone()["id"]
            else:
                draft_id = None
            conn.commit()
            return draft_id


def _build_tools(request: Request, settings: Settings) -> GroundedTravelTools:
    return GroundedTravelTools(
        db=request.app.state.db,
        valhalla_url=settings.valhalla_url,
        redis_store=getattr(request.app.state, "redis", None),
    )


@router.post("/trips", status_code=status.HTTP_201_CREATED)
def create_trip(
    body: CreateTripRequest,
    request: Request,
    user: AuthContext = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Create a user trip and optionally attach validated Gold stops."""
    if body.end_date < body.start_date:
        raise ProblemException(
            status=400,
            title="Invalid Date Range",
            error_code="INVALID_DATE_RANGE",
            detail="end_date must be greater than or equal to start_date.",
        )

    db = request.app.state.db
    try:
        normalized = normalize_and_validate_stops([s.model_dump() for s in body.stops])
    except ValueError as exc:
        raise ProblemException(
            status=422,
            title="Unprocessable Entity",
            error_code="INVALID_STOP_ORDER",
            detail=str(exc),
        ) from exc

    _validate_gold_destinations(db, [s["destination_id"] for s in normalized])

    trip_id = str(uuid.uuid4())
    trip = db.execute_returning(
        """
        INSERT INTO demo_trips (id, owner_user_id, title, start_date, end_date, transport_mode)
        VALUES (%s::uuid, %s::uuid, %s, %s, %s, %s)
        RETURNING id::text AS id, owner_user_id::text AS owner_user_id, title,
                  start_date, end_date, transport_mode, created_at
        """,
        (trip_id, user.user_id, body.title.strip(), body.start_date, body.end_date, body.transport_mode),
    )
    assert trip is not None

    if normalized:
        _replace_stops_tx(db, trip_id, normalized)

    stops = _hydrate_trip_stops(db, trip_id)
    tools = _build_tools(request, settings)
    route_summary = compute_trip_route(stops, tools.route_segment, trip["transport_mode"])
    return {
        **trip,
        "stops": stops,
        **route_summary,
        "grounded_100_pct": not bool(route_summary.get("routing_degraded", False)),
    }


@router.get("/trips")
def list_trips(
    request: Request,
    user: AuthContext = Depends(get_current_user),
) -> dict[str, Any]:
    """List personal trips owned by the authenticated user."""
    rows = request.app.state.db.fetch_all(
        """
        SELECT
            t.id::text AS id,
            t.owner_user_id::text AS owner_user_id,
            t.title,
            t.start_date,
            t.end_date,
            t.transport_mode,
            t.created_at,
            COUNT(DISTINCT ts.id)::int AS stop_count,
            COUNT(DISTINCT sl.id) FILTER (
                WHERE sl.revoked_at IS NULL AND (sl.expires_at IS NULL OR sl.expires_at > NOW())
            )::int AS active_share_count,
            (
                SELECT d.province_code
                FROM trip_stops first_stop
                JOIN destinations d ON d.id = first_stop.destination_id
                WHERE first_stop.trip_id = t.id
                ORDER BY first_stop.day_number, first_stop.stop_order
                LIMIT 1
            ) AS cover_province_code
        FROM demo_trips t
        LEFT JOIN trip_stops ts ON ts.trip_id = t.id
        LEFT JOIN demo_share_links sl ON sl.trip_id = t.id
        WHERE t.owner_user_id = %s::uuid
        GROUP BY t.id
        ORDER BY t.created_at DESC
        """,
        (user.user_id,),
    )
    return {"items": rows}


@router.get("/trips/{tripId}")
def get_trip_detail(
    tripId: uuid.UUID,
    request: Request,
    user: AuthContext = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Return trip metadata, hydrated Gold stops, Valhalla route segments, and share status."""
    db = request.app.state.db
    trip = _get_owned_trip(db, str(tripId), user)
    stops = _hydrate_trip_stops(db, str(tripId))
    tools = _build_tools(request, settings)
    route_summary = compute_trip_route(stops, tools.route_segment, trip["transport_mode"])
    share_links = db.fetch_all(
        """
        SELECT id::text AS id, expires_at, revoked_at, created_at
        FROM demo_share_links
        WHERE trip_id = %s::uuid
        ORDER BY created_at DESC
        """,
        (str(tripId),),
    )
    return {
        **trip,
        "stops": stops,
        **route_summary,
        "share_links": share_links,
        "grounded_100_pct": not bool(route_summary.get("routing_degraded", False)),
    }


@router.patch("/trips/{tripId}")
def update_trip(
    tripId: uuid.UUID,
    body: UpdateTripRequest,
    request: Request,
    user: AuthContext = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Update trip title, dates, or transport mode, recompute route, and sync latest draft snapshot."""
    db = request.app.state.db
    trip = _get_owned_trip(db, str(tripId), user)

    new_title = body.title.strip() if body.title is not None else trip["title"]
    new_start = body.start_date if body.start_date is not None else trip["start_date"]
    new_end = body.end_date if body.end_date is not None else trip["end_date"]
    new_mode = body.transport_mode if body.transport_mode is not None else trip["transport_mode"]

    if new_end < new_start:
        raise ProblemException(
            status=400,
            title="Invalid Date Range",
            error_code="INVALID_DATE_RANGE",
            detail="end_date must be greater than or equal to start_date.",
        )

    updated = db.execute_returning(
        """
        UPDATE demo_trips
        SET title = %s, start_date = %s, end_date = %s, transport_mode = %s
        WHERE id = %s::uuid
        RETURNING id::text AS id, owner_user_id::text AS owner_user_id, title,
                  start_date, end_date, transport_mode, created_at
        """,
        (new_title, new_start, new_end, new_mode, str(tripId)),
    ) or {**trip, "title": new_title, "start_date": new_start, "end_date": new_end, "transport_mode": new_mode}

    stops = _hydrate_trip_stops(db, str(tripId))
    tools = _build_tools(request, settings)
    route_summary = compute_trip_route(stops, tools.route_segment, updated["transport_mode"])
    snapshot = build_itinerary_snapshot(updated, stops, route_summary)
    _upsert_latest_draft_snapshot(db, str(tripId), snapshot, create_if_missing=False)

    return {
        **updated,
        "stops": stops,
        **route_summary,
        "grounded_100_pct": not bool(route_summary.get("routing_degraded", False)),
    }


@router.delete("/trips/{tripId}", status_code=status.HTTP_204_NO_CONTENT)
def delete_trip(
    tripId: uuid.UUID,
    request: Request,
    user: AuthContext = Depends(get_current_user),
) -> Response:
    """Delete a trip and cascade stops, drafts, and share links."""
    db = request.app.state.db
    _get_owned_trip(db, str(tripId), user)
    with db.connection() as conn, conn.cursor() as cur:
        # Expenses restrict member deletion, and the trip's own cascade may reach the members first.
        cur.execute("DELETE FROM trip_group_expenses WHERE trip_id = %s::uuid", (str(tripId),))
        cur.execute("DELETE FROM demo_trips WHERE id = %s::uuid", (str(tripId),))
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.put("/trips/{tripId}/stops")
def replace_trip_stops(
    tripId: uuid.UUID,
    body: ReplaceStopsRequest,
    request: Request,
    user: AuthContext = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Replace and reorder trip stops, validate 100% Gold POIs, and recompute Valhalla route."""
    db = request.app.state.db
    trip = _get_owned_trip(db, str(tripId), user)

    try:
        normalized = normalize_and_validate_stops([s.model_dump() for s in body.stops])
    except ValueError as exc:
        raise ProblemException(
            status=422,
            title="Unprocessable Entity",
            error_code="INVALID_STOP_ORDER",
            detail=str(exc),
        ) from exc

    _validate_gold_destinations(db, [s["destination_id"] for s in normalized])
    _replace_stops_tx(db, str(tripId), normalized)

    stops = _hydrate_trip_stops(db, str(tripId))
    tools = _build_tools(request, settings)
    route_summary = compute_trip_route(stops, tools.route_segment, trip["transport_mode"])
    snapshot = build_itinerary_snapshot(trip, stops, route_summary)
    _upsert_latest_draft_snapshot(db, str(tripId), snapshot, create_if_missing=False)

    return {
        "trip_id": str(tripId),
        "transport_mode": trip["transport_mode"],
        "stops": stops,
        **route_summary,
        "grounded_100_pct": not bool(route_summary.get("routing_degraded", False)),
    }


@router.post("/trips/{tripId}/plan-b")
def trip_plan_b(
    tripId: uuid.UUID,
    body: PlanBRequest,
    request: Request,
    user: AuthContext = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Suggest nearby Gold Plan B alternatives and optionally swap a stop in-place."""
    db = request.app.state.db
    trip = _get_owned_trip(db, str(tripId), user)
    _validate_gold_destinations(db, [str(body.destination_id)])

    current_stops = _hydrate_trip_stops(db, str(tripId))
    exclude_ids = [s["destination_id"] for s in current_stops]
    tools = _build_tools(request, settings)
    alternatives = tools.find_plan_b_alternatives(
        destination_id=str(body.destination_id),
        exclude_ids=exclude_ids,
        radius_km=body.radius_km,
        limit=5,
    )

    if not body.apply_swap:
        return {"swapped": False, "alternatives": alternatives}

    target_stop = next(
        (s for s in current_stops if s["destination_id"] == str(body.destination_id)),
        None,
    )
    if not target_stop:
        raise ProblemException(
            status=404,
            title="Not Found",
            error_code="TRIP_STOP_NOT_FOUND",
            detail="Target destination is not currently in this trip's stops.",
        )

    replacement_id: str | None = (
        str(body.replacement_destination_id)
        if body.replacement_destination_id is not None
        else (alternatives[0]["destination_id"] if alternatives else None)
    )
    if not replacement_id:
        raise ProblemException(
            status=404,
            title="No Plan B Alternatives",
            error_code="NO_PLAN_B_ALTERNATIVES",
            detail="No nearby Gold destinations found within the specified radius.",
        )

    _validate_gold_destinations(db, [replacement_id])
    db.execute(
        """
        UPDATE trip_stops
        SET destination_id = %s::uuid, updated_at = NOW()
        WHERE id = %s::uuid AND trip_id = %s::uuid
        """,
        (replacement_id, target_stop["stop_id"], str(tripId)),
    )

    updated_stops = _hydrate_trip_stops(db, str(tripId))
    route_summary = compute_trip_route(updated_stops, tools.route_segment, trip["transport_mode"])
    snapshot = build_itinerary_snapshot(trip, updated_stops, route_summary)
    _upsert_latest_draft_snapshot(db, str(tripId), snapshot, create_if_missing=False)

    return {
        "swapped": True,
        "replaced_with": replacement_id,
        "alternatives": alternatives,
        "stops": updated_stops,
        **route_summary,
        "grounded_100_pct": not bool(route_summary.get("routing_degraded", False)),
    }


@router.post("/trips/{tripId}/share", status_code=status.HTTP_201_CREATED)
def create_trip_share_link(
    tripId: uuid.UUID,
    body: CreateShareLinkRequest,
    request: Request,
    user: AuthContext = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Generate a read-only ShareLink token for the trip's current itinerary snapshot."""
    db = request.app.state.db
    trip = _get_owned_trip(db, str(tripId), user)
    stops = _hydrate_trip_stops(db, str(tripId))
    tools = _build_tools(request, settings)
    route_summary = compute_trip_route(stops, tools.route_segment, trip["transport_mode"])
    snapshot = build_itinerary_snapshot(trip, stops, route_summary)

    draft_id = _upsert_latest_draft_snapshot(db, str(tripId), snapshot, create_if_missing=True)
    raw_token = f"tm_share_{secrets.token_urlsafe(24)}"
    token_hash = hash_api_key(raw_token)
    expires_at = datetime.now(timezone.utc) + timedelta(hours=body.expires_in_hours)

    db.execute(
        """
        INSERT INTO demo_share_links (trip_id, draft_id, token_hash, expires_at)
        VALUES (%s::uuid, %s::uuid, %s, %s)
        """,
        (str(tripId), draft_id, token_hash, expires_at),
    )
    return {
        "share_token": raw_token,
        "share_url": f"/shared/{raw_token}",
        "api_url": f"/api/v1/demo/shared-trips/{raw_token}",
        "expires_at": expires_at,
    }


@router.get("/trips/{tripId}/weather")
def get_trip_weather(
    tripId: uuid.UUID,
    request: Request,
    user: AuthContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Return daily weather forecast for the owned trip's date range and stops."""
    db = request.app.state.db
    trip = _get_owned_trip(db, str(tripId), user)
    stops = _hydrate_trip_stops(db, str(tripId))
    coords = resolve_stops_coords(stops)
    if coords is None:
        return {
            "status": "NO_STOPS",
            "source": "open-meteo",
            "cache_hit": False,
            "days": [],
            "has_rain_warning": False,
            "message": "Lưu ít nhất 1 điểm dừng để xem dự báo thời tiết theo ngày.",
        }
    redis_store = getattr(request.app.state, "redis", None)
    return fetch_daily_forecast(
        coords[0],
        coords[1],
        trip["start_date"],
        trip["end_date"],
        redis_store=redis_store,
    )
