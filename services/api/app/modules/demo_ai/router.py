"""Thin AI Travel Planner Demo & Read-only ShareLink endpoints."""

from __future__ import annotations

import json
import uuid
from typing import Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from app.core.config import Settings, get_settings
from app.core.errors import ProblemException
from app.core.pii import redact_pii_text
from app.core.security import AuthContext, get_current_user, hash_api_key
from app.modules.demo_ai.tools import GroundedTravelTools
from app.modules.trips.router import _get_owned_trip

router = APIRouter(prefix="/api/v1", tags=["Thin AI Demo"])


class AgentPlanRequest(BaseModel):
    trip_id: uuid.UUID | None = None
    prompt: str = Field(min_length=2, max_length=1000)
    transport_mode: str = Field(default="CAR", pattern="^(CAR|MOTORCYCLE|WALKING)$")


@router.post("/demo/agent/plan")
def run_thin_ai_plan(
    body: AgentPlanRequest,
    request: Request,
    user: AuthContext = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Plan a grounded demo itinerary using Gold POIs + Valhalla (no hallucination)."""
    db = request.app.state.db
    prompt_redacted = redact_pii_text(body.prompt) or ""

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
        redis_store=getattr(request.app.state, "redis", None),
    )
    tool_loops = 0

    matched_unit = tools.resolve_admin_unit(prompt_redacted)
    tool_loops += 1

    pois = tools.search_gold_destinations(
        admin_unit_code=matched_unit["unit_code"] if matched_unit else None,
        limit=4,
    )
    tool_loops += 1

    if not pois:
        raise ProblemException(
            status=404,
            title="No Verified Gold POIs",
            error_code="NO_GROUNDED_POIS_FOUND",
            detail="No verified Gold POIs matched the requested destination.",
        )

    segments: list[dict[str, Any]] = []
    for idx in range(len(pois) - 1):
        if tool_loops >= settings.llm_max_tool_loops:
            break
        seg = tools.route_segment(
            origin=(float(pois[idx]["latitude"]), float(pois[idx]["longitude"])),
            dest=(float(pois[idx + 1]["latitude"]), float(pois[idx + 1]["longitude"])),
            transport_mode=body.transport_mode,
        )
        segments.append(
            {
                "from_destination_id": pois[idx]["destination_id"],
                "to_destination_id": pois[idx + 1]["destination_id"],
                **seg,
            }
        )
        tool_loops += 1

    dest_ids = [p["destination_id"] for p in pois]
    if not tools.validate_itinerary(dest_ids):
        raise ProblemException(
            status=500,
            title="Grounding Verification Failed",
            error_code="GROUNDING_CHECK_FAILED",
            detail="Itinerary validation failed against Gold DB.",
        )
    tool_loops += 1

    itinerary = {
        "status": "PROPOSED",
        "transport_mode": body.transport_mode,
        "resolved_admin_unit": matched_unit,
        "stops": pois,
        "route_segments": segments,
        "tool_loops_used": tool_loops,
        "grounded_100_pct": True,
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
    db.execute(
        """
        INSERT INTO llm_usage_metrics (user_id, provider, model_name, prompt_tokens, completion_tokens, latency_ms, estimated_cost_usd, status)
        VALUES (%s::uuid, %s, %s, %s, %s, %s, %s, 'SUCCESS')
        """,
        (user.user_id, settings.llm_provider, "grounded-planner-v1", len(prompt_redacted) // 4, 120, 45, 0.0),
    )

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
    return {
        "title": row["title"],
        "start_date": row["start_date"],
        "end_date": row["end_date"],
        "transport_mode": row["transport_mode"],
        "draft_status": row["draft_status"],
        "itinerary": row["itinerary_json"],
        "read_only": True,
    }
