"""Pure domain logic for OQ-024 Affiliate Revenue Share & Tour Guide Hub."""

from __future__ import annotations

import hashlib
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

SERVICE_GROUPS: tuple[str, ...] = ("HOTEL", "FOOD", "ACTIVITY", "TRANSPORT")
GUIDE_SHARE_PCT_STANDARD = 35
GUIDE_SHARE_PCT_VERIFIED = 45
LAST_CLICK_WINDOW_DAYS = 7
SETTLEMENT_CYCLE_DAYS = 45
MIN_PAYOUT_VND = 200_000
VERIFIED_BADGE_THRESHOLD = 3


def hash_client_fingerprint(ip_address: str | None, user_agent: str | None) -> str:
    """Hash IP + User-Agent into a non-reversible, PII-free session fingerprint."""
    raw = f"{(ip_address or '').strip()}|{(user_agent or '').strip()}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def detect_self_click(
    actor_user_id: str | None,
    creator_guide_id: str | None,
    session_hash: str | None = None,
    guide_session_hash: str | None = None,
) -> bool:
    """Detect whether the affiliate click was triggered by the creator guide (100% blocked per OQ-024)."""
    if not creator_guide_id:
        return False
    if actor_user_id and str(actor_user_id) == str(creator_guide_id):
        return True
    if session_hash and guide_session_hash and session_hash == guide_session_hash:
        return True
    return False


def compute_commission_split(
    net_commission_vnd: int,
    creator_guide_id: str | None,
    is_verified_local_guide: bool,
    is_self_click: bool,
) -> dict[str, Any]:
    """Compute OQ-024 Net Commission split (100% Platform Direct, or 35%/45% Guide Shared, 0% on self-click)."""
    if net_commission_vnd < 0:
        raise ValueError("net_commission_vnd must be non-negative.")

    attribution_type = "GUIDE_SHARED" if creator_guide_id else "PLATFORM_DIRECT"
    if is_self_click:
        return {
            "attribution_type": attribution_type,
            "guide_share_pct": 0,
            "guide_share_vnd": 0,
            "platform_share_vnd": 0,
            "excluded_from_commission": True,
            "excluded_reason": "SELF_CLICK_BLOCKED",
        }

    if attribution_type == "PLATFORM_DIRECT":
        return {
            "attribution_type": "PLATFORM_DIRECT",
            "guide_share_pct": 0,
            "guide_share_vnd": 0,
            "platform_share_vnd": int(net_commission_vnd),
            "excluded_from_commission": False,
            "excluded_reason": None,
        }

    share_pct = GUIDE_SHARE_PCT_VERIFIED if is_verified_local_guide else GUIDE_SHARE_PCT_STANDARD
    guide_share_vnd = (int(net_commission_vnd) * share_pct) // 100
    platform_share_vnd = int(net_commission_vnd) - guide_share_vnd
    return {
        "attribution_type": "GUIDE_SHARED",
        "guide_share_pct": share_pct,
        "guide_share_vnd": guide_share_vnd,
        "platform_share_vnd": platform_share_vnd,
        "excluded_from_commission": False,
        "excluded_reason": None,
    }


def build_affiliate_redirect_url(
    base_url: str,
    tracking_param_name: str,
    sub_id: str,
    creator_guide_id: str | None = None,
) -> str:
    """Safely attach sub_id and optional creator_guide_id query params to partner redirect URL."""
    parts = urlsplit(base_url)
    params = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k not in {tracking_param_name, "creator_guide_id"}]
    params.append((tracking_param_name, sub_id))
    if creator_guide_id:
        params.append(("creator_guide_id", str(creator_guide_id)))
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(params), parts.fragment))


def fetch_live_shared_by_token_hash(db: Any, token_hash: str) -> dict[str, Any] | None:
    """Fetch a live-shared itinerary row by token hash, handling unmigrated DBs gracefully."""
    try:
        return db.fetch_one(
            """
            SELECT id::text AS id, creator_guide_id::text AS creator_guide_id,
                   title, version, is_live, active_stops_json, plan_b_history_json,
                   pickup_pin_lat, pickup_pin_lng, pickup_pin_label, meeting_time_text, updated_at,
                   share_revoked_at, (share_expires_at <= NOW()) AS is_expired
            FROM itinerary_clones_and_live
            WHERE share_token_hash = %s
            """,
            (token_hash,),
        )
    except Exception as exc:
        if "share_revoked_at" not in str(exc) and "share_expires_at" not in str(exc):
            raise
        row = db.fetch_one(
            """
            SELECT id::text AS id, creator_guide_id::text AS creator_guide_id,
                   title, version, is_live, active_stops_json, plan_b_history_json,
                   pickup_pin_lat, pickup_pin_lng, pickup_pin_label, meeting_time_text, updated_at
            FROM itinerary_clones_and_live
            WHERE share_token_hash = %s
            """,
            (token_hash,),
        )
        if row is not None:
            row["share_revoked_at"] = None
            row["is_expired"] = False
        return row
