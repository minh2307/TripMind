"""FastAPI endpoints for APP-3 Tour Guide Hub & Affiliate Revenue Share (OQ-024)."""

from __future__ import annotations

import json
import secrets
import time
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Any, Iterator

from fastapi import APIRouter, Depends, Header, Query, Request, Response, status
from fastapi.responses import JSONResponse, RedirectResponse, StreamingResponse
from pydantic import BaseModel, Field

from app.core.config import get_settings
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
    AFFILIATE_SPAM_WINDOW_SECONDS,
    LAST_CLICK_WINDOW_DAYS,
    MIN_PAYOUT_VND,
    SETTLEMENT_CYCLE_DAYS,
    VERIFIED_BADGE_THRESHOLD,
    build_affiliate_redirect_url,
    compute_commission_split,
    compute_payout_schedule,
    detect_self_click,
    fetch_live_shared_by_token_hash,
    hash_client_fingerprint,
    select_last_click_attribution,
    sign_affiliate_context,
    sign_sub_id,
    validate_inquiry_status_transition,
    verify_affiliate_context,
)

router = APIRouter(prefix="/api/v1", tags=["Tour Guide Hub & Affiliate (APP-3)"])


class GuideProfileUpsertRequest(BaseModel):
    display_name: str = Field(min_length=2, max_length=120)
    bio: str | None = Field(default=None, max_length=1000)


class VerifyContributionRequest(BaseModel):
    contribution_id: str | None = Field(default=None, min_length=1, max_length=160)
    source_type: str = Field(default="QUARANTINE_REPLAY", min_length=1, max_length=40)


class RevokeContributionRequest(BaseModel):
    reason: str = Field(default="Revoked by admin review", min_length=2, max_length=500)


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
    expected_version: int | None = Field(default=None, ge=1)


class ChecklistItemInput(BaseModel):
    label: str = Field(min_length=1, max_length=200)
    done: bool = False


class LiveStatePatchRequest(BaseModel):
    pickup_pin_lat: float | None = Field(default=None, ge=8.0, le=23.5)
    pickup_pin_lng: float | None = Field(default=None, ge=102.0, le=110.0)
    pickup_pin_label: str | None = Field(default=None, max_length=200)
    meeting_time_text: str | None = Field(default=None, max_length=100)
    checklist: list[ChecklistItemInput] | None = Field(default=None, max_length=50)
    meeting_reminder_text: str | None = Field(default=None, max_length=400)
    meeting_reminder_at: datetime | None = None
    expected_version: int | None = Field(default=None, ge=1)


class MicroTourInquiryRequest(BaseModel):
    guide_user_id: uuid.UUID
    province_code: str = Field(min_length=1, max_length=30)
    preferred_date: date
    group_size: int = Field(default=2, ge=1, le=50)
    message: str = Field(min_length=3, max_length=1000)


class InquiryStatusUpdateRequest(BaseModel):
    status: str = Field(pattern="^(PENDING|CONTACTED|ACCEPTED|DECLINED)$")
    note: str | None = Field(default=None, max_length=1000)


class ConversionReconcileRequest(BaseModel):
    external_conversion_id: str = Field(min_length=2, max_length=160)
    partner_id: uuid.UUID
    click_id: str | None = Field(default=None, max_length=120)
    sub_id: str | None = Field(default=None, max_length=160)
    converted_at: datetime
    gross_booking_vnd: int = Field(default=0, ge=0)
    net_commission_vnd: int = Field(ge=0)
    reconciliation_source: str = Field(default="partner_fixture", max_length=120)


class PayoutScheduleRequest(BaseModel):
    guide_user_id: uuid.UUID
    payout_month: str = Field(pattern=r"^\d{4}-\d{2}$")


def _signing_secret(request: Request) -> str:
    settings = getattr(request.app.state, "settings", None) or get_settings()
    return str(settings.jwt_secret_key)


def _redis_get(redis_client: Any, key: str) -> str | None:
    if redis_client is None:
        return None
    try:
        if hasattr(redis_client, "get_str"):
            value = redis_client.get_str(key)
        elif hasattr(redis_client, "get"):
            value = redis_client.get(key)
        else:
            return None
        if isinstance(value, bytes):
            return value.decode("utf-8")
        return str(value) if value is not None else None
    except Exception:
        return None


def _redis_set(redis_client: Any, key: str, value: str, *, ex: int | None = None, nx: bool = False) -> bool:
    if redis_client is None:
        return True
    try:
        if hasattr(redis_client, "set_str"):
            return bool(redis_client.set_str(key, value, ttl_seconds=ex, nx=nx))
        if hasattr(redis_client, "set"):
            result = redis_client.set(key, value, ex=ex, nx=nx)
            return bool(result) if nx else True
        return True
    except Exception:
        return True


def _record_guide_session(request: Request, user: AuthContext | None, session_hash: str) -> None:
    if user and user.role == "TOUR_GUIDE":
        redis_client = getattr(request.app.state, "redis", None)
        _redis_set(redis_client, f"affiliate:guide_session:{user.user_id}", session_hash, ex=86_400 * 7)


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


