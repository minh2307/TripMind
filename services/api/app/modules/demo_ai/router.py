"""Thin AI Travel Planner Demo & Read-only ShareLink endpoints."""

from __future__ import annotations

import hashlib
import json
import time
import uuid
from typing import Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from app.core.config import Settings, get_settings
from app.core.errors import ProblemException
from app.core.pii import normalize_vi_text, redact_pii_text
from app.core.security import AuthContext, get_current_user, hash_api_key
from app.modules.demo_ai.intent import compose_days, split_into_days, wanted_categories
from app.modules.demo_ai.provider import ProviderUnavailableError, call_planner_provider
from app.modules.demo_ai.tools import GroundedTravelTools, can_be_visited
from app.modules.trips.router import _get_owned_trip

router = APIRouter(prefix="/api/v1", tags=["Thin AI Demo"])

# Enough of each kind for the longest plan (14 days, two sights and a meal a day) with room to choose nearby ones.
PLANNER_POOL_PER_CATEGORY = 60


class AgentPlanRequest(BaseModel):
    trip_id: uuid.UUID | None = None
    prompt: str = Field(min_length=2, max_length=1000)
    transport_mode: str = Field(default="CAR", pattern="^(CAR|MOTORCYCLE|WALKING)$")
    num_days: int = Field(default=1, ge=1, le=14)
    stay_lat: float | None = Field(default=None, ge=8.0, le=23.5)
    stay_lng: float | None = Field(default=None, ge=102.0, le=110.0)
    free_time_minutes: int | None = Field(default=None, ge=30, le=480)


def _record_usage_metric(
    db: Any,
    user_id: str,
    provider: str,
    model_name: str,
    prompt_tokens: int,
    completion_tokens: int,
    latency_ms: int,
    estimated_cost_usd: float,
    status_value: str,
) -> None:
    db.execute(
        """
        INSERT INTO llm_usage_metrics (
            user_id, provider, model_name, prompt_tokens, completion_tokens,
            latency_ms, estimated_cost_usd, status
        )
        VALUES (%s::uuid, %s, %s, %s, %s, %s, %s, %s)
        """,
        (
            user_id,
            provider,
            model_name,
            prompt_tokens,
            completion_tokens,
            latency_ms,
            estimated_cost_usd,
            status_value,
        ),
    )


