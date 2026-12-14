"""FastAPI endpoints for APP-3 Tour Guide Hub & Affiliate Revenue Share (OQ-024)."""

from __future__ import annotations

import json
import secrets
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Depends, Header, Query, Request, Response, status
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field

from app.core.errors import ProblemException
from app.core.security import (
    AuthContext,
    get_current_user,
    get_optional_user,
    hash_api_key,
    require_admin,
    require_tour_guide,
)
from app.modules.guide_affiliate.service import (
    LAST_CLICK_WINDOW_DAYS,
    MIN_PAYOUT_VND,
    SETTLEMENT_CYCLE_DAYS,
    VERIFIED_BADGE_THRESHOLD,
    build_affiliate_redirect_url,
    compute_commission_split,
    detect_self_click,
    fetch_live_shared_by_token_hash,
    hash_client_fingerprint,
)

router = APIRouter(prefix="/api/v1", tags=["Tour Guide Hub & Affiliate (APP-3)"])


class GuideProfileUpsertRequest(BaseModel):
    display_name: str = Field(min_length=2, max_length=120)
    bio: str | None = Field(default=None, max_length=1000)


class ItineraryStopInput(BaseModel):
    destination_id: uuid.UUID
    day_number: int = Field(default=1, ge=1, le=30)
    time_slot: str = Field(default="09:00", max_length=30)
    note: str | None = Field(default=None, max_length=400)


class CreateTemplateRequest(BaseModel):
    province_code: str = Field(min_length=1, max_length=30)
    title: str = Field(min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=1000)
    stops: list[ItineraryStopInput] = Field(min_length=1, max_length=30)
    is_published: bool = True


class CloneTemplateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=200)


class PlanBSwitchRequest(BaseModel):
    stop_index: int = Field(ge=0)
    plan_b_destination_id: uuid.UUID
    reason: str = Field(min_length=2, max_length=300)
    pickup_pin_lat: float | None = Field(default=None, ge=8.0, le=23.5)
    pickup_pin_lng: float | None = Field(default=None, ge=102.0, le=110.0)
    pickup_pin_label: str | None = Field(default=None, max_length=200)
    meeting_time_text: str | None = Field(default=None, max_length=100)


class MicroTourInquiryRequest(BaseModel):
    guide_user_id: uuid.UUID
    province_code: str = Field(min_length=1, max_length=30)
    preferred_date: date
    group_size: int = Field(default=2, ge=1, le=50)
    message: str = Field(min_length=3, max_length=1000)


def _validate_gold_destinations_exist(db: Any, destination_ids: list[str]) -> dict[str, dict[str, Any]]:
    unique_ids = list(dict.fromkeys(destination_ids))
    rows = db.fetch_all(
        """
        SELECT id::text AS destination_id, canonical_name, category, province_code,
               ST_Y(location::geometry) AS latitude, ST_X(location::geometry) AS longitude,
               verification_status, primary_source
        FROM destinations
        WHERE id = ANY(%s::uuid[]) AND serving_active = TRUE
        """,
        (unique_ids,),
    )
    found = {r["destination_id"]: r for r in rows}
    missing = [did for did in unique_ids if did not in found]
    if missing:
        raise ProblemException(
            status=400,
            title="Ungrounded Destination",
            error_code="INVALID_GOLD_DESTINATION",
            detail=f"Destinations not found in Gold DB: {missing}",
        )
    return found