def _hydrate_live_stops(db: Any, row: dict[str, Any]) -> dict[str, Any]:
    active_stops = list(row.get("active_stops_json") or [])
    dest_ids = [str(s["destination_id"]) for s in active_stops if isinstance(s, dict) and s.get("destination_id")]
    if dest_ids:
        dest_rows = db.fetch_all(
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
                hydrated.append(
                    {
                        **s,
                        "canonical_name": s.get("canonical_name") or d["canonical_name"],
                        "category": s.get("category") or d["category"],
                        "latitude": d["latitude"],
                        "longitude": d["longitude"],
                        "province_code": d["province_code"],
                        "data_quality_score": d["data_quality_score"],
                    }
                )
            else:
                hydrated.append(s)
        row["active_stops_json"] = hydrated
    return {
        key: value
        for key, value in {**row, "read_only": True}.items()
        if key not in {"owner_user_id", "share_revoked_at", "is_expired", "share_token_hash"}
    }


def _recompute_guide_badge(db: Any, guide_id: str) -> dict[str, Any] | None:
    count_row = db.fetch_one(
        """
        SELECT COUNT(*)::int AS cnt
        FROM guide_verified_contributions
        WHERE guide_user_id = %s::uuid AND status = 'APPROVED'
        """,
        (guide_id,),
    )
    approved_count = int((count_row or {}).get("cnt") or 0)
    is_verified = approved_count >= VERIFIED_BADGE_THRESHOLD
    tier = "VERIFIED_45" if is_verified else "STANDARD_35"
    return db.execute_returning(
        """
        UPDATE guide_profiles
        SET verified_contributions_count = %s,
            is_verified_local_guide = %s,
            commission_tier = %s,
            badge_awarded_at = CASE WHEN %s THEN COALESCE(badge_awarded_at, NOW()) ELSE NULL END,
            updated_at = NOW()
        WHERE user_id = %s::uuid
        RETURNING user_id::text AS user_id, display_name, verified_contributions_count,
                  is_verified_local_guide, commission_tier, badge_awarded_at
        """,
        (approved_count, is_verified, tier, is_verified, guide_id),
    )


@router.get("/affiliate/links")
def list_affiliate_links(
    request: Request,
    service_group: str | None = Query(default=None, pattern="^(HOTEL|FOOD|ACTIVITY|TRANSPORT)$"),
    destination_id: uuid.UUID | None = Query(default=None),
    itinerary_id: uuid.UUID | None = Query(default=None),
) -> dict[str, Any]:
    """List active Non-OTA affiliate partner links with per-POI URLs and signed creator context."""
    db = request.app.state.db
    secret = _signing_secret(request)
    creator_guide_id: str | None = None
    if itinerary_id:
        itin = db.fetch_one(
            "SELECT creator_guide_id::text AS creator_guide_id FROM itinerary_clones_and_live WHERE id = %s::uuid",
            (str(itinerary_id),),
        )
        if itin and itin.get("creator_guide_id"):
            creator_guide_id = str(itin["creator_guide_id"])

    items: list[dict[str, Any]] = []
    if destination_id:
        link_filters = ["al.is_active = TRUE", "ap.is_active = TRUE", "al.destination_id = %s::uuid"]
        link_params: list[Any] = [str(destination_id)]
        if service_group:
            link_filters.append("al.service_group = %s")
            link_params.append(service_group)
        poi_links = db.fetch_all(
            f"""
            SELECT al.id::text AS link_id, al.partner_id::text AS partner_id, ap.partner_name,
                   al.service_group, al.destination_id::text AS destination_id,
                   al.target_url, al.label, ap.tracking_param_name, ap.default_net_commission_vnd
            FROM affiliate_links al
            JOIN affiliate_partners ap ON ap.id = al.partner_id
            WHERE {' AND '.join(link_filters)}
            ORDER BY al.service_group ASC, ap.partner_name ASC
            """,
            tuple(link_params),
        )
        for p in poi_links:
            ctx = sign_affiliate_context(
                secret=secret,
                partner_id=p["partner_id"],
                destination_id=str(destination_id),
                itinerary_id=str(itinerary_id) if itinerary_id else None,
                creator_guide_id=creator_guide_id,
            )
            items.append(
                {
                    "link_id": p["link_id"],
                    "partner_id": p["partner_id"],
                    "partner_name": p["partner_name"],
                    "service_group": p["service_group"],
                    "destination_id": str(destination_id),
                    "itinerary_id": str(itinerary_id) if itinerary_id else None,
                    "creator_guide_id": creator_guide_id,
                    "target_url": p["target_url"],
                    "label": p.get("label"),
                    "context_token": ctx,
                    "disclosure_label": "Liên kết đối tác",
                    "price_notice": f"Xem giá thực tế tại [{p['partner_name']}]",
                    "non_ota": True,
                }
            )

    if not items:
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
        for p in partners:
            ctx = sign_affiliate_context(
                secret=secret,
                partner_id=p["partner_id"],
                destination_id=str(destination_id) if destination_id else None,
                itinerary_id=str(itinerary_id) if itinerary_id else None,
                creator_guide_id=creator_guide_id,
            )
            items.append(
                {
                    "partner_id": p["partner_id"],
                    "partner_name": p["partner_name"],
                    "service_group": p["service_group"],
                    "destination_id": str(destination_id) if destination_id else None,
                    "itinerary_id": str(itinerary_id) if itinerary_id else None,
                    "creator_guide_id": creator_guide_id,
                    "target_url": p.get("base_url"),
                    "context_token": ctx,
                    "disclosure_label": "Liên kết đối tác",
                    "price_notice": f"Xem giá thực tế tại [{p['partner_name']}]",
                    "non_ota": True,
                }
            )
    return {"items": items}


@router.get("/affiliate/redirect", responses={
    200: {"description": "Tracked partner URL when Accept is application/json",
          "content": {"application/json": {"schema": {"type": "object", "required": ["url"],
                                                       "properties": {"url": {"type": "string", "format": "uri"}}}}}},
    307: {"description": "Redirect to the tracked partner URL"},
})
def redirect_affiliate(
    request: Request,
    partner_id: uuid.UUID = Query(...),
    destination_id: uuid.UUID | None = Query(default=None),
    itinerary_id: uuid.UUID | None = Query(default=None),
    creator_guide_id: uuid.UUID | None = Query(default=None),
    context_token: str | None = Query(default=None),
    x_session_fingerprint: str | None = Header(default=None),
    user: AuthContext | None = Depends(get_optional_user),
) -> Response:
    """Redirect to partner URL with signed context/sub_id, anti-self-click, spam dedup & DB audit."""
    db = request.app.state.db
    redis_client = getattr(request.app.state, "redis", None)
    secret = _signing_secret(request)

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

    context_verified = False
    resolved_guide_id: str | None = None
    resolved_dest_id = str(destination_id) if destination_id else None
    resolved_itin_id = str(itinerary_id) if itinerary_id else None

    if context_token is not None:
        verified = verify_affiliate_context(secret, context_token)
        if verified is None:
            raise ProblemException(
                status=400,
                title="Invalid Affiliate Context",
                error_code="INVALID_AFFILIATE_CONTEXT",
                detail="Affiliate context token is invalid or tampered.",
            )
        if str(verified.get("partner_id")) != str(partner_id):
            raise ProblemException(
                status=403,
                title="Affiliate Context Mismatch",
                error_code="AFFILIATE_CONTEXT_MISMATCH",
                detail="partner_id does not match signed affiliate context.",
            )
        ctx_guide = verified.get("creator_guide_id")
        ctx_dest = verified.get("destination_id")
        ctx_itin = verified.get("itinerary_id")
        if creator_guide_id and str(creator_guide_id) != str(ctx_guide or ""):
            raise ProblemException(
                status=403,
                title="Affiliate Context Mismatch",
                error_code="AFFILIATE_CONTEXT_MISMATCH",
                detail="creator_guide_id does not match signed affiliate context.",
            )
        if destination_id and ctx_dest and str(destination_id) != str(ctx_dest):
            raise ProblemException(
                status=403,
                title="Affiliate Context Mismatch",
                error_code="AFFILIATE_CONTEXT_MISMATCH",
                detail="destination_id does not match signed affiliate context.",
            )
        if itinerary_id and ctx_itin and str(itinerary_id) != str(ctx_itin):
            raise ProblemException(
                status=403,
                title="Affiliate Context Mismatch",
                error_code="AFFILIATE_CONTEXT_MISMATCH",
                detail="itinerary_id does not match signed affiliate context.",
            )
        resolved_guide_id = str(ctx_guide) if ctx_guide else None
        resolved_dest_id = str(ctx_dest) if ctx_dest else resolved_dest_id
        resolved_itin_id = str(ctx_itin) if ctx_itin else resolved_itin_id
        context_verified = True
    elif itinerary_id is not None:
        itin = db.fetch_one(
            "SELECT creator_guide_id::text AS creator_guide_id FROM itinerary_clones_and_live WHERE id = %s::uuid",
            (str(itinerary_id),),
        )
        if itin and itin.get("creator_guide_id"):
            resolved_guide_id = str(itin["creator_guide_id"])
            context_verified = True
        if creator_guide_id and str(creator_guide_id) != str(resolved_guide_id or ""):
            raise ProblemException(
                status=403,
                title="Affiliate Context Mismatch",
                error_code="AFFILIATE_CONTEXT_MISMATCH",
                detail="creator_guide_id does not match itinerary creator.",
            )
    elif creator_guide_id is not None:
        raise ProblemException(
            status=403,
            title="Creator Override Forbidden",
            error_code="AFFILIATE_CREATOR_OVERRIDE_FORBIDDEN",
            detail="creator_guide_id must be resolved by server context_token or itinerary_id.",
        )

    target_base_url = partner["base_url"]
    if resolved_dest_id:
        poi_link = db.fetch_one(
            """
            SELECT target_url, service_group
            FROM affiliate_links
            WHERE partner_id = %s::uuid AND destination_id = %s::uuid AND is_active = TRUE
            LIMIT 1
            """,
            (str(partner_id), resolved_dest_id),
        )
        if poi_link and poi_link.get("target_url"):
            target_base_url = str(poi_link["target_url"])

    admin_unit_id = None
    if resolved_dest_id:
        dest = db.fetch_one(
            "SELECT administrative_unit_id::text AS admin_unit_id FROM destinations WHERE id = %s::uuid",
            (resolved_dest_id,),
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
    _record_guide_session(request, user, session_hash)

    guide_session_hash = _redis_get(redis_client, f"affiliate:guide_session:{resolved_guide_id}") if resolved_guide_id else None
    self_click = detect_self_click(
        actor_user_id=actor_user_id,
        creator_guide_id=resolved_guide_id,
        session_hash=session_hash,
        guide_session_hash=guide_session_hash,
    )

    dedup_key = f"affiliate:click_dedup:{partner['id']}:{resolved_dest_id or 'none'}:{session_hash}"
    is_spam = False
    if not self_click and not _redis_set(redis_client, dedup_key, "1", ex=AFFILIATE_SPAM_WINDOW_SECONDS, nx=True):
        is_spam = True

    net_commission = int(partner["default_net_commission_vnd"])
    split = compute_commission_split(
        net_commission_vnd=net_commission,
        creator_guide_id=resolved_guide_id,
        is_verified_local_guide=is_verified_guide,
        is_self_click=self_click,
        is_spam=is_spam,
    )
    zero_commission = self_click or is_spam

    click_id = f"clk_{uuid.uuid4().hex[:16]}"
    sub_id = sign_sub_id(secret, partner["service_group"], click_id)
    now_utc = datetime.now(timezone.utc)
    last_click_expires = now_utc + timedelta(days=LAST_CLICK_WINDOW_DAYS)
    settlement_due = now_utc + timedelta(days=SETTLEMENT_CYCLE_DAYS)

    db.execute(
        """
        INSERT INTO affiliate_click_logs (
            click_id, sub_id, partner_id, service_group, destination_id, admin_unit_id,
            itinerary_id, creator_guide_id, actor_user_id, session_hash, attribution_type,
            is_self_click, is_spam, excluded_reason, context_verified,
            last_click_expires_at, settlement_due_at,
            net_commission_vnd, guide_share_pct, guide_share_vnd
        )
        VALUES (
            %s, %s, %s::uuid, %s, %s::uuid, %s::uuid,
            %s::uuid, %s::uuid, %s::uuid, %s, %s,
            %s, %s, %s, %s,
            %s, %s,
            %s, %s, %s
        )
        """,
        (
            click_id,
            sub_id,
            partner["id"],
            partner["service_group"],
            resolved_dest_id,
            admin_unit_id,
            resolved_itin_id,
            resolved_guide_id,
            actor_user_id,
            session_hash,
            split["attribution_type"],
            self_click,
            is_spam,
            split["excluded_reason"],
            context_verified,
            last_click_expires,
            settlement_due,
            0 if zero_commission else net_commission,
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
                "destination_id": resolved_dest_id,
                "admin_unit_id": admin_unit_id,
                "attribution_type": split["attribution_type"],
                "creator_guide_id": resolved_guide_id,
                "is_self_click": self_click,
                "session_hash": session_hash,
                "estimated_commission_vnd": 0 if zero_commission else net_commission,
            },
            key=click_id,
        )

    target_url = build_affiliate_redirect_url(
        base_url=target_base_url,
        tracking_param_name=partner["tracking_param_name"],
        sub_id=sub_id,
        creator_guide_id=resolved_guide_id,
    )
    if request.headers.get("accept") == "application/json":
        # Browser clients can keep the bearer actor on this request without forwarding it to the partner.
        return JSONResponse({"url": target_url}, headers={"Cache-Control": "no-store", "Vary": "Accept"})
    return RedirectResponse(
        url=target_url,
        status_code=status.HTTP_307_TEMPORARY_REDIRECT,
        headers={
            "Cache-Control": "no-store",
            "Vary": "Accept",
            "X-TripMind-Click-Id": click_id,
            "X-TripMind-Sub-Id": sub_id,
            "X-TripMind-Attribution-Type": split["attribution_type"],
            "X-TripMind-Self-Click": "true" if self_click else "false",
            "X-TripMind-Spam-Blocked": "true" if is_spam else "false",
            "X-TripMind-Guide-Share-Pct": str(split["guide_share_pct"]),
        },
    )


@router.post("/affiliate/conversions/reconcile")
def reconcile_affiliate_conversion(
    body: ConversionReconcileRequest,
    request: Request,
    admin: AuthContext = Depends(require_admin),
) -> dict[str, Any]:
    """Reconcile a confirmed partner conversion (idempotent, Last-Click 7d, T+45/15th maturity)."""
    db = request.app.state.db
    existing = db.fetch_one(
        "SELECT * FROM affiliate_conversions WHERE external_conversion_id = %s",
        (body.external_conversion_id,),
    )
    if existing:
        return {**existing, "idempotent_replay": True}

    partner = db.fetch_one(
        "SELECT id::text AS id, service_group FROM affiliate_partners WHERE id = %s::uuid",
        (str(body.partner_id),),
    )
    if not partner:
        raise ProblemException(404, "Partner Not Found", "AFFILIATE_PARTNER_UNAVAILABLE", "Affiliate partner was not found.")

    candidate_clicks = db.fetch_all(
        """
        SELECT click_id, sub_id, partner_id::text AS partner_id, service_group,
               creator_guide_id::text AS creator_guide_id, is_self_click, is_spam, created_at
        FROM affiliate_click_logs
        WHERE partner_id = %s::uuid
        ORDER BY created_at DESC
        """,
        (str(body.partner_id),),
    )
    if body.click_id:
        matched_exact = [c for c in candidate_clicks if c.get("click_id") == body.click_id]
        if matched_exact:
            candidate_clicks = matched_exact
    elif body.sub_id:
        matched_sub = [c for c in candidate_clicks if c.get("sub_id") == body.sub_id]
        if matched_sub:
            candidate_clicks = matched_sub

    chosen = select_last_click_attribution(candidate_clicks, body.converted_at)
    creator_guide_id = chosen.get("creator_guide_id") if chosen else None
    is_verified = False
    if creator_guide_id:
        gp = db.fetch_one(
            "SELECT is_verified_local_guide FROM guide_profiles WHERE user_id = %s::uuid",
            (str(creator_guide_id),),
        )
        if gp:
            is_verified = bool(gp["is_verified_local_guide"])

    split = compute_commission_split(
        net_commission_vnd=body.net_commission_vnd,
        creator_guide_id=creator_guide_id,
        is_verified_local_guide=is_verified,
        is_self_click=False,
    )
    maturity_at, payout_scheduled_date = compute_payout_schedule(body.converted_at)
    now_utc = datetime.now(timezone.utc)
    conv_status = "MATURE_UNPAID" if maturity_at <= now_utc else "PENDING_MATURITY"

    row = db.execute_returning(
        """
        INSERT INTO affiliate_conversions (
            external_conversion_id, partner_id, click_id, sub_id, service_group,
            creator_guide_id, attribution_type, converted_at, gross_booking_vnd,
            net_commission_vnd, guide_share_pct, guide_share_vnd, platform_share_vnd,
            status, maturity_at, payout_scheduled_date, reconciliation_source, audit_metadata_json
        )
        VALUES (
            %s, %s::uuid, %s, %s, %s,
            %s::uuid, %s, %s, %s,
            %s, %s, %s, %s,
            %s, %s, %s, %s, %s::jsonb
        )
        RETURNING id::text AS id, external_conversion_id, partner_id::text AS partner_id,
                  click_id, sub_id, service_group, creator_guide_id::text AS creator_guide_id,
                  attribution_type, converted_at, gross_booking_vnd, net_commission_vnd,
                  guide_share_pct, guide_share_vnd, platform_share_vnd, status,
                  maturity_at, payout_scheduled_date, reconciliation_source
        """,
        (
            body.external_conversion_id,
            partner["id"],
            chosen.get("click_id") if chosen else None,
            chosen.get("sub_id") if chosen else body.sub_id,
            partner["service_group"],
            creator_guide_id,
            split["attribution_type"],
            body.converted_at.isoformat(),
            body.gross_booking_vnd,
            body.net_commission_vnd,
            split["guide_share_pct"],
            split["guide_share_vnd"],
            split["platform_share_vnd"],
            conv_status,
            maturity_at.isoformat(),
            payout_scheduled_date.isoformat(),
            body.reconciliation_source,
            json.dumps({"reconciled_by": admin.user_id, "last_click_window_days": LAST_CLICK_WINDOW_DAYS}),
        ),
    )
    db.execute(
        """
        INSERT INTO audit_logs (actor_id, action, resource_type, resource_id, metadata_json)
        VALUES (%s::uuid, 'AFFILIATE_CONVERSION_RECONCILED', 'AFFILIATE_CONVERSION', %s, %s::jsonb)
        """,
        (
            admin.user_id,
            body.external_conversion_id,
            json.dumps({"net_commission_vnd": body.net_commission_vnd, "guide_share_vnd": split["guide_share_vnd"]}),
        ),
    )
    return {**(row or {}), "payout_scheduled_date": payout_scheduled_date.isoformat(), "idempotent_replay": False}


@router.post("/guide/payouts/schedule")
def schedule_guide_payout(
    body: PayoutScheduleRequest,
    request: Request,
    admin: AuthContext = Depends(require_admin),
) -> dict[str, Any]:
    """Create an idempotent payout batch ledger record for mature unpaid earnings >= 200,000 VND."""
    db = request.app.state.db
    existing = db.fetch_one(
        "SELECT * FROM guide_payout_batches WHERE guide_user_id = %s::uuid AND payout_month = %s",
        (str(body.guide_user_id), body.payout_month),
    )
    if existing:
        return {**existing, "idempotent_replay": True}

    mature_rows = db.fetch_all(
        """
        SELECT id::text AS id, guide_share_vnd
        FROM affiliate_conversions
        WHERE creator_guide_id = %s::uuid AND status = 'MATURE_UNPAID'
        """,
        (str(body.guide_user_id),),
    )
    total_payout_vnd = sum(int(r["guide_share_vnd"]) for r in mature_rows)
    if total_payout_vnd < MIN_PAYOUT_VND:
        raise ProblemException(
            status=400,
            title="Below Minimum Payout",
            error_code="PAYOUT_BELOW_MINIMUM",
            detail=f"Mature unpaid balance {total_payout_vnd} VND is below minimum {MIN_PAYOUT_VND} VND.",
        )

    year_s, month_s = body.payout_month.split("-")
    scheduled_date = date(int(year_s), int(month_s), 15).isoformat()
    conv_ids = [r["id"] for r in mature_rows]
    batch = db.execute_returning(
        """
        INSERT INTO guide_payout_batches (
            guide_user_id, payout_month, scheduled_payout_date, total_payout_vnd, conversion_count, created_by
        )
        VALUES (%s::uuid, %s, %s, %s, %s, %s::uuid)
        RETURNING id::text AS id, guide_user_id::text AS guide_user_id, payout_month,
                  scheduled_payout_date, total_payout_vnd, conversion_count, status
        """,
        (str(body.guide_user_id), body.payout_month, scheduled_date, total_payout_vnd, len(conv_ids), admin.user_id),
    )
    batch_id = (batch or {}).get("id")
    if batch_id and conv_ids:
        db.execute(
            """
            UPDATE affiliate_conversions
            SET status = 'PAID', payout_batch_id = %s::uuid
            WHERE id = ANY(%s::uuid[])
            """,
            (batch_id, conv_ids),
        )
    db.execute(
        """
        INSERT INTO audit_logs (actor_id, action, resource_type, resource_id, metadata_json)
        VALUES (%s::uuid, 'GUIDE_PAYOUT_SCHEDULED', 'GUIDE_PAYOUT_BATCH', %s, %s::jsonb)
        """,
        (admin.user_id, str(batch_id or ""), json.dumps({"total_payout_vnd": total_payout_vnd, "conversions": len(conv_ids)})),
    )
    return {**(batch or {}), "idempotent_replay": False}


@router.put("/guide/profile")
def upsert_guide_profile(
    body: GuideProfileUpsertRequest,
    request: Request,
    guide: AuthContext = Depends(require_tour_guide),
) -> dict[str, Any]:
    """Create or update Tour Guide profile (preserving verified badge & commission tier)."""
    client_host = request.client.host if request.client else ""
    _record_guide_session(request, guide, hash_client_fingerprint(client_host, request.headers.get("user-agent", "")))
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
    body: VerifyContributionRequest | None = None,
    admin: AuthContext = Depends(require_admin),
) -> dict[str, Any]:
    """Approve a unique verified contribution and award 'Thổ địa xác thực' (45% tier) at threshold."""
    db = request.app.state.db
    profile = db.fetch_one(
        "SELECT user_id::text AS user_id FROM guide_profiles WHERE user_id = %s::uuid",
        (str(guideId),),
    )
    if not profile:
        raise ProblemException(
            status=404,
            title="Guide Not Found",
            error_code="GUIDE_PROFILE_NOT_FOUND",
            detail=f"Guide profile {guideId} was not found.",
        )

    contribution_id = body.contribution_id if (body and body.contribution_id) else f"legacy_{uuid.uuid4().hex}"
    source_type = body.source_type if body else "QUARANTINE_REPLAY"
    existing = db.fetch_one(
        "SELECT contribution_id, guide_user_id, status FROM guide_verified_contributions WHERE contribution_id = %s",
        (contribution_id,),
    )
    already_counted = False
    if existing:
        if existing.get("status") == "APPROVED":
            already_counted = True
        else:
            db.execute(
                """
                UPDATE guide_verified_contributions
                SET status = 'APPROVED', approved_by = %s::uuid, approved_at = NOW(), revoked_by = NULL, revoked_at = NULL
                WHERE contribution_id = %s
                """,
                (admin.user_id, contribution_id),
            )
    else:
        db.execute(
            """
            INSERT INTO guide_verified_contributions (guide_user_id, contribution_id, source_type, approved_by)
            VALUES (%s::uuid, %s, %s, %s::uuid)
            """,
            (str(guideId), contribution_id, source_type, admin.user_id),
        )
        db.execute(
            """
            INSERT INTO audit_logs (actor_id, action, resource_type, resource_id, metadata_json)
            VALUES (%s::uuid, 'GUIDE_CONTRIBUTION_APPROVED', 'GUIDE_CONTRIBUTION', %s, %s::jsonb)
            """,
            (admin.user_id, contribution_id, json.dumps({"guide_user_id": str(guideId), "source_type": source_type})),
        )

    updated = _recompute_guide_badge(db, str(guideId)) or {}
    return {**updated, "contribution_id": contribution_id, "already_counted": already_counted}


@router.post("/guide/profile/{guideId}/revoke-contribution/{contributionId}")
def revoke_guide_contribution(
    guideId: uuid.UUID,
    contributionId: str,
    body: RevokeContributionRequest,
    request: Request,
    admin: AuthContext = Depends(require_admin),
) -> dict[str, Any]:
    """Revoke a contribution and recompute badge/tier without altering settled conversions."""
    db = request.app.state.db
    existing = db.fetch_one(
        "SELECT contribution_id, guide_user_id, status FROM guide_verified_contributions WHERE contribution_id = %s",
        (contributionId,),
    )
    if not existing or str(existing.get("guide_user_id")) != str(guideId):
        raise ProblemException(404, "Contribution Not Found", "GUIDE_CONTRIBUTION_NOT_FOUND", "Contribution record was not found.")

    db.execute(
        """
        UPDATE guide_verified_contributions
        SET status = 'REVOKED', revoked_by = %s::uuid, revoked_at = NOW(), revoke_reason = %s
        WHERE contribution_id = %s AND guide_user_id = %s::uuid
        """,
        (admin.user_id, body.reason, contributionId, str(guideId)),
    )
    db.execute(
        """
        INSERT INTO audit_logs (actor_id, action, resource_type, resource_id, metadata_json)
        VALUES (%s::uuid, 'GUIDE_CONTRIBUTION_REVOKED', 'GUIDE_CONTRIBUTION', %s, %s::jsonb)
        """,
        (admin.user_id, contributionId, json.dumps({"guide_user_id": str(guideId), "reason": body.reason})),
    )
    updated = _recompute_guide_badge(db, str(guideId)) or {}
    return {**updated, "contribution_id": contributionId, "revoked": True}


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
    days_count = len({s.day_number for s in body.stops})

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
    return {**(row or {"id": template_id}), "stop_count": len(stops_enriched), "days_count": days_count}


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


@router.get("/guide/studio/templates")
def list_guide_studio_templates(
    request: Request,
    guide: AuthContext = Depends(require_tour_guide),
) -> dict[str, Any]:
    """List only the authenticated Tour Guide's own templates and clone stats."""
    rows = request.app.state.db.fetch_all(
        """
        SELECT t.id::text AS id, t.creator_guide_id::text AS creator_guide_id,
               t.province_code, t.title, t.description, t.stops_json,
               t.is_published, t.clone_count, t.created_at
        FROM guide_itinerary_templates t
        WHERE t.creator_guide_id = %s::uuid
        ORDER BY t.created_at DESC
        """,
        (guide.user_id,),
    )
    total_templates = len(rows)
    published_templates = sum(1 for r in rows if r.get("is_published"))
    total_clones = sum(int(r.get("clone_count") or 0) for r in rows)
    return {
        "items": rows,
        "stats": {
            "total_templates": total_templates,
            "published_templates": published_templates,
            "total_clones": total_clones,
        },
    }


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

    current_version = int(itin["version"])
    if body.expected_version is not None and body.expected_version != current_version:
        raise ProblemException(
            status=409,
            title="Version Conflict",
            error_code="LIVE_VERSION_CONFLICT",
            detail=f"Expected version {body.expected_version}, but current version is {current_version}.",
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
            "from_version": current_version,
            "to_version": current_version + 1,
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
        WHERE id = %s::uuid AND version = %s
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
            current_version,
        ),
    )
    if updated is None:
        raise ProblemException(409, "Version Conflict", "LIVE_VERSION_CONFLICT", "Concurrent update detected; reload and retry.")
    return updated