@router.post("/demo/agent/plan")
def run_thin_ai_plan(
    body: AgentPlanRequest,
    request: Request,
    user: AuthContext = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Plan a grounded demo itinerary using 7 Gold tools + LLM provider + Valhalla."""
    if (body.stay_lat is None) != (body.stay_lng is None):
        raise ProblemException(
            status=400,
            title="Bad Request",
            error_code="INVALID_SPATIAL_QUERY",
            detail="Both stay_lat and stay_lng must be provided together.",
        )

    db = request.app.state.db
    redis_store = getattr(request.app.state, "redis", None)
    prompt_redacted = redact_pii_text(body.prompt) or ""
    deadline = time.monotonic() + settings.llm_timeout_seconds

    if body.trip_id:
        _get_owned_trip(db, str(body.trip_id), user)

    spend_row = db.fetch_one(
        """
        SELECT COALESCE(SUM(estimated_cost_usd), 0)::float AS total_usd
        FROM llm_usage_metrics
        WHERE created_at >= DATE_TRUNC('day', NOW())
        """
    )
    if spend_row and float(spend_row["total_usd"]) >= settings.llm_daily_spend_cap_usd:
        raise ProblemException(
            status=429,
            title="Daily LLM Spend Cap Reached",
            error_code="LLM_SPEND_CAP_EXCEEDED",
            detail="Daily demo LLM budget cap has been reached.",
        )

    if body.trip_id:
        draft_count = db.fetch_one(
            "SELECT COUNT(*)::int AS cnt FROM demo_itinerary_drafts WHERE trip_id = %s::uuid",
            (str(body.trip_id),),
        )
        if draft_count and int(draft_count["cnt"]) >= 2:
            raise ProblemException(
                status=409,
                title="Conflict",
                error_code="DEMO_DRAFT_LIMIT_EXCEEDED",
                detail="Maximum of 2 itinerary drafts allowed per demo trip.",
            )

    tools = GroundedTravelTools(
        db=db,
        valhalla_url=settings.valhalla_url,
        redis_store=redis_store,
    )
    tool_loops = 0

    matched_unit = tools.resolve_admin_unit(prompt_redacted)
    tool_loops += 1

    if not matched_unit:
        raise ProblemException(
            status=422,
            title="Location Clarification Required",
            error_code="UNKNOWN_DESTINATION_REGION",
            detail="Chưa nhận ra nơi bạn muốn đến. Hãy ghi tên tỉnh, thành phố hoặc điểm du lịch, ví dụ Đà Nẵng hay Sa Pa.",
        )

    cache_key: str | None = None
    if redis_store is not None and body.trip_id is None:
        try:
            pub_row = db.fetch_one("SELECT release_id FROM gold_publication WHERE singleton")
            release_ver = pub_row["release_id"] if pub_row and pub_row.get("release_id") else "unpinned"
        except Exception:
            release_ver = "unpinned"
        stay_key = f"{body.stay_lat:.4f},{body.stay_lng:.4f}:{body.free_time_minutes or 0}" if body.stay_lat is not None else "none"
        wish = hashlib.sha256(normalize_vi_text(prompt_redacted).encode("utf-8")).hexdigest()
        cache_key = f"planner:v2:{release_ver}:{matched_unit['unit_code']}:{body.num_days}:{body.transport_mode}:{stay_key}:{wish}"
        try:
            cached = redis_store.get_json(cache_key)
            if isinstance(cached, dict):
                return {**cached, "cache_hit": True}
        except Exception:
            pass

    town = matched_unit.get("town")
    pool = tools.search_gold_destinations(
        admin_unit_code=matched_unit["unit_code"],
        limit=PLANNER_POOL_PER_CATEGORY,
        near=(matched_unit["latitude"], matched_unit["longitude"]) if town else None,
        per_category=True,
    )
    pois = compose_days(
        [poi for poi in pool if can_be_visited(poi)],
        wanted_categories(prompt_redacted),
        body.num_days,
    )
    tool_loops += 1

    if not pois:
        raise ProblemException(
            status=404,
            title="No Verified Gold POIs",
            error_code="NO_GROUNDED_POIS_FOUND",
            detail="No verified Gold POIs matched the requested destination.",
        )

    remaining_seconds = deadline - time.monotonic()
    if remaining_seconds <= 0:
        _record_usage_metric(db, user.user_id, settings.llm_provider, settings.llm_model, 0, 0, 0, 0.0, "TIMEOUT")
        raise ProblemException(
            status=503,
            title="AI Planner Unavailable",
            error_code="AI_UNAVAILABLE",
            detail="AI planner timed out; please use the manual trip builder with verified Gold destinations.",
        )

    try:
        provider_res = call_planner_provider(
            settings=settings,
            prompt_redacted=prompt_redacted,
            pois=pois,
            num_days=body.num_days,
            transport_mode=body.transport_mode,
            timeout_seconds=remaining_seconds,
        )
    except ProviderUnavailableError as exc:
        _record_usage_metric(
            db,
            user.user_id,
            settings.llm_provider,
            settings.llm_model,
            0,
            0,
            0,
            0.0,
            "TIMEOUT" if exc.timed_out else "ERROR",
        )
        raise ProblemException(
            status=503,
            title="AI Planner Unavailable",
            error_code="AI_UNAVAILABLE",
            detail="AI planner is currently unavailable; please use the manual trip builder with verified Gold destinations.",
        ) from exc

    pois_by_id = {str(p["destination_id"]): p for p in pois}
    ordered_pois = [pois_by_id[pid] for pid in provider_res.ordered_destination_ids if pid in pois_by_id]
    if not ordered_pois:
        ordered_pois = list(pois)
    # The model may drop or reorder places, but it must not leave a day empty.
    ordered_pois += [p for p in pois if p not in ordered_pois][: max(0, body.num_days - len(ordered_pois))]
    ordered_pois = split_into_days(ordered_pois, body.num_days)

    feasibility_fn = getattr(tools, "check_opening_hours_feasibility", None)
    if feasibility_fn is not None:
        feasibility = feasibility_fn(ordered_pois, num_days=body.num_days)
        scheduled_stops = feasibility["scheduled_stops"]
    else:
        feasibility = {"feasible": True, "num_days": body.num_days, "scheduled_stops": ordered_pois, "warnings": []}
        scheduled_stops = ordered_pois

    segments: list[dict[str, Any]] = []
    for idx in range(len(scheduled_stops) - 1):
        if tool_loops >= settings.llm_max_tool_loops - 1 or time.monotonic() >= deadline:
            break
        seg = tools.route_segment(
            origin=(float(scheduled_stops[idx]["latitude"]), float(scheduled_stops[idx]["longitude"])),
            dest=(float(scheduled_stops[idx + 1]["latitude"]), float(scheduled_stops[idx + 1]["longitude"])),
            transport_mode=body.transport_mode,
        )
        segments.append(
            {
                "from_destination_id": scheduled_stops[idx]["destination_id"],
                "to_destination_id": scheduled_stops[idx + 1]["destination_id"],
                **seg,
            }
        )
        tool_loops += 1

    plan_b_alternatives: list[dict[str, Any]] = []
    plan_b_fn = getattr(tools, "find_plan_b_alternatives", None)
    if plan_b_fn is not None and scheduled_stops and tool_loops < settings.llm_max_tool_loops - 1 and time.monotonic() < deadline:
        plan_b_alternatives = plan_b_fn(
            destination_id=str(scheduled_stops[0]["destination_id"]),
            exclude_ids=[str(s["destination_id"]) for s in scheduled_stops],
            limit=3,
        )
        tool_loops += 1

    free_time_suggestions: list[dict[str, Any]] = []
    free_time_fn = getattr(tools, "suggest_free_time_near_stay", None)
    if (
        free_time_fn is not None
        and body.stay_lat is not None
        and body.stay_lng is not None
        and tool_loops < settings.llm_max_tool_loops - 1
        and time.monotonic() < deadline
    ):
        free_time_suggestions = free_time_fn(
            stay_lat=body.stay_lat,
            stay_lng=body.stay_lng,
            exclude_ids=[str(s["destination_id"]) for s in scheduled_stops],
            free_minutes=body.free_time_minutes or 120,
            limit=3,
        )
        tool_loops += 1

    dest_ids = [p["destination_id"] for p in scheduled_stops]
    if not tools.validate_itinerary(dest_ids):
        raise ProblemException(
            status=500,
            title="Grounding Verification Failed",
            error_code="GROUNDING_CHECK_FAILED",
            detail="Itinerary validation failed against Gold DB.",
        )
    tool_loops += 1

    routing_degraded = any(
        seg.get("routing_status", "OK") != "OK"
        or bool(seg.get("is_estimated", False))
        or seg.get("routing_engine") != "valhalla"
        for seg in segments
    )
    usage_summary = {
        "provider": provider_res.provider,
        "model_name": provider_res.model_name,
        "prompt_tokens": provider_res.prompt_tokens,
        "completion_tokens": provider_res.completion_tokens,
        "latency_ms": provider_res.latency_ms,
        "estimated_cost_usd": provider_res.estimated_cost_usd,
    }
    itinerary = {
        "status": "PROPOSED",
        "transport_mode": body.transport_mode,
        "num_days": body.num_days,
        "summary": provider_res.summary,
        "resolved_admin_unit": matched_unit,
        "stops": scheduled_stops,
        "route_segments": segments,
        "feasibility": {
            "feasible": feasibility["feasible"],
            "num_days": feasibility["num_days"],
            "warnings": feasibility["warnings"],
        },
        "plan_b_alternatives": plan_b_alternatives,
        "free_time_suggestions": free_time_suggestions,
        "tool_loops_used": tool_loops,
        "routing_status": "ROUTING_UNAVAILABLE" if routing_degraded else "OK",
        "routing_degraded": routing_degraded,
        "routing_error_code": "ROUTING_UNAVAILABLE" if routing_degraded else None,
        "grounded_100_pct": not routing_degraded,
        "usage": usage_summary,
        "cache_hit": False,
    }

    if body.trip_id:
        # Lock only while checking quota and saving, never during external tool calls.
        with db.connection() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT owner_user_id::text AS owner_user_id FROM demo_trips WHERE id = %s::uuid FOR UPDATE", (str(body.trip_id),))
                owner = cur.fetchone()
                if not owner or (owner["owner_user_id"] != user.user_id and user.role not in {"ADMIN", "DATA_ADMIN"}):
                    raise ProblemException(403, "Forbidden", "TRIP_ACCESS_DENIED", "Trip access is required.")
                cur.execute("SELECT COUNT(*)::int AS cnt FROM demo_itinerary_drafts WHERE trip_id = %s::uuid", (str(body.trip_id),))
                if cur.fetchone()["cnt"] >= 2:
                    raise ProblemException(409, "Conflict", "DEMO_DRAFT_LIMIT_EXCEEDED", "Maximum of 2 itinerary drafts allowed per demo trip.")
                cur.execute(
                    "INSERT INTO demo_itinerary_drafts (trip_id, status, itinerary_json) VALUES (%s::uuid, 'PROPOSED', %s::jsonb)",
                    (str(body.trip_id), json.dumps(itinerary, default=str)),
                )
                conn.commit()

    db.execute(
        """
        INSERT INTO agent_conversations (trip_id, user_id, prompt_redacted, response_json, tool_loops_used)
        VALUES (%s, %s::uuid, %s, %s::jsonb, %s)
        """,
        (str(body.trip_id) if body.trip_id else None, user.user_id, prompt_redacted, json.dumps(itinerary, default=str), tool_loops),
    )
    _record_usage_metric(
        db,
        user.user_id,
        provider_res.provider,
        provider_res.model_name,
        provider_res.prompt_tokens,
        provider_res.completion_tokens,
        provider_res.latency_ms,
        provider_res.estimated_cost_usd,
        "SUCCESS",
    )

    if cache_key is not None and redis_store is not None:
        try:
            redis_store.set_json(cache_key, itinerary, ttl_seconds=600)
        except Exception:
            pass

    return itinerary


@router.get("/demo/shared-trips/{shareToken}")
def get_shared_trip(shareToken: str, request: Request) -> dict[str, Any]:
    """Read-only shared demo itinerary endpoint (410 Gone if expired or revoked)."""
    token_hash = hash_api_key(shareToken)
    row = request.app.state.db.fetch_one(
        """
        SELECT
            sl.expires_at,
            sl.revoked_at,
            (sl.expires_at IS NOT NULL AND sl.expires_at <= NOW()) AS is_expired,
            dt.title,
            dt.start_date,
            dt.end_date,
            dt.transport_mode,
            did.status AS draft_status,
            did.itinerary_json
        FROM demo_share_links sl
        JOIN demo_trips dt ON dt.id = sl.trip_id
        JOIN demo_itinerary_drafts did ON did.id = sl.draft_id
        WHERE sl.token_hash = %s
        """,
        (token_hash,),
    )
    if not row:
        raise ProblemException(
            status=404,
            title="Not Found",
            error_code="SHARE_LINK_NOT_FOUND",
            detail="Shared trip link was not found.",
        )
    if row["revoked_at"] is not None or row["is_expired"]:
        raise ProblemException(
            status=410,
            title="Gone",
            error_code="SHARE_LINK_EXPIRED_OR_REVOKED",
            detail="This shared trip link has expired or been revoked.",
        )
    raw_itinerary = row["itinerary_json"]
    if isinstance(raw_itinerary, str):
        try:
            raw_itinerary = json.loads(raw_itinerary)
        except json.JSONDecodeError:
            raw_itinerary = {}

    snapshot_version = 1
    if isinstance(raw_itinerary, dict):
        snapshot_version = max(1, int(raw_itinerary.get("snapshot_version") or 1))
        sanitized_itinerary = {
            k: v
            for k, v in raw_itinerary.items()
            if k not in {"budgets", "expenses", "settlements", "owner_user_id"}
        }
        sanitized_itinerary["title"] = row["title"]
        sanitized_itinerary["start_date"] = str(row["start_date"]) if row["start_date"] is not None else None
        sanitized_itinerary["end_date"] = str(row["end_date"]) if row["end_date"] is not None else None
        sanitized_itinerary["transport_mode"] = row["transport_mode"]
        sanitized_itinerary["snapshot_version"] = snapshot_version
    else:
        sanitized_itinerary = raw_itinerary

    return {
        "title": row["title"],
        "start_date": row["start_date"],
        "end_date": row["end_date"],
        "transport_mode": row["transport_mode"],
        "draft_status": row["draft_status"],
        "snapshot_version": snapshot_version,
        "share_version_policy": "LATEST_SYNCED_DRAFT",
        "expires_at": row["expires_at"],
        "itinerary": sanitized_itinerary,
        "read_only": True,
    }