@router.get("/affiliate/links")
def list_affiliate_links(
    request: Request,
    service_group: str | None = Query(default=None, pattern="^(HOTEL|FOOD|ACTIVITY|TRANSPORT)$"),
    destination_id: uuid.UUID | None = Query(default=None),
) -> dict[str, Any]:
    """List active Non-OTA affiliate partner links across 4 service groups with transparency labels."""
    db = request.app.state.db
    filters = ["ap.is_active = TRUE"]
    params: list[Any] = []
    if service_group:
        filters.append("ap.service_group = %s")
        params.append(service_group)

    partners = db.fetch_all(
        f"""
        SELECT ap.id::text AS partner_id, ap.partner_name, ap.service_group,
               ap.base_url, ap.tracking_param_name, ap.default_net_commission_vnd
        FROM affiliate_partners ap
        WHERE {' AND '.join(filters)}
        ORDER BY ap.service_group ASC, ap.partner_name ASC
        """,
        tuple(params),
    )

    items = [
        {
            "partner_id": p["partner_id"],
            "partner_name": p["partner_name"],
            "service_group": p["service_group"],
            "destination_id": str(destination_id) if destination_id else None,
            "disclosure_label": "Liên kết đối tác",
            "price_notice": f"Xem giá thực tế tại [{p['partner_name']}]",
            "non_ota": True,
        }
        for p in partners
    ]
    return {"items": items}


@router.get("/affiliate/redirect")
def redirect_affiliate(
    request: Request,
    partner_id: uuid.UUID = Query(...),
    destination_id: uuid.UUID | None = Query(default=None),
    itinerary_id: uuid.UUID | None = Query(default=None),
    creator_guide_id: uuid.UUID | None = Query(default=None),
    x_session_fingerprint: str | None = Header(default=None),
    user: AuthContext | None = Depends(get_optional_user),
) -> Response:
    """Redirect to partner URL with signed sub_id, anti-self-click check, DB audit & Kafka event."""
    db = request.app.state.db
    partner = db.fetch_one(
        """
        SELECT id::text AS id, partner_name, service_group, base_url,
               tracking_param_name, default_net_commission_vnd, is_active
        FROM affiliate_partners
        WHERE id = %s::uuid
        """,
        (str(partner_id),),
    )
    if not partner or not partner["is_active"]:
        raise ProblemException(
            status=404,
            title="Affiliate Partner Not Found",
            error_code="AFFILIATE_PARTNER_UNAVAILABLE",
            detail="Affiliate partner was not found or is inactive.",
        )

    resolved_guide_id = str(creator_guide_id) if creator_guide_id else None
    if itinerary_id and not resolved_guide_id:
        itin = db.fetch_one(
            "SELECT creator_guide_id::text AS creator_guide_id FROM itinerary_clones_and_live WHERE id = %s::uuid",
            (str(itinerary_id),),
        )
        if itin:
            resolved_guide_id = itin["creator_guide_id"]

    admin_unit_id = None
    if destination_id:
        dest = db.fetch_one(
            "SELECT administrative_unit_id::text AS admin_unit_id FROM destinations WHERE id = %s::uuid",
            (str(destination_id),),
        )
        if dest:
            admin_unit_id = dest["admin_unit_id"]

    is_verified_guide = False
    if resolved_guide_id:
        gp = db.fetch_one(
            "SELECT is_verified_local_guide FROM guide_profiles WHERE user_id = %s::uuid",
            (resolved_guide_id,),
        )
        if gp:
            is_verified_guide = bool(gp["is_verified_local_guide"])

    client_host = request.client.host if request.client else ""
    user_agent = request.headers.get("user-agent", "")
    session_hash = (
        hash_client_fingerprint(x_session_fingerprint, "")
        if x_session_fingerprint
        else hash_client_fingerprint(client_host, user_agent)
    )
    actor_user_id = user.user_id if user else None
    self_click = detect_self_click(
        actor_user_id=actor_user_id,
        creator_guide_id=resolved_guide_id,
    )

    net_commission = int(partner["default_net_commission_vnd"])
    split = compute_commission_split(
        net_commission_vnd=net_commission,
        creator_guide_id=resolved_guide_id,
        is_verified_local_guide=is_verified_guide,
        is_self_click=self_click,
    )

    click_id = f"clk_{uuid.uuid4().hex[:16]}"
    sub_id = f"tm_{partner['service_group'].lower()}_{click_id}"
    now_utc = datetime.now(timezone.utc)
    last_click_expires = now_utc + timedelta(days=LAST_CLICK_WINDOW_DAYS)
    settlement_due = now_utc + timedelta(days=SETTLEMENT_CYCLE_DAYS)

    db.execute(
        """
        INSERT INTO affiliate_click_logs (
            click_id, sub_id, partner_id, service_group, destination_id, admin_unit_id,
            itinerary_id, creator_guide_id, actor_user_id, session_hash, attribution_type,
            is_self_click, last_click_expires_at, settlement_due_at,
            net_commission_vnd, guide_share_pct, guide_share_vnd
        )
        VALUES (%s, %s, %s::uuid, %s, %s::uuid, %s::uuid, %s::uuid, %s::uuid, %s::uuid, %s, %s, %s, %s, %s, %s, %s, %s)
        """,
        (
            click_id,
            sub_id,
            partner["id"],
            partner["service_group"],
            str(destination_id) if destination_id else None,
            admin_unit_id,
            str(itinerary_id) if itinerary_id else None,
            resolved_guide_id,
            actor_user_id,
            session_hash,
            split["attribution_type"],
            self_click,
            last_click_expires,
            settlement_due,
            0 if self_click else net_commission,
            split["guide_share_pct"],
            split["guide_share_vnd"],
        ),
    )

    kafka_bus = getattr(request.app.state, "kafka", None)
    if kafka_bus is not None:
        kafka_bus.publish(
            "affiliate_click_events",
            {
                "event_id": str(uuid.uuid4()),
                "event_time": now_utc.isoformat().replace("+00:00", "Z"),
                "schema_version": "1.0.0",
                "click_id": click_id,
                "sub_id": sub_id,
                "partner_id": partner["id"],
                "service_group": partner["service_group"],
                "destination_id": str(destination_id) if destination_id else None,
                "admin_unit_id": admin_unit_id,
                "attribution_type": split["attribution_type"],
                "creator_guide_id": resolved_guide_id,
                "is_self_click": self_click,
                "session_hash": session_hash,
                "estimated_commission_vnd": 0 if self_click else net_commission,
            },
            key=click_id,
        )

    target_url = build_affiliate_redirect_url(
        base_url=partner["base_url"],
        tracking_param_name=partner["tracking_param_name"],
        sub_id=sub_id,
        creator_guide_id=resolved_guide_id,
    )
    return RedirectResponse(
        url=target_url,
        status_code=status.HTTP_307_TEMPORARY_REDIRECT,
        headers={
            "X-TripMind-Click-Id": click_id,
            "X-TripMind-Sub-Id": sub_id,
            "X-TripMind-Attribution-Type": split["attribution_type"],
            "X-TripMind-Self-Click": "true" if self_click else "false",
            "X-TripMind-Guide-Share-Pct": str(split["guide_share_pct"]),
        },
    )