@router.patch("/guide/live-itineraries/{itineraryId}/live-state")
def patch_live_itinerary_state(
    itineraryId: uuid.UUID,
    body: LiveStatePatchRequest,
    request: Request,
    user: AuthContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Update pickup pin, meeting time, checklist, and meeting reminder with optimistic concurrency."""
    db = request.app.state.db
    itin = db.fetch_one(
        """
        SELECT id::text AS id, creator_guide_id::text AS creator_guide_id, owner_user_id::text AS owner_user_id,
               version
        FROM itinerary_clones_and_live
        WHERE id = %s::uuid
        """,
        (str(itineraryId),),
    )
    if not itin:
        raise ProblemException(404, "Live Itinerary Not Found", "LIVE_ITINERARY_NOT_FOUND", f"Live itinerary {itineraryId} was not found.")
    if user.user_id not in {itin["creator_guide_id"], itin["owner_user_id"]} and user.role not in {"ADMIN", "DATA_ADMIN"}:
        raise ProblemException(403, "Forbidden", "LIVE_ITINERARY_ACCESS_DENIED", "Only creator guide, owner, or admin can update live state.")

    current_version = int(itin["version"])
    if body.expected_version is not None and body.expected_version != current_version:
        raise ProblemException(
            409,
            "Version Conflict",
            "LIVE_VERSION_CONFLICT",
            f"Expected version {body.expected_version}, but current version is {current_version}.",
        )

    checklist_json = json.dumps([item.model_dump() for item in body.checklist]) if body.checklist is not None else None
    reminder_at = body.meeting_reminder_at.isoformat() if body.meeting_reminder_at is not None else None
    updated = db.execute_returning(
        """
        UPDATE itinerary_clones_and_live
        SET version = version + 1,
            is_live = TRUE,
            pickup_pin_lat = COALESCE(%s, pickup_pin_lat),
            pickup_pin_lng = COALESCE(%s, pickup_pin_lng),
            pickup_pin_label = COALESCE(%s, pickup_pin_label),
            meeting_time_text = COALESCE(%s, meeting_time_text),
            checklist_json = COALESCE(%s::jsonb, checklist_json),
            meeting_reminder_text = COALESCE(%s, meeting_reminder_text),
            meeting_reminder_at = COALESCE(%s::timestamptz, meeting_reminder_at),
            updated_at = NOW()
        WHERE id = %s::uuid AND version = %s
        RETURNING id::text AS id, creator_guide_id::text AS creator_guide_id,
                  title, version, is_live, active_stops_json, plan_b_history_json,
                  pickup_pin_lat, pickup_pin_lng, pickup_pin_label, meeting_time_text,
                  checklist_json, meeting_reminder_text, meeting_reminder_at, updated_at
        """,
        (
            body.pickup_pin_lat,
            body.pickup_pin_lng,
            body.pickup_pin_label,
            body.meeting_time_text,
            checklist_json,
            body.meeting_reminder_text,
            reminder_at,
            str(itineraryId),
            current_version,
        ),
    )
    if updated is None:
        raise ProblemException(409, "Version Conflict", "LIVE_VERSION_CONFLICT", "Concurrent update detected; reload and retry.")
    return updated


@router.get("/guide/live-itineraries")
def list_live_itineraries(
    request: Request, user: AuthContext = Depends(get_current_user)
) -> dict[str, Any]:
    """List live itineraries the caller owns or created as the guide."""
    rows = request.app.state.db.fetch_all(
        """
        SELECT id::text AS id, title, version
        FROM itinerary_clones_and_live
        WHERE is_live = TRUE AND (owner_user_id = %s::uuid OR creator_guide_id = %s::uuid)
        ORDER BY updated_at DESC, id
        """,
        (user.user_id, user.user_id),
    )
    return {"items": rows}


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
               pickup_pin_lat, pickup_pin_lng, pickup_pin_label, meeting_time_text,
               checklist_json, meeting_reminder_text, meeting_reminder_at, updated_at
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


@router.get("/guide/live-shared/{shareToken}", responses={304: {"description": "Live version unchanged"}})
def get_live_shared_itinerary(
    shareToken: str,
    request: Request,
    response: Response,
    since_version: int | None = Query(default=None, ge=0),
) -> Any:
    """Traveler live-sync read view using the cloned itinerary's share_token with version polling."""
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

    version = int(row.get("version") or 1)
    etag = f'"v{version}"'
    if since_version is not None and version <= since_version:
        return Response(status_code=status.HTTP_304_NOT_MODIFIED, headers={"ETag": etag})

    response.headers["ETag"] = etag
    return _hydrate_live_stops(request.app.state.db, row)


@router.get("/guide/live-shared/{shareToken}/events", response_class=StreamingResponse,
            responses={200: {"content": {"text/event-stream": {"schema": {"type": "string"}}}}})
def stream_live_shared_events(
    shareToken: str,
    request: Request,
    since_version: int = Query(default=0, ge=0),
    max_events: int = Query(default=1, ge=1, le=50),
    poll_interval_seconds: float = Query(default=1.0, ge=0.1, le=10.0),
) -> StreamingResponse:
    """Bounded SSE stream delivering Live Itinerary updates without manual reload (D05)."""
    token_hash = hash_api_key(shareToken)
    db = request.app.state.db
    initial = fetch_live_shared_by_token_hash(db, token_hash)
    if not initial:
        raise ProblemException(404, "Shared Live Itinerary Not Found", "LIVE_SHARE_NOT_FOUND", "Live shared itinerary link was not found.")
    if initial.get("share_revoked_at") is not None or initial.get("is_expired"):
        raise ProblemException(410, "Gone", "LIVE_SHARE_EXPIRED_OR_REVOKED", "Live shared itinerary link is expired or revoked.")

    def _event_generator() -> Iterator[str]:
        last_seen = since_version
        emitted = 0
        attempts = 0
        max_attempts = max(max_events * 5, 5)
        while emitted < max_events and attempts < max_attempts:
            attempts += 1
            current = fetch_live_shared_by_token_hash(db, token_hash)
            if not current or current.get("share_revoked_at") is not None or current.get("is_expired"):
                yield "event: revoked\ndata: {\"status\":\"revoked\"}\n\n"
                return
            current_version = int(current.get("version") or 1)
            if current_version > last_seen:
                payload = _hydrate_live_stops(db, current)
                yield f"event: live_update\ndata: {json.dumps(payload, default=str)}\n\n"
                last_seen = current_version
                emitted += 1
                if emitted >= max_events:
                    return
            else:
                yield ": keepalive\n\n"
            if emitted < max_events and attempts < max_attempts:
                time.sleep(poll_interval_seconds)

    return StreamingResponse(_event_generator(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})


@router.post("/guide/micro-tour-inquiries", status_code=status.HTTP_201_CREATED)
def create_micro_tour_inquiry(
    body: MicroTourInquiryRequest,
    request: Request,
    user: AuthContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Submit a Non-OTA micro-tour contact inquiry to a Tour Guide (no payment/checkout)."""
    if str(body.guide_user_id) == str(user.user_id):
        raise ProblemException(
            status=400,
            title="Invalid Inquiry",
            error_code="CANNOT_INQUIRE_SELF",
            detail="Cannot send a micro-tour inquiry to yourself.",
        )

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


@router.get("/guide/micro-tour-inquiries")
def list_micro_tour_inquiries(
    request: Request,
    user: AuthContext = Depends(get_current_user),
) -> dict[str, Any]:
    """List micro-tour inquiries scoped to Guide inbox, Traveler sent items, or Admin overview."""
    db = request.app.state.db
    if user.role in {"ADMIN", "DATA_ADMIN"}:
        rows = db.fetch_all(
            """
            SELECT id::text AS id, guide_user_id::text AS guide_user_id,
                   traveler_user_id::text AS traveler_user_id, province_code,
                   preferred_date, group_size, message, status, guide_response_note, created_at
            FROM micro_tour_inquiries
            ORDER BY created_at DESC
            """
        )
    elif user.role == "TOUR_GUIDE":
        rows = db.fetch_all(
            """
            SELECT id::text AS id, guide_user_id::text AS guide_user_id,
                   traveler_user_id::text AS traveler_user_id, province_code,
                   preferred_date, group_size, message, status, guide_response_note, created_at
            FROM micro_tour_inquiries
            WHERE guide_user_id = %s::uuid
            ORDER BY created_at DESC
            """,
            (user.user_id,),
        )
    else:
        rows = db.fetch_all(
            """
            SELECT id::text AS id, guide_user_id::text AS guide_user_id,
                   traveler_user_id::text AS traveler_user_id, province_code,
                   preferred_date, group_size, message, status, guide_response_note, created_at
            FROM micro_tour_inquiries
            WHERE traveler_user_id = %s::uuid
            ORDER BY created_at DESC
            """,
            (user.user_id,),
        )
    return {"items": rows}


@router.patch("/guide/micro-tour-inquiries/{inquiryId}/status")
def update_micro_tour_inquiry_status(
    inquiryId: uuid.UUID,
    body: InquiryStatusUpdateRequest,
    request: Request,
    user: AuthContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Update inquiry contact status (owner guide or admin only, valid transitions only)."""
    db = request.app.state.db
    inq = db.fetch_one(
        "SELECT id::text AS id, guide_user_id::text AS guide_user_id, status FROM micro_tour_inquiries WHERE id = %s::uuid",
        (str(inquiryId),),
    )
    if not inq:
        raise ProblemException(404, "Inquiry Not Found", "INQUIRY_NOT_FOUND", "Micro-tour inquiry was not found.")
    if user.user_id != inq["guide_user_id"] and user.role not in {"ADMIN", "DATA_ADMIN"}:
        raise ProblemException(403, "Forbidden", "INQUIRY_ACCESS_DENIED", "Only the assigned guide or admin can update inquiry status.")
    if not validate_inquiry_status_transition(str(inq["status"]), body.status):
        raise ProblemException(
            409,
            "Invalid Status Transition",
            "INQUIRY_INVALID_TRANSITION",
            f"Cannot transition inquiry from {inq['status']} to {body.status}.",
        )
    updated = db.execute_returning(
        """
        UPDATE micro_tour_inquiries
        SET status = %s, guide_response_note = %s, updated_at = NOW()
        WHERE id = %s::uuid
        RETURNING id::text AS id, guide_user_id::text AS guide_user_id,
                  traveler_user_id::text AS traveler_user_id, province_code,
                  preferred_date, group_size, message, status, guide_response_note, updated_at
        """,
        (body.status, body.note, str(inquiryId)),
    )
    return updated or {}


@router.get("/guide/commission-summary")
def get_guide_commission_summary(
    request: Request,
    guide: AuthContext = Depends(require_tour_guide),
) -> dict[str, Any]:
    """Return OQ-024 commission summary separating estimated click totals from confirmed conversion payouts."""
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

    conv_summary = {"pending_maturity_vnd": 0, "mature_unpaid_vnd": 0, "paid_out_vnd": 0, "confirmed_conversion_count": 0}
    try:
        conv_row = db.fetch_one(
            """
            SELECT COALESCE(SUM(guide_share_vnd) FILTER (WHERE status = 'PENDING_MATURITY'), 0)::bigint AS pending_maturity_vnd,
                   COALESCE(SUM(guide_share_vnd) FILTER (WHERE status = 'MATURE_UNPAID'), 0)::bigint AS mature_unpaid_vnd,
                   COALESCE(SUM(guide_share_vnd) FILTER (WHERE status = 'PAID'), 0)::bigint AS paid_out_vnd,
                   COUNT(*)::int AS confirmed_conversion_count
            FROM affiliate_conversions
            WHERE creator_guide_id = %s::uuid
            """,
            (guide.user_id,),
        )
        if conv_row:
            conv_summary = {
                "pending_maturity_vnd": int(conv_row.get("pending_maturity_vnd") or 0),
                "mature_unpaid_vnd": int(conv_row.get("mature_unpaid_vnd") or 0),
                "paid_out_vnd": int(conv_row.get("paid_out_vnd") or 0),
                "confirmed_conversion_count": int(conv_row.get("confirmed_conversion_count") or 0),
            }
    except Exception as exc:
        if "affiliate_conversions" not in str(exc):
            raise

    total_valid_clicks = sum(int(r["valid_clicks"]) for r in rows)
    total_blocked_self_clicks = sum(int(r["blocked_self_clicks"]) for r in rows)
    estimated_click_commission_vnd = sum(int(r["guide_share_vnd"]) for r in rows)
    mature_unpaid_vnd = conv_summary["mature_unpaid_vnd"]

    return {
        "guide_user_id": guide.user_id,
        "is_verified_local_guide": is_verified,
        "commission_tier": tier,
        "share_rate_pct": 45 if is_verified else 35,
        "attribution_window_days": LAST_CLICK_WINDOW_DAYS,
        "settlement_cycle": "T+45 (chi trả ngày 15 tháng kế tiếp)",
        "min_payout_vnd": MIN_PAYOUT_VND,
        "payout_eligible": mature_unpaid_vnd >= MIN_PAYOUT_VND,
        "total_valid_clicks": total_valid_clicks,
        "total_blocked_self_clicks": total_blocked_self_clicks,
        "estimated_click_commission_vnd": estimated_click_commission_vnd,
        "total_guide_share_vnd": mature_unpaid_vnd + conv_summary["pending_maturity_vnd"],
        "pending_maturity_vnd": conv_summary["pending_maturity_vnd"],
        "mature_unpaid_vnd": mature_unpaid_vnd,
        "paid_out_vnd": conv_summary["paid_out_vnd"],
        "confirmed_conversion_count": conv_summary["confirmed_conversion_count"],
        "by_service_group": rows,
    }
