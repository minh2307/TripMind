"""Pure domain logic for OQ-024 Affiliate Revenue Share & Tour Guide Hub."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
from datetime import date, datetime, timedelta, timezone
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

SERVICE_GROUPS: tuple[str, ...] = ("HOTEL", "FOOD", "ACTIVITY", "TRANSPORT")
GUIDE_SHARE_PCT_STANDARD = 35
GUIDE_SHARE_PCT_VERIFIED = 45
LAST_CLICK_WINDOW_DAYS = 7
SETTLEMENT_CYCLE_DAYS = 45
MIN_PAYOUT_VND = 200_000
VERIFIED_BADGE_THRESHOLD = 3
AFFILIATE_SPAM_WINDOW_SECONDS = 60

INQUIRY_STATUS_TRANSITIONS: dict[str, set[str]] = {
    "PENDING": {"CONTACTED", "ACCEPTED", "DECLINED"},
    "CONTACTED": {"ACCEPTED", "DECLINED"},
    "ACCEPTED": set(),
    "DECLINED": set(),
}


def hash_client_fingerprint(ip_address: str | None, user_agent: str | None) -> str:
    """Hash IP + User-Agent into a non-reversible, PII-free session fingerprint."""
    raw = f"{(ip_address or '').strip()}|{(user_agent or '').strip()}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(encoded: str) -> bytes:
    padding = "=" * (-len(encoded) % 4)
    return base64.urlsafe_b64decode((encoded + padding).encode("ascii"))


def sign_affiliate_context(
    secret: str,
    partner_id: str,
    destination_id: str | None,
    itinerary_id: str | None,
    creator_guide_id: str | None,
) -> str:
    """Create an HMAC-SHA256 signed context token binding partner, POI, itinerary, and creator."""
    payload = {
        "partner_id": str(partner_id),
        "destination_id": str(destination_id) if destination_id else None,
        "itinerary_id": str(itinerary_id) if itinerary_id else None,
        "creator_guide_id": str(creator_guide_id) if creator_guide_id else None,
    }
    raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    body = _b64url_encode(raw)
    sig = hmac.new(secret.encode("utf-8"), body.encode("ascii"), hashlib.sha256).digest()
    return f"{body}.{_b64url_encode(sig)}"


def verify_affiliate_context(secret: str, token: str) -> dict[str, Any] | None:
    """Verify and decode a signed affiliate context token; return None if invalid or tampered."""
    if not token or "." not in token:
        return None
    parts = token.split(".")
    if len(parts) != 2:
        return None
    body, sig_b64 = parts
    if not body or not sig_b64:
        return None
    expected_sig = _b64url_encode(
        hmac.new(secret.encode("utf-8"), body.encode("ascii"), hashlib.sha256).digest()
    )
    if not hmac.compare_digest(expected_sig, sig_b64):
        return None
    try:
        parsed = json.loads(_b64url_decode(body).decode("utf-8"))
    except Exception:
        return None
    if not isinstance(parsed, dict) or not parsed.get("partner_id"):
        return None
    return parsed


def sign_sub_id(secret: str, service_group: str, click_id: str) -> str:
    """Generate an integrity-tagged partner sub_id for click reconciliation."""
    base = f"tm_{service_group.lower()}_{click_id}"
    sig = hmac.new(secret.encode("utf-8"), base.encode("utf-8"), hashlib.sha256).hexdigest()[:8]
    return f"{base}_{sig}"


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
    *,
    is_spam: bool = False,
) -> dict[str, Any]:
    """Compute OQ-024 Net Commission split (100% Platform Direct, or 35%/45% Guide Shared, 0% on self-click/spam)."""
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
    if is_spam:
        return {
            "attribution_type": attribution_type,
            "guide_share_pct": 0,
            "guide_share_vnd": 0,
            "platform_share_vnd": 0,
            "excluded_from_commission": True,
            "excluded_reason": "SPAM_REPLAY_BLOCKED",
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


def _parse_utc_datetime(value: datetime | str) -> datetime:
    if isinstance(value, datetime):
        return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)
    text = str(value).strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    dt = datetime.fromisoformat(text)
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def compute_payout_schedule(converted_at: datetime | str) -> tuple[datetime, date]:
    """Compute T+45 maturity timestamp and the 15th of the next calendar month payout date."""
    conv_dt = _parse_utc_datetime(converted_at)
    maturity_at = conv_dt + timedelta(days=SETTLEMENT_CYCLE_DAYS)
    year = maturity_at.year
    month = maturity_at.month + 1
    if month > 12:
        month = 1
        year += 1
    payout_date = date(year, month, 15)
    return maturity_at, payout_date


def is_within_last_click_window(
    clicked_at: datetime | str,
    converted_at: datetime | str,
    window_days: int = LAST_CLICK_WINDOW_DAYS,
) -> bool:
    """Return True if click happened at or before conversion and within the Last-Click window."""
    c_dt = _parse_utc_datetime(clicked_at)
    v_dt = _parse_utc_datetime(converted_at)
    if c_dt > v_dt:
        return False
    return (v_dt - c_dt) <= timedelta(days=window_days)


def select_last_click_attribution(
    clicks: list[dict[str, Any]],
    converted_at: datetime | str,
    window_days: int = LAST_CLICK_WINDOW_DAYS,
) -> dict[str, Any] | None:
    """Pick the latest valid non-self-click, non-spam click within the Last-Click window."""
    eligible: list[tuple[datetime, dict[str, Any]]] = []
    for click in clicks:
        if click.get("is_self_click") or click.get("is_spam"):
            continue
        created_at = click.get("created_at")
        if not created_at:
            continue
        if is_within_last_click_window(created_at, converted_at, window_days=window_days):
            eligible.append((_parse_utc_datetime(created_at), click))
    if not eligible:
        return None
    eligible.sort(key=lambda item: item[0], reverse=True)
    return eligible[0][1]


def validate_inquiry_status_transition(current_status: str, new_status: str) -> bool:
    """Validate micro-tour inquiry status state machine."""
    allowed = INQUIRY_STATUS_TRANSITIONS.get(current_status, set())
    return new_status in allowed


def build_affiliate_redirect_url(
    base_url: str,
    tracking_param_name: str,
    sub_id: str,
    creator_guide_id: str | None = None,
) -> str:
    """Safely attach sub_id and optional creator_guide_id query params to partner redirect URL."""
    parts = urlsplit(base_url)
    params = [
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=True)
        if k not in {tracking_param_name, "creator_guide_id"}
    ]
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
                   pickup_pin_lat, pickup_pin_lng, pickup_pin_label, meeting_time_text,
                   checklist_json, meeting_reminder_text, meeting_reminder_at,
                   updated_at, share_revoked_at, share_expires_at, (share_expires_at <= NOW()) AS is_expired
            FROM itinerary_clones_and_live
            WHERE share_token_hash = %s
            """,
            (token_hash,),
        )
    except Exception as exc:
        msg = str(exc)
        if not any(
            col in msg
            for col in ("share_revoked_at", "share_expires_at", "meeting_reminder_text", "meeting_reminder_at", "checklist_json")
        ):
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
            row.setdefault("checklist_json", [])
            row.setdefault("meeting_reminder_text", None)
            row.setdefault("meeting_reminder_at", None)
            row.setdefault("share_revoked_at", None)
            row.setdefault("is_expired", False)
        return row