@router.put("/guide/profile")
def upsert_guide_profile(
    body: GuideProfileUpsertRequest,
    request: Request,
    guide: AuthContext = Depends(require_tour_guide),
) -> dict[str, Any]:
    """Create or update Tour Guide profile (preserving verified badge & commission tier)."""
    row = request.app.state.db.execute_returning(
        """
        INSERT INTO guide_profiles (user_id, display_name, bio)
        VALUES (%s::uuid, %s, %s)
        ON CONFLICT (user_id) DO UPDATE SET
            display_name = EXCLUDED.display_name,
            bio = EXCLUDED.bio,
            updated_at = NOW()
        RETURNING user_id::text AS user_id, display_name, bio, verified_contributions_count,
                  is_verified_local_guide, commission_tier, badge_awarded_at
        """,
        (guide.user_id, body.display_name, body.bio),
    )
    return row or {}


@router.get("/guide/profile/{guideId}")
def get_guide_profile(guideId: uuid.UUID, request: Request) -> dict[str, Any]:
    """Get public Tour Guide profile and Verified Local Guide badge status."""
    row = request.app.state.db.fetch_one(
        """
        SELECT user_id::text AS user_id, display_name, bio, verified_contributions_count,
               is_verified_local_guide, commission_tier, badge_awarded_at
        FROM guide_profiles
        WHERE user_id = %s::uuid
        """,
        (str(guideId),),
    )
    if not row:
        raise ProblemException(
            status=404,
            title="Guide Not Found",
            error_code="GUIDE_PROFILE_NOT_FOUND",
            detail=f"Guide profile {guideId} was not found.",
        )
    return row


@router.post("/guide/profile/{guideId}/verify-contribution")
def verify_guide_contribution(
    guideId: uuid.UUID,
    request: Request,
    _admin: AuthContext = Depends(require_admin),
) -> dict[str, Any]:
    """Approve a verified field contribution and award 'Thổ địa xác thực' (45% tier) at threshold."""
    row = request.app.state.db.execute_returning(
        """
        UPDATE guide_profiles
        SET verified_contributions_count = verified_contributions_count + 1,
            is_verified_local_guide = (verified_contributions_count + 1 >= %s) OR is_verified_local_guide,
            commission_tier = CASE
                WHEN (verified_contributions_count + 1 >= %s) OR is_verified_local_guide THEN 'VERIFIED_45'
                ELSE 'STANDARD_35'
            END,
            badge_awarded_at = COALESCE(
                badge_awarded_at,
                CASE WHEN verified_contributions_count + 1 >= %s THEN NOW() ELSE NULL END
            ),
            updated_at = NOW()
        WHERE user_id = %s::uuid
        RETURNING user_id::text AS user_id, display_name, verified_contributions_count,
                  is_verified_local_guide, commission_tier, badge_awarded_at
        """,
        (VERIFIED_BADGE_THRESHOLD, VERIFIED_BADGE_THRESHOLD, VERIFIED_BADGE_THRESHOLD, str(guideId)),
    )
    if not row:
        raise ProblemException(
            status=404,
            title="Guide Not Found",
            error_code="GUIDE_PROFILE_NOT_FOUND",
            detail=f"Guide profile {guideId} was not found.",
        )
    return row


@router.post("/guide/templates", status_code=status.HTTP_201_CREATED)
def create_guide_template(
    body: CreateTemplateRequest,
    request: Request,
    guide: AuthContext = Depends(require_tour_guide),
) -> dict[str, Any]:
    """Create & publish a Curated Guide Itinerary Template grounded 100% in Gold POIs."""
    db = request.app.state.db
    dest_map = _validate_gold_destinations_exist(db, [str(s.destination_id) for s in body.stops])

    stops_enriched = [
        {
            "stop_index": idx,
            "destination_id": str(s.destination_id),
            "canonical_name": dest_map[str(s.destination_id)]["canonical_name"],
            "category": dest_map[str(s.destination_id)]["category"],
            "day_number": s.day_number,
            "time_slot": s.time_slot,
            "note": s.note,
        }
        for idx, s in enumerate(body.stops)
    ]

    template_id = str(uuid.uuid4())
    row = db.execute_returning(
        """
        INSERT INTO guide_itinerary_templates (id, creator_guide_id, province_code, title, description, stops_json, is_published)
        VALUES (%s::uuid, %s::uuid, %s, %s, %s, %s::jsonb, %s)
        RETURNING id::text AS id, creator_guide_id::text AS creator_guide_id, province_code,
                  title, description, stops_json, is_published, clone_count, created_at
        """,
        (
            template_id,
            guide.user_id,
            body.province_code,
            body.title,
            body.description,
            json.dumps(stops_enriched),
            body.is_published,
        ),
    )
    return row or {"id": template_id}


@router.get("/guide/templates")
def list_guide_templates(
    request: Request,
    province_code: str | None = Query(default=None),
) -> dict[str, Any]:
    """List published Curated Guide Templates with creator badge metadata."""
    filters = ["t.is_published = TRUE"]
    params: list[Any] = []
    if province_code:
        filters.append("t.province_code = %s")
        params.append(province_code)

    rows = request.app.state.db.fetch_all(
        f"""
        SELECT t.id::text AS id, t.creator_guide_id::text AS creator_guide_id,
               COALESCE(gp.display_name, u.display_name) AS creator_name,
               COALESCE(gp.is_verified_local_guide, FALSE) AS is_verified_local_guide,
               t.province_code, t.title, t.description, t.stops_json, t.clone_count, t.created_at
        FROM guide_itinerary_templates t
        JOIN users u ON u.id = t.creator_guide_id
        LEFT JOIN guide_profiles gp ON gp.user_id = t.creator_guide_id
        WHERE {' AND '.join(filters)}
        ORDER BY t.clone_count DESC, t.created_at DESC
        """,
        tuple(params),
    )
    return {"items": rows}


@router.post("/guide/templates/{templateId}/clone", status_code=status.HTTP_201_CREATED)
def clone_guide_template(
    templateId: uuid.UUID,
    request: Request,
    body: CloneTemplateRequest | None = None,
    user: AuthContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Clone a Curated Guide Template while preserving creator_guide_id for OQ-024 attribution."""
    db = request.app.state.db
    tpl = db.fetch_one(
        """
        SELECT id::text AS id, creator_guide_id::text AS creator_guide_id, title, stops_json, is_published
        FROM guide_itinerary_templates
        WHERE id = %s::uuid
        """,
        (str(templateId),),
    )
    if not tpl or not tpl["is_published"]:
        raise ProblemException(
            status=404,
            title="Template Not Found",
            error_code="GUIDE_TEMPLATE_NOT_FOUND",
            detail=f"Published guide template {templateId} was not found.",
        )

    clone_id = str(uuid.uuid4())
    trip_id = str(uuid.uuid4())
    raw_share_token = f"live_{secrets.token_urlsafe(16)}"
    share_token_hash = hash_api_key(raw_share_token)
    clone_title = body.title if body and body.title else tpl["title"]
    tpl_stops = tpl.get("stops_json") or []
    if isinstance(tpl_stops, str):
        tpl_stops = json.loads(tpl_stops)
    max_day = max((max(1, int(s.get("day_number") or 1)) for s in tpl_stops if isinstance(s, dict)), default=1)
    start_d = datetime.now(timezone(timedelta(hours=7))).date()
    end_d = start_d + timedelta(days=max_day - 1)

    with db.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO itinerary_clones_and_live (
                    id, template_id, creator_guide_id, owner_user_id, title,
                    version, is_live, active_stops_json, share_token_hash
                )
                VALUES (%s::uuid, %s::uuid, %s::uuid, %s::uuid, %s, 1, TRUE, %s::jsonb, %s)
                RETURNING id::text AS id, template_id::text AS template_id,
                          creator_guide_id::text AS creator_guide_id, owner_user_id::text AS owner_user_id,
                          title, version, is_live, active_stops_json, created_at
                """,
                (
                    clone_id,
                    tpl["id"],
                    tpl["creator_guide_id"],
                    user.user_id,
                    clone_title,
                    json.dumps(tpl_stops),
                    share_token_hash,
                ),
            )
            cloned = cur.fetchone()
            cur.execute(
                """
                INSERT INTO demo_trips (id, owner_user_id, title, start_date, end_date, transport_mode)
                VALUES (%s::uuid, %s::uuid, %s, %s, %s, 'CAR')
                """,
                (trip_id, user.user_id, clone_title[:200], start_d, end_d),
            )
            day_orders: dict[int, int] = {}
            for stop in tpl_stops:
                if not isinstance(stop, dict) or not stop.get("destination_id"):
                    continue
                day_num = max(1, int(stop.get("day_number") or 1))
                day_orders[day_num] = day_orders.get(day_num, 0) + 1
                cur.execute(
                    """
                    INSERT INTO trip_stops (trip_id, destination_id, day_number, stop_order, planned_time, duration_minutes, note)
                    VALUES (%s::uuid, %s::uuid, %s, %s, %s, %s, %s)
                    """,
                    (
                        trip_id,
                        str(stop["destination_id"]),
                        day_num,
                        day_orders[day_num],
                        (stop.get("time_slot") or "09:00")[:20],
                        60,
                        stop.get("note"),
                    ),
                )
            cur.execute(
                "UPDATE guide_itinerary_templates SET clone_count = clone_count + 1, updated_at = NOW() WHERE id = %s::uuid",
                (tpl["id"],),
            )
            conn.commit()

    return {
        **(cloned or {}),
        "trip_id": trip_id,
        "share_token": raw_share_token,
        "share_url": f"/shared/{raw_share_token}",
    }


@router.post("/guide/live-itineraries/{itineraryId}/plan-b")
def switch_live_plan_b(
    itineraryId: uuid.UUID,
    body: PlanBSwitchRequest,
    request: Request,
    user: AuthContext = Depends(get_current_user),
) -> dict[str, Any]:
    """One-tap Plan B stop swap & pickup pin sync on Live Itinerary (increments version)."""
    db = request.app.state.db
    itin = db.fetch_one(
        """
        SELECT id::text AS id, creator_guide_id::text AS creator_guide_id, owner_user_id::text AS owner_user_id,
               version, active_stops_json, plan_b_history_json
        FROM itinerary_clones_and_live
        WHERE id = %s::uuid
        """,
        (str(itineraryId),),
    )
    if not itin:
        raise ProblemException(
            status=404,
            title="Live Itinerary Not Found",
            error_code="LIVE_ITINERARY_NOT_FOUND",
            detail=f"Live itinerary {itineraryId} was not found.",
        )

    if user.user_id not in {itin["creator_guide_id"], itin["owner_user_id"]} and user.role not in {"ADMIN", "DATA_ADMIN"}:
        raise ProblemException(
            status=403,
            title="Forbidden",
            error_code="LIVE_ITINERARY_ACCESS_DENIED",
            detail="Only the creator guide, itinerary owner, or admin can push Plan B updates.",
        )

    stops = list(itin["active_stops_json"] or [])
    if body.stop_index >= len(stops):
        raise ProblemException(
            status=400,
            title="Invalid Stop Index",
            error_code="INVALID_STOP_INDEX",
            detail=f"stop_index {body.stop_index} out of bounds for {len(stops)} stops.",
        )

    plan_b_dest_id = str(body.plan_b_destination_id)
    dest_map = _validate_gold_destinations_exist(db, [plan_b_dest_id])
    new_dest = dest_map[plan_b_dest_id]

    previous_stop = dict(stops[body.stop_index])
    stops[body.stop_index] = {
        **previous_stop,
        "destination_id": plan_b_dest_id,
        "canonical_name": new_dest["canonical_name"],
        "category": new_dest["category"],
        "switched_to_plan_b": True,
        "plan_b_reason": body.reason,
    }

    history = list(itin["plan_b_history_json"] or [])
    history.append(
        {
            "from_version": int(itin["version"]),
            "to_version": int(itin["version"]) + 1,
            "stop_index": body.stop_index,
            "previous_destination_id": previous_stop.get("destination_id"),
            "new_destination_id": plan_b_dest_id,
            "reason": body.reason,
            "switched_at": datetime.now(timezone.utc).isoformat(),
        }
    )

    updated = db.execute_returning(
        """
        UPDATE itinerary_clones_and_live
        SET version = version + 1,
            is_live = TRUE,
            active_stops_json = %s::jsonb,
            plan_b_history_json = %s::jsonb,
            pickup_pin_lat = COALESCE(%s, pickup_pin_lat),
            pickup_pin_lng = COALESCE(%s, pickup_pin_lng),
            pickup_pin_label = COALESCE(%s, pickup_pin_label),
            meeting_time_text = COALESCE(%s, meeting_time_text),
            updated_at = NOW()
        WHERE id = %s::uuid
        RETURNING id::text AS id, creator_guide_id::text AS creator_guide_id,
                  title, version, is_live, active_stops_json, plan_b_history_json,
                  pickup_pin_lat, pickup_pin_lng, pickup_pin_label, meeting_time_text, updated_at
        """,
        (
            json.dumps(stops),
            json.dumps(history),
            body.pickup_pin_lat,
            body.pickup_pin_lng,
            body.pickup_pin_label,
            body.meeting_time_text,
            str(itineraryId),
        ),
    )
    return updated or {}


@router.get("/guide/live-itineraries/{itineraryId}")
def get_live_itinerary(
    itineraryId: uuid.UUID, request: Request, user: AuthContext = Depends(get_current_user)
) -> dict[str, Any]:
    """Fetch current Live Itinerary state (real-time version, Plan B stops & pickup pin)."""
    row = request.app.state.db.fetch_one(
        """
        SELECT id::text AS id, template_id::text AS template_id,
               creator_guide_id::text AS creator_guide_id, owner_user_id::text AS owner_user_id,
               title, version, is_live, active_stops_json, plan_b_history_json,
               pickup_pin_lat, pickup_pin_lng, pickup_pin_label, meeting_time_text, updated_at
        FROM itinerary_clones_and_live
        WHERE id = %s::uuid
        """,
        (str(itineraryId),),
    )
    if not row:
        raise ProblemException(
            status=404,
            title="Live Itinerary Not Found",
            error_code="LIVE_ITINERARY_NOT_FOUND",
            detail=f"Live itinerary {itineraryId} was not found.",
        )
    if user.user_id not in {row["owner_user_id"], row["creator_guide_id"]} and user.role not in {"ADMIN", "DATA_ADMIN"}:
        raise ProblemException(403, "Forbidden", "LIVE_ITINERARY_ACCESS_DENIED", "Live itinerary access is required.")
    return row


@router.delete("/guide/live-itineraries/{itineraryId}/share", status_code=status.HTTP_204_NO_CONTENT)
def revoke_live_share(itineraryId: uuid.UUID, request: Request, user: AuthContext = Depends(get_current_user)) -> Response:
    """Revoke a live token while retaining its hash so old links return Gone."""
    get_live_itinerary(itineraryId, request, user)
    request.app.state.db.execute(
        "UPDATE itinerary_clones_and_live SET share_revoked_at = COALESCE(share_revoked_at, NOW()) WHERE id = %s::uuid",
        (str(itineraryId),),
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/guide/live-shared/{shareToken}")
def get_live_shared_itinerary(shareToken: str, request: Request) -> dict[str, Any]:
    """Traveler live-sync read view using the cloned itinerary's share_token."""
    token_hash = hash_api_key(shareToken)
    row = fetch_live_shared_by_token_hash(request.app.state.db, token_hash)
    if not row:
        raise ProblemException(
            status=404,
            title="Shared Live Itinerary Not Found",
            error_code="LIVE_SHARE_NOT_FOUND",
            detail="Live shared itinerary link was not found.",
        )
    if row.get("share_revoked_at") is not None or row.get("is_expired"):
        raise ProblemException(410, "Gone", "LIVE_SHARE_EXPIRED_OR_REVOKED", "Live shared itinerary link is expired or revoked.")

    active_stops = list(row.get("active_stops_json") or [])
    dest_ids = [str(s["destination_id"]) for s in active_stops if isinstance(s, dict) and s.get("destination_id")]
    if dest_ids:
        dest_rows = request.app.state.db.fetch_all(
            """
            SELECT id::text AS id, canonical_name, category,
                   ST_Y(location::geometry) AS latitude,
                   ST_X(location::geometry) AS longitude,
                   province_code, data_quality_score
            FROM destinations
            WHERE id::text = ANY(%s)
            """,
            (dest_ids,),
        )
        dest_by_id = {d["id"]: d for d in dest_rows}
        hydrated = []
        for s in active_stops:
            if not isinstance(s, dict):
                continue
            d = dest_by_id.get(str(s.get("destination_id") or ""))
            if d:
                hydrated.append({
                    **s,
                    "canonical_name": s.get("canonical_name") or d["canonical_name"],
                    "category": s.get("category") or d["category"],
                    "latitude": d["latitude"],
                    "longitude": d["longitude"],
                    "province_code": d["province_code"],
                    "data_quality_score": d["data_quality_score"],
                })
            else:
                hydrated.append(s)
        row["active_stops_json"] = hydrated

    return {key: value for key, value in {**row, "read_only": True}.items() if key not in {"owner_user_id", "share_revoked_at", "is_expired"}}


@router.post("/guide/micro-tour-inquiries", status_code=status.HTTP_201_CREATED)
def create_micro_tour_inquiry(
    body: MicroTourInquiryRequest,
    request: Request,
    user: AuthContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Submit a Non-OTA micro-tour contact inquiry to a Tour Guide (no payment/checkout)."""
    db = request.app.state.db
    guide_row = db.fetch_one(
        "SELECT user_id::text AS user_id FROM guide_profiles WHERE user_id = %s::uuid",
        (str(body.guide_user_id),),
    )
    if not guide_row:
        raise ProblemException(
            status=404,
            title="Guide Not Found",
            error_code="GUIDE_PROFILE_NOT_FOUND",
            detail=f"Guide profile {body.guide_user_id} was not found.",
        )

    inquiry_id = str(uuid.uuid4())
    row = db.execute_returning(
        """
        INSERT INTO micro_tour_inquiries (id, guide_user_id, traveler_user_id, province_code, preferred_date, group_size, message)
        VALUES (%s::uuid, %s::uuid, %s::uuid, %s, %s, %s, %s)
        RETURNING id::text AS id, guide_user_id::text AS guide_user_id,
                  traveler_user_id::text AS traveler_user_id, province_code,
                  preferred_date, group_size, message, status, created_at
        """,
        (
            inquiry_id,
            str(body.guide_user_id),
            user.user_id,
            body.province_code,
            body.preferred_date,
            body.group_size,
            body.message,
        ),
    )
    return {
        **(row or {"id": inquiry_id}),
        "non_ota": True,
        "non_ota_notice": "Yeu cau ket noi truc tiep voi HDV (Non-OTA, khong thu phi qua san).",
    }


@router.get("/guide/commission-summary")
def get_guide_commission_summary(
    request: Request,
    guide: AuthContext = Depends(require_tour_guide),
) -> dict[str, Any]:
    """Return OQ-024 commission summary by 4 service groups, excluding 100% of self-clicks."""
    db = request.app.state.db
    profile = db.fetch_one(
        """
        SELECT is_verified_local_guide, commission_tier, verified_contributions_count
        FROM guide_profiles
        WHERE user_id = %s::uuid
        """,
        (guide.user_id,),
    )
    is_verified = bool(profile["is_verified_local_guide"]) if profile else False
    tier = profile["commission_tier"] if profile else "STANDARD_35"

    rows = db.fetch_all(
        """
        SELECT service_group,
               COUNT(*) FILTER (WHERE is_self_click = FALSE)::int AS valid_clicks,
               COUNT(*) FILTER (WHERE is_self_click = TRUE)::int AS blocked_self_clicks,
               COALESCE(SUM(net_commission_vnd) FILTER (WHERE is_self_click = FALSE), 0)::bigint AS net_commission_vnd,
               COALESCE(SUM(guide_share_vnd) FILTER (WHERE is_self_click = FALSE), 0)::bigint AS guide_share_vnd
        FROM affiliate_click_logs
        WHERE creator_guide_id = %s::uuid
        GROUP BY service_group
        ORDER BY service_group ASC
        """,
        (guide.user_id,),
    )

    total_valid_clicks = sum(int(r["valid_clicks"]) for r in rows)
    total_blocked_self_clicks = sum(int(r["blocked_self_clicks"]) for r in rows)
    total_guide_share_vnd = sum(int(r["guide_share_vnd"]) for r in rows)

    return {
        "guide_user_id": guide.user_id,
        "is_verified_local_guide": is_verified,
        "commission_tier": tier,
        "share_rate_pct": 45 if is_verified else 35,
        "attribution_window_days": LAST_CLICK_WINDOW_DAYS,
        "settlement_cycle": "T+45 (chi tra ngay 15 thang ke tiep)",
        "min_payout_vnd": MIN_PAYOUT_VND,
        "payout_eligible": total_guide_share_vnd >= MIN_PAYOUT_VND,
        "total_valid_clicks": total_valid_clicks,
        "total_blocked_self_clicks": total_blocked_self_clicks,
        "total_guide_share_vnd": total_guide_share_vnd,
        "by_service_group": rows,
    }
