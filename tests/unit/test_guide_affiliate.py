"""Unit tests for APP-3 Tour Guide Hub & Affiliate Revenue Share (OQ-024)."""

from __future__ import annotations

import json
import sys
import uuid
from pathlib import Path

import jsonschema
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
API_DIR = ROOT / "services" / "api"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(API_DIR) not in sys.path:
    sys.path.insert(0, str(API_DIR))

from auth_helpers import FakeSecurityRedis, issue_test_token
from app.main import create_app
from app.modules.guide_affiliate.service import (
    build_affiliate_redirect_url,
    compute_commission_split,
    detect_self_click,
    hash_client_fingerprint,
)


def test_oq024_commission_split_and_self_click_detection() -> None:
    # 1. General POI click -> PLATFORM_DIRECT (100% TripMind)
    plat = compute_commission_split(
        net_commission_vnd=100_000,
        creator_guide_id=None,
        is_verified_local_guide=False,
        is_self_click=False,
    )
    assert plat["attribution_type"] == "PLATFORM_DIRECT"
    assert plat["guide_share_pct"] == 0
    assert plat["guide_share_vnd"] == 0
    assert plat["platform_share_vnd"] == 100_000

    # 2. Standard Guide (35% Net Commission)
    guide_id = str(uuid.uuid4())
    std = compute_commission_split(
        net_commission_vnd=100_000,
        creator_guide_id=guide_id,
        is_verified_local_guide=False,
        is_self_click=False,
    )
    assert std["attribution_type"] == "GUIDE_SHARED"
    assert std["guide_share_pct"] == 35
    assert std["guide_share_vnd"] == 35_000
    assert std["platform_share_vnd"] == 65_000

    # 3. Verified Local Guide ("Thổ địa xác thực" - 45% Net Commission)
    ver = compute_commission_split(
        net_commission_vnd=100_000,
        creator_guide_id=guide_id,
        is_verified_local_guide=True,
        is_self_click=False,
    )
    assert ver["attribution_type"] == "GUIDE_SHARED"
    assert ver["guide_share_pct"] == 45
    assert ver["guide_share_vnd"] == 45_000
    assert ver["platform_share_vnd"] == 55_000

    # 4. Self-click blocked 100%
    assert detect_self_click(actor_user_id=guide_id, creator_guide_id=guide_id) is True
    assert detect_self_click(actor_user_id=str(uuid.uuid4()), creator_guide_id=guide_id) is False
    assert detect_self_click(None, guide_id, session_hash="abc", guide_session_hash="abc") is True

    sc = compute_commission_split(
        net_commission_vnd=100_000,
        creator_guide_id=guide_id,
        is_verified_local_guide=True,
        is_self_click=True,
    )
    assert sc["guide_share_vnd"] == 0
    assert sc["excluded_from_commission"] is True
    assert sc["excluded_reason"] == "SELF_CLICK_BLOCKED"


def test_redirect_url_builder_and_fingerprint_hash() -> None:
    url = build_affiliate_redirect_url(
        base_url="https://partners.tripmind.vn/hotel?city=danang",
        tracking_param_name="sub_id",
        sub_id="tm_hotel_123",
        creator_guide_id="guide-1",
    )
    assert "city=danang" in url
    assert "sub_id=tm_hotel_123" in url
    assert "creator_guide_id=guide-1" in url

    fp = hash_client_fingerprint("203.113.10.5", "Mozilla/5.0")
    assert "203.113.10.5" not in fp
    assert len(fp) == 64


def test_affiliate_redirect_emits_schema_valid_kafka_event_and_blocks_self_click() -> None:
    partner_id = str(uuid.uuid4())
    guide_id = str(uuid.uuid4())
    schema = json.loads((ROOT / "specs" / "kafka" / "affiliate_click_events.schema.json").read_text(encoding="utf-8"))
    validator = jsonschema.Draft202012Validator(schema)

    class _FakeDB:
        def __init__(self) -> None:
            self.inserts: list[tuple[str, tuple]] = []

        def fetch_one(self, sql: str, params: tuple = ()):
            if "FROM affiliate_partners" in sql:
                return {
                    "id": partner_id,
                    "partner_name": "BookingStayVN",
                    "service_group": "HOTEL",
                    "base_url": "https://partners.tripmind.vn/hotel",
                    "tracking_param_name": "sub_id",
                    "default_net_commission_vnd": 100_000,
                    "is_active": True,
                }
            if "FROM guide_profiles" in sql:
                return {"is_verified_local_guide": True}
            return None

        def execute(self, sql: str, params: tuple = ()) -> int:
            self.inserts.append((sql, params))
            return 1

    class _FakeKafka:
        def __init__(self) -> None:
            self.events: list[tuple[str, dict]] = []

        def publish(self, topic: str, payload: dict, key: str | None = None) -> bool:
            self.events.append((topic, payload))
            return True

    from app.core.config import get_settings
    from app.modules.guide_affiliate.service import sign_affiliate_context

    app = create_app()
    app.state.redis = FakeSecurityRedis()
    app.state.db = _FakeDB()
    fake_kafka = _FakeKafka()
    app.state.kafka = fake_kafka
    client = TestClient(app)

    context_token = sign_affiliate_context(
        secret=get_settings().jwt_secret_key,
        partner_id=partner_id,
        destination_id=None,
        itinerary_id=None,
        creator_guide_id=guide_id,
    )
    guide_token = issue_test_token(app, guide_id, "TOUR_GUIDE")
    resp = client.get(
        f"/api/v1/affiliate/redirect?partner_id={partner_id}&context_token={context_token}",
        headers={"Authorization": f"Bearer {guide_token}"},
        follow_redirects=False,
    )
    assert resp.status_code == 307
    assert resp.headers["X-TripMind-Self-Click"] == "true"
    assert resp.headers["X-TripMind-Guide-Share-Pct"] == "0"
    assert len(fake_kafka.events) == 1
    topic, payload = fake_kafka.events[0]
    assert topic == "affiliate_click_events"
    validator.validate(payload)
    assert payload["is_self_click"] is True
    assert payload["estimated_commission_vnd"] == 0


def test_clone_guide_template_creates_personal_trip_and_hydrates_live_share() -> None:
    tpl_id = str(uuid.uuid4())
    guide_id = str(uuid.uuid4())
    traveler_id = str(uuid.uuid4())
    dest_id = str(uuid.uuid4())

    class _CloneCursor:
        def __init__(self, statements: list[tuple[str, tuple]], fetch_holder: dict[str, object]) -> None:
            self._statements = statements
            self._fetch_holder = fetch_holder

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, sql: str, params: tuple = ()) -> None:
            self._statements.append((sql, params))
            if "INSERT INTO itinerary_clones_and_live" in sql:
                self._fetch_holder["clone_row"] = {
                    "id": params[0],
                    "template_id": params[1],
                    "creator_guide_id": params[2],
                    "owner_user_id": params[3],
                    "title": params[4],
                    "version": 1,
                    "is_live": True,
                    "active_stops_json": [
                        {
                            "destination_id": dest_id,
                            "canonical_name": "Bảo tàng Chăm",
                            "category": "CULTURE",
                            "day_number": 1,
                            "time_slot": "08:30",
                        }
                    ],
                    "created_at": "2026-12-14T09:00:00Z",
                }

        def fetchone(self):
            return self._fetch_holder.get("clone_row")

    class _CloneConn:
        def __init__(self, statements: list[tuple[str, tuple]]) -> None:
            self._statements = statements
            self._fetch_holder: dict[str, object] = {}

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def cursor(self):
            return _CloneCursor(self._statements, self._fetch_holder)

        def commit(self) -> None:
            pass

    class _FakeDB:
        def __init__(self) -> None:
            self.statements: list[tuple[str, tuple]] = []

        def fetch_one(self, sql: str, _params: tuple = ()):
            if "FROM guide_itinerary_templates" in sql:
                return {
                    "id": tpl_id,
                    "creator_guide_id": guide_id,
                    "title": "Lịch trình Thổ địa Đà Nẵng",
                    "stops_json": [
                        {
                            "destination_id": dest_id,
                            "canonical_name": "Bảo tàng Chăm",
                            "category": "CULTURE",
                            "day_number": 1,
                            "time_slot": "08:30",
                            "note": "Gặp tại cổng chính",
                        }
                    ],
                    "is_published": True,
                }
            if "FROM itinerary_clones_and_live" in sql:
                return {
                    "id": str(uuid.uuid4()),
                    "creator_guide_id": guide_id,
                    "title": "Lịch trình Thổ địa Đà Nẵng",
                    "version": 1,
                    "is_live": True,
                    "active_stops_json": [
                        {
                            "destination_id": dest_id,
                            "canonical_name": "Bảo tàng Chăm",
                            "category": "CULTURE",
                            "day_number": 1,
                            "time_slot": "08:30",
                        }
                    ],
                    "plan_b_history_json": [],
                    "pickup_pin_lat": None,
                    "pickup_pin_lng": None,
                    "pickup_pin_label": None,
                    "meeting_time_text": None,
                    "updated_at": "2026-12-14T09:00:00Z",
                    "share_revoked_at": None,
                    "is_expired": False,
                }
            return None

        def fetch_all(self, sql: str, _params: tuple = ()):
            if "FROM destinations" in sql:
                return [
                    {
                        "id": dest_id,
                        "canonical_name": "Bảo tàng Chăm",
                        "category": "CULTURE",
                        "latitude": 16.0609,
                        "longitude": 108.2233,
                        "province_code": "48",
                        "data_quality_score": 96,
                    }
                ]
            return []

        def connection(self):
            return _CloneConn(self.statements)

    app = create_app()
    app.state.redis = FakeSecurityRedis()
    fake_db = _FakeDB()
    app.state.db = fake_db
    client = TestClient(app)

    traveler_token = issue_test_token(app, traveler_id, "TRAVELER")
    resp = client.post(
        f"/api/v1/guide/templates/{tpl_id}/clone",
        headers={"Authorization": f"Bearer {traveler_token}"},
        json={},
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body.get("trip_id")
    assert body.get("share_url") == f"/shared/{body['share_token']}"
    assert any("INSERT INTO demo_trips" in sql for sql, _ in fake_db.statements)
    assert any("INSERT INTO trip_stops" in sql for sql, _ in fake_db.statements)

    live_resp = client.get(f"/api/v1/guide/live-shared/{body['share_token']}")
    assert live_resp.status_code == 200
    live_stop = live_resp.json()["active_stops_json"][0]
    assert live_stop["latitude"] == 16.0609
    assert live_stop["longitude"] == 108.2233


# ---------------------------------------------------------------------------
# Phase 4 Tests (T031–T036)
# ---------------------------------------------------------------------------


def test_t031_signed_context_roundtrip_and_tamper_rejection() -> None:
    from app.modules.guide_affiliate.service import (
        sign_affiliate_context,
        sign_sub_id,
        verify_affiliate_context,
    )

    secret = "unit-test-secret-key"
    partner_id = str(uuid.uuid4())
    dest_id = str(uuid.uuid4())
    itin_id = str(uuid.uuid4())
    guide_id = str(uuid.uuid4())

    token = sign_affiliate_context(secret, partner_id, dest_id, itin_id, guide_id)
    verified = verify_affiliate_context(secret, token)
    assert verified is not None
    assert verified["partner_id"] == partner_id
    assert verified["destination_id"] == dest_id
    assert verified["itinerary_id"] == itin_id
    assert verified["creator_guide_id"] == guide_id

    # Tampered token or wrong secret rejected
    assert verify_affiliate_context("wrong-secret", token) is None
    assert verify_affiliate_context(secret, token[:-4] + "XXXX") is None
    assert verify_affiliate_context(secret, "not-a-token") is None

    signed = sign_sub_id(secret, "HOTEL", "clk_1234")
    assert signed.startswith("tm_hotel_clk_1234_")
    assert len(signed.split("_")[-1]) == 8


def test_t031_affiliate_links_and_redirect_context_and_spam_protection() -> None:
    partner_id = str(uuid.uuid4())
    dest_id = str(uuid.uuid4())
    itin_id = str(uuid.uuid4())
    guide_id = str(uuid.uuid4())
    other_guide_id = str(uuid.uuid4())
    traveler_id = str(uuid.uuid4())

    class _RedisWithDedup(FakeSecurityRedis):
        def __init__(self) -> None:
            super().__init__()
            self._kv: dict[str, str] = {}

        def set_str(self, key: str, value: str, ttl_seconds: int | None = None, *, nx: bool = False) -> bool:
            if nx and key in self._kv:
                return False
            self._kv[key] = value
            return True

        def get_str(self, key: str) -> str | None:
            return self._kv.get(key)

    class _FakeDB:
        def __init__(self) -> None:
            self.inserts: list[tuple[str, tuple]] = []

        def fetch_all(self, sql: str, params: tuple = ()):
            if "FROM affiliate_links" in sql:
                return [
                    {
                        "link_id": str(uuid.uuid4()),
                        "partner_id": partner_id,
                        "partner_name": "StayDanang",
                        "service_group": "HOTEL",
                        "destination_id": dest_id,
                        "target_url": "https://partners.tripmind.vn/poi/123",
                        "label": "Đặt phòng gần cầu Rồng",
                        "tracking_param_name": "sub_id",
                        "default_net_commission_vnd": 100_000,
                    }
                ]
            return []

        def fetch_one(self, sql: str, params: tuple = ()):
            if "FROM affiliate_partners" in sql:
                return {
                    "id": partner_id,
                    "partner_name": "StayDanang",
                    "service_group": "HOTEL",
                    "base_url": "https://partners.tripmind.vn/hotel",
                    "tracking_param_name": "sub_id",
                    "default_net_commission_vnd": 100_000,
                    "is_active": True,
                }
            if "FROM affiliate_links" in sql:
                return {
                    "target_url": "https://partners.tripmind.vn/poi/123",
                    "service_group": "HOTEL",
                }
            if "FROM itinerary_clones_and_live" in sql:
                return {"creator_guide_id": guide_id}
            if "FROM guide_profiles" in sql:
                return {"is_verified_local_guide": False}
            if "FROM destinations" in sql:
                return {"admin_unit_id": None}
            return None

        def execute(self, sql: str, params: tuple = ()) -> int:
            self.inserts.append((sql, params))
            return 1

    app = create_app()
    fake_redis = _RedisWithDedup()
    app.state.redis = fake_redis
    fake_db = _FakeDB()
    app.state.db = fake_db
    client = TestClient(app)

    # 1. Per-POI link listing returns signed context_token and server-resolved creator
    links_resp = client.get(f"/api/v1/affiliate/links?destination_id={dest_id}&itinerary_id={itin_id}")
    assert links_resp.status_code == 200
    item = links_resp.json()["items"][0]
    assert item["disclosure_label"] == "Liên kết đối tác"
    assert item["creator_guide_id"] == guide_id
    assert item["destination_id"] == dest_id
    assert item["context_token"]
    assert item["target_url"] == "https://partners.tripmind.vn/poi/123"
    ctx_token = item["context_token"]

    # 2. Caller cannot override creator_guide_id without signed context or itinerary
    override_resp = client.get(
        f"/api/v1/affiliate/redirect?partner_id={partner_id}&creator_guide_id={other_guide_id}",
        follow_redirects=False,
    )
    assert override_resp.status_code == 403
    assert override_resp.json()["error_code"] == "AFFILIATE_CREATOR_OVERRIDE_FORBIDDEN"

    # 3. Conflicting creator_guide_id against signed context is rejected
    mismatch_resp = client.get(
        f"/api/v1/affiliate/redirect?partner_id={partner_id}&context_token={ctx_token}&creator_guide_id={other_guide_id}",
        follow_redirects=False,
    )
    assert mismatch_resp.status_code == 403
    assert mismatch_resp.json()["error_code"] == "AFFILIATE_CONTEXT_MISMATCH"

    # 4. Tampered context token rejected
    bad_tok = client.get(
        f"/api/v1/affiliate/redirect?partner_id={partner_id}&context_token=tampered.token",
        follow_redirects=False,
    )
    assert bad_tok.status_code == 400
    assert bad_tok.json()["error_code"] == "INVALID_AFFILIATE_CONTEXT"

    # 5. Valid redirect uses per-POI URL, server-verified creator, signed sub_id
    traveler_token = issue_test_token(app, traveler_id, "TRAVELER")
    ok_resp = client.get(
        f"/api/v1/affiliate/redirect?partner_id={partner_id}&destination_id={dest_id}&itinerary_id={itin_id}&context_token={ctx_token}",
        headers={"Authorization": f"Bearer {traveler_token}", "X-Session-Fingerprint": "trav-fp-1"},
        follow_redirects=False,
    )
    assert ok_resp.status_code == 307
    assert ok_resp.headers["location"].startswith("https://partners.tripmind.vn/poi/123?")
    assert ok_resp.headers["X-TripMind-Self-Click"] == "false"
    assert ok_resp.headers["X-TripMind-Spam-Blocked"] == "false"
    assert ok_resp.headers["X-TripMind-Guide-Share-Pct"] == "35"

    # 6. Replay/spam click from same session within dedup window yields 0 commission
    spam_resp = client.get(
        f"/api/v1/affiliate/redirect?partner_id={partner_id}&destination_id={dest_id}&itinerary_id={itin_id}&context_token={ctx_token}",
        headers={"Authorization": f"Bearer {traveler_token}", "X-Session-Fingerprint": "trav-fp-1"},
        follow_redirects=False,
    )
    assert spam_resp.status_code == 307
    assert spam_resp.headers["X-TripMind-Spam-Blocked"] == "true"
    assert spam_resp.headers["X-TripMind-Guide-Share-Pct"] == "0"

    # 7. Anonymous self-click matching recorded guide session hash is blocked
    guide_fp = hash_client_fingerprint("guide-session-99", "")
    fake_redis.set_str(f"affiliate:guide_session:{guide_id}", guide_fp)
    sc_resp = client.get(
        f"/api/v1/affiliate/redirect?partner_id={partner_id}&destination_id={dest_id}&itinerary_id={itin_id}&context_token={ctx_token}",
        headers={"X-Session-Fingerprint": "guide-session-99"},
        follow_redirects=False,
    )
    assert sc_resp.status_code == 307
    assert sc_resp.headers["X-TripMind-Self-Click"] == "true"
    assert sc_resp.headers["X-TripMind-Guide-Share-Pct"] == "0"


def test_t032_payout_schedule_and_last_click_selection() -> None:
    from datetime import date, datetime, timezone

    from app.modules.guide_affiliate.service import (
        compute_payout_schedule,
        select_last_click_attribution,
    )

    # Normal month: 2026-01-10 + 45d = 2026-02-24 -> payout 2026-03-15
    maturity, payout = compute_payout_schedule(datetime(2026, 1, 10, 12, 0, tzinfo=timezone.utc))
    assert maturity.date() == date(2026, 2, 24)
    assert payout == date(2026, 3, 15)

    # Year rollover: 2026-11-01 + 45d = 2026-12-16 -> payout 2027-01-15
    maturity2, payout2 = compute_payout_schedule(datetime(2026, 11, 1, 0, 0, tzinfo=timezone.utc))
    assert maturity2.date() == date(2026, 12, 16)
    assert payout2 == date(2027, 1, 15)

    converted_at = datetime(2026, 5, 10, 12, 0, tzinfo=timezone.utc)
    clicks = [
        {"click_id": "too_old", "created_at": datetime(2026, 5, 1, 0, 0, tzinfo=timezone.utc), "is_self_click": False, "is_spam": False},
        {"click_id": "valid_earlier", "created_at": datetime(2026, 5, 6, 0, 0, tzinfo=timezone.utc), "is_self_click": False, "is_spam": False},
        {"click_id": "valid_latest", "created_at": datetime(2026, 5, 9, 0, 0, tzinfo=timezone.utc), "is_self_click": False, "is_spam": False},
        {"click_id": "self_newest", "created_at": datetime(2026, 5, 10, 1, 0, tzinfo=timezone.utc), "is_self_click": True, "is_spam": False},
        {"click_id": "spam_newest", "created_at": datetime(2026, 5, 10, 2, 0, tzinfo=timezone.utc), "is_self_click": False, "is_spam": True},
    ]
    winner = select_last_click_attribution(clicks, converted_at)
    assert winner is not None
    assert winner["click_id"] == "valid_latest"


def test_t032_conversion_reconciliation_and_commission_separation() -> None:
    partner_id = str(uuid.uuid4())
    guide_id = str(uuid.uuid4())
    admin_id = str(uuid.uuid4())
    click_id = "clk_valid123"

    class _FakeDB:
        def __init__(self) -> None:
            self.conversions: dict[str, dict] = {}
            self.payout_batches: dict[tuple[str, str], dict] = {}
            self.audits: list[tuple[str, tuple]] = []

        def fetch_one(self, sql: str, params: tuple = ()):
            if "FROM affiliate_conversions" in sql and "external_conversion_id" in sql:
                return self.conversions.get(params[0])
            if "FROM affiliate_partners" in sql:
                return {"id": partner_id, "service_group": "HOTEL"}
            if "FROM guide_profiles" in sql:
                return {"is_verified_local_guide": True, "commission_tier": "VERIFIED_45", "verified_contributions_count": 3}
            if "FROM affiliate_conversions" in sql and "SUM(" in sql:
                guide_convs = [c for c in self.conversions.values() if c["creator_guide_id"] == params[0]]
                return {
                    "pending_maturity_vnd": sum(c["guide_share_vnd"] for c in guide_convs if c["status"] == "PENDING_MATURITY"),
                    "mature_unpaid_vnd": sum(c["guide_share_vnd"] for c in guide_convs if c["status"] == "MATURE_UNPAID"),
                    "paid_out_vnd": sum(c["guide_share_vnd"] for c in guide_convs if c["status"] == "PAID"),
                    "confirmed_conversion_count": len(guide_convs),
                }
            if "FROM guide_payout_batches" in sql:
                return self.payout_batches.get((params[0], params[1]))
            return None

        def fetch_all(self, sql: str, params: tuple = ()):
            if "FROM affiliate_click_logs" in sql and "GROUP BY service_group" in sql:
                return [
                    {
                        "service_group": "HOTEL",
                        "valid_clicks": 5,
                        "blocked_self_clicks": 1,
                        "net_commission_vnd": 600_000,
                        "guide_share_vnd": 270_000,
                    }
                ]
            if "FROM affiliate_click_logs" in sql:
                return [
                    {
                        "click_id": click_id,
                        "sub_id": "tm_hotel_clk_valid123_abcdef12",
                        "partner_id": partner_id,
                        "service_group": "HOTEL",
                        "creator_guide_id": guide_id,
                        "is_self_click": False,
                        "is_spam": False,
                        "created_at": "2026-01-05T10:00:00Z",
                    }
                ]
            if "FROM affiliate_conversions" in sql and "MATURE_UNPAID" in sql:
                return [c for c in self.conversions.values() if c["creator_guide_id"] == params[0] and c["status"] == "MATURE_UNPAID"]
            return []

        def execute_returning(self, sql: str, params: tuple = ()):
            if "INSERT INTO affiliate_conversions" in sql:
                row = {
                    "id": str(uuid.uuid4()),
                    "external_conversion_id": params[0],
                    "partner_id": params[1],
                    "click_id": params[2],
                    "sub_id": params[3],
                    "service_group": params[4],
                    "creator_guide_id": params[5],
                    "attribution_type": params[6],
                    "converted_at": params[7],
                    "gross_booking_vnd": params[8],
                    "net_commission_vnd": params[9],
                    "guide_share_pct": params[10],
                    "guide_share_vnd": params[11],
                    "platform_share_vnd": params[12],
                    "status": params[13],
                    "maturity_at": params[14],
                    "payout_scheduled_date": params[15],
                    "reconciliation_source": params[16],
                }
                self.conversions[params[0]] = row
                return row
            if "INSERT INTO guide_payout_batches" in sql:
                row = {
                    "id": str(uuid.uuid4()),
                    "guide_user_id": params[0],
                    "payout_month": params[1],
                    "scheduled_payout_date": params[2],
                    "total_payout_vnd": params[3],
                    "conversion_count": params[4],
                    "status": "SCHEDULED",
                }
                self.payout_batches[(params[0], params[1])] = row
                return row
            return None

        def execute(self, sql: str, params: tuple = ()) -> int:
            if "INSERT INTO audit_logs" in sql:
                self.audits.append((sql, params))
            if "UPDATE affiliate_conversions" in sql and "PAID" in sql:
                batch_id, conv_ids = params[0], params[1]
                for c in self.conversions.values():
                    if c["id"] in conv_ids:
                        c["status"] = "PAID"
                        c["payout_batch_id"] = batch_id
            return 1

    app = create_app()
    app.state.redis = FakeSecurityRedis()
    fake_db = _FakeDB()
    app.state.db = fake_db
    client = TestClient(app)

    guide_tok = issue_test_token(app, guide_id, "TOUR_GUIDE")
    admin_tok = issue_test_token(app, admin_id, "ADMIN")

    # Clicks alone are NOT payout-eligible
    sum_before = client.get("/api/v1/guide/commission-summary", headers={"Authorization": f"Bearer {guide_tok}"})
    assert sum_before.status_code == 200
    assert sum_before.json()["estimated_click_commission_vnd"] == 270_000
    assert sum_before.json()["mature_unpaid_vnd"] == 0
    assert sum_before.json()["payout_eligible"] is False

    # Non-admin cannot reconcile
    forbid = client.post(
        "/api/v1/affiliate/conversions/reconcile",
        headers={"Authorization": f"Bearer {guide_tok}"},
        json={
            "external_conversion_id": "conv_001",
            "partner_id": partner_id,
            "click_id": click_id,
            "converted_at": "2026-01-10T12:00:00Z",
            "net_commission_vnd": 500_000,
        },
    )
    assert forbid.status_code == 403

    # Admin reconciles confirmed conversion (45% of 500,000 = 225,000 VND)
    rec = client.post(
        "/api/v1/affiliate/conversions/reconcile",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={
            "external_conversion_id": "conv_001",
            "partner_id": partner_id,
            "click_id": click_id,
            "converted_at": "2026-01-10T12:00:00Z",
            "gross_booking_vnd": 5_000_000,
            "net_commission_vnd": 500_000,
            "reconciliation_source": "partner_fixture",
        },
    )
    assert rec.status_code == 200
    rec_body = rec.json()
    assert rec_body["idempotent_replay"] is False
    assert rec_body["guide_share_pct"] == 45
    assert rec_body["guide_share_vnd"] == 225_000
    assert rec_body["platform_share_vnd"] == 275_000
    assert rec_body["payout_scheduled_date"] == "2026-03-15"
    assert rec_body["status"] == "MATURE_UNPAID"  # past maturity relative to 2026-12-26

    # Replaying identical external_conversion_id is idempotent
    rec_replay = client.post(
        "/api/v1/affiliate/conversions/reconcile",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={
            "external_conversion_id": "conv_001",
            "partner_id": partner_id,
            "click_id": click_id,
            "converted_at": "2026-01-10T12:00:00Z",
            "net_commission_vnd": 500_000,
        },
    )
    assert rec_replay.status_code == 200
    assert rec_replay.json()["idempotent_replay"] is True
    assert len(fake_db.conversions) == 1

    # Now mature unpaid >= 200,000 -> payout_eligible = True
    sum_after = client.get("/api/v1/guide/commission-summary", headers={"Authorization": f"Bearer {guide_tok}"})
    assert sum_after.json()["mature_unpaid_vnd"] == 225_000
    assert sum_after.json()["payout_eligible"] is True

    # Schedule payout batch (idempotent per guide + payout_month)
    pay = client.post(
        "/api/v1/guide/payouts/schedule",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={"guide_user_id": guide_id, "payout_month": "2026-03"},
    )
    assert pay.status_code == 200
    assert pay.json()["total_payout_vnd"] == 225_000
    assert pay.json()["idempotent_replay"] is False
    assert fake_db.conversions["conv_001"]["status"] == "PAID"

    pay_replay = client.post(
        "/api/v1/guide/payouts/schedule",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={"guide_user_id": guide_id, "payout_month": "2026-03"},
    )
    assert pay_replay.status_code == 200
    assert pay_replay.json()["idempotent_replay"] is True


def test_t033_inquiry_inbox_ownership_and_status_transitions() -> None:
    guide_id = str(uuid.uuid4())
    other_guide_id = str(uuid.uuid4())
    traveler_id = str(uuid.uuid4())

    class _FakeDB:
        def __init__(self) -> None:
            self.inquiries: dict[str, dict] = {}

        def fetch_one(self, sql: str, params: tuple = ()):
            if "FROM guide_profiles" in sql:
                return {"user_id": params[0]} if params[0] in {guide_id, other_guide_id} else None
            if "FROM micro_tour_inquiries" in sql:
                return self.inquiries.get(params[0])
            return None

        def fetch_all(self, sql: str, params: tuple = ()):
            if "FROM micro_tour_inquiries" in sql:
                if "guide_user_id = %s::uuid" in sql:
                    return [r for r in self.inquiries.values() if r["guide_user_id"] == params[0]]
                if "traveler_user_id = %s::uuid" in sql:
                    return [r for r in self.inquiries.values() if r["traveler_user_id"] == params[0]]
                return list(self.inquiries.values())
            return []

        def execute_returning(self, sql: str, params: tuple = ()):
            if "INSERT INTO micro_tour_inquiries" in sql:
                row = {
                    "id": params[0],
                    "guide_user_id": params[1],
                    "traveler_user_id": params[2],
                    "province_code": params[3],
                    "preferred_date": str(params[4]),
                    "group_size": params[5],
                    "message": params[6],
                    "status": "PENDING",
                    "guide_response_note": None,
                    "created_at": "2026-12-26T10:00:00Z",
                }
                self.inquiries[row["id"]] = row
                return row
            if "UPDATE micro_tour_inquiries" in sql:
                inq = self.inquiries.get(params[2])
                if not inq:
                    return None
                inq["status"] = params[0]
                inq["guide_response_note"] = params[1]
                return inq
            return None

    app = create_app()
    app.state.redis = FakeSecurityRedis()
    app.state.db = _FakeDB()
    client = TestClient(app)

    guide_tok = issue_test_token(app, guide_id, "TOUR_GUIDE")
    other_guide_tok = issue_test_token(app, other_guide_id, "TOUR_GUIDE")
    traveler_tok = issue_test_token(app, traveler_id, "TRAVELER")

    # Self-inquiry rejected
    self_resp = client.post(
        "/api/v1/guide/micro-tour-inquiries",
        headers={"Authorization": f"Bearer {guide_tok}"},
        json={
            "guide_user_id": guide_id,
            "province_code": "48",
            "preferred_date": "2027-01-15",
            "group_size": 2,
            "message": "Self inquiry test",
        },
    )
    assert self_resp.status_code == 400
    assert self_resp.json()["error_code"] == "CANNOT_INQUIRE_SELF"

    # Traveler submits inquiry
    create_resp = client.post(
        "/api/v1/guide/micro-tour-inquiries",
        headers={"Authorization": f"Bearer {traveler_tok}"},
        json={
            "guide_user_id": guide_id,
            "province_code": "48",
            "preferred_date": "2027-01-15",
            "group_size": 4,
            "message": "Cần HDV đi Bà Nà buổi sáng",
        },
    )
    assert create_resp.status_code == 201
    inq_id = create_resp.json()["id"]
    assert create_resp.json()["non_ota"] is True

    # Inbox isolation
    assert len(client.get("/api/v1/guide/micro-tour-inquiries", headers={"Authorization": f"Bearer {guide_tok}"}).json()["items"]) == 1
    assert len(client.get("/api/v1/guide/micro-tour-inquiries", headers={"Authorization": f"Bearer {other_guide_tok}"}).json()["items"]) == 0
    assert len(client.get("/api/v1/guide/micro-tour-inquiries", headers={"Authorization": f"Bearer {traveler_tok}"}).json()["items"]) == 1

    # Other guide cannot update status
    forbid = client.patch(
        f"/api/v1/guide/micro-tour-inquiries/{inq_id}/status",
        headers={"Authorization": f"Bearer {other_guide_tok}"},
        json={"status": "CONTACTED", "note": "Nope"},
    )
    assert forbid.status_code == 403

    # Owner guide: PENDING -> CONTACTED -> ACCEPTED
    ok1 = client.patch(
        f"/api/v1/guide/micro-tour-inquiries/{inq_id}/status",
        headers={"Authorization": f"Bearer {guide_tok}"},
        json={"status": "CONTACTED", "note": "Đã gọi xác nhận giờ đón"},
    )
    assert ok1.status_code == 200
    assert ok1.json()["status"] == "CONTACTED"

    ok2 = client.patch(
        f"/api/v1/guide/micro-tour-inquiries/{inq_id}/status",
        headers={"Authorization": f"Bearer {guide_tok}"},
        json={"status": "ACCEPTED", "note": "Chốt lịch"},
    )
    assert ok2.status_code == 200

    # Invalid reverse transition ACCEPTED -> PENDING
    bad_tr = client.patch(
        f"/api/v1/guide/micro-tour-inquiries/{inq_id}/status",
        headers={"Authorization": f"Bearer {guide_tok}"},
        json={"status": "PENDING"},
    )
    assert bad_tr.status_code == 409


def test_t034_badge_unique_contributions_and_revoke_without_altering_settled_conversions() -> None:
    guide_id = str(uuid.uuid4())
    admin_id = str(uuid.uuid4())

    class _FakeDB:
        def __init__(self) -> None:
            self.profile = {
                "user_id": guide_id,
                "display_name": "Minh Local",
                "verified_contributions_count": 0,
                "is_verified_local_guide": False,
                "commission_tier": "STANDARD_35",
                "badge_awarded_at": None,
            }
            self.contributions: dict[str, dict] = {}
            self.audits: list[tuple[str, tuple]] = []

        def fetch_one(self, sql: str, params: tuple = ()):
            if "FROM guide_profiles" in sql:
                return self.profile if params[0] == guide_id else None
            if "FROM guide_verified_contributions" in sql and "COUNT(*)" in sql:
                cnt = sum(1 for c in self.contributions.values() if c["guide_user_id"] == params[0] and c["status"] == "APPROVED")
                return {"cnt": cnt}
            if "FROM guide_verified_contributions" in sql:
                return self.contributions.get(params[0])
            return None

        def execute_returning(self, sql: str, params: tuple = ()):
            if "UPDATE guide_profiles" in sql:
                self.profile["verified_contributions_count"] = params[0]
                self.profile["is_verified_local_guide"] = params[1]
                self.profile["commission_tier"] = params[2]
                if params[1] and not self.profile["badge_awarded_at"]:
                    self.profile["badge_awarded_at"] = "2026-12-26T10:00:00Z"
                return dict(self.profile)
            return None

        def execute(self, sql: str, params: tuple = ()) -> int:
            if "INSERT INTO guide_verified_contributions" in sql:
                self.contributions[params[1]] = {
                    "guide_user_id": params[0],
                    "contribution_id": params[1],
                    "source_type": params[2],
                    "status": "APPROVED",
                    "approved_by": params[3],
                }
            elif "UPDATE guide_verified_contributions" in sql:
                row = self.contributions.get(params[2])
                if row:
                    row["status"] = "REVOKED"
                    row["revoked_by"] = params[0]
                    row["revoke_reason"] = params[1]
            elif "INSERT INTO audit_logs" in sql:
                self.audits.append((sql, params))
            return 1

    app = create_app()
    app.state.redis = FakeSecurityRedis()
    fake_db = _FakeDB()
    app.state.db = fake_db
    client = TestClient(app)
    admin_tok = issue_test_token(app, admin_id, "ADMIN")

    # Approve c1 twice -> counted only once
    r1 = client.post(
        f"/api/v1/guide/profile/{guide_id}/verify-contribution",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={"contribution_id": "contrib-1"},
    )
    assert r1.status_code == 200
    assert r1.json()["verified_contributions_count"] == 1
    assert r1.json()["already_counted"] is False

    r1_dup = client.post(
        f"/api/v1/guide/profile/{guide_id}/verify-contribution",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={"contribution_id": "contrib-1"},
    )
    assert r1_dup.status_code == 200
    assert r1_dup.json()["verified_contributions_count"] == 1
    assert r1_dup.json()["already_counted"] is True

    # c2 + c3 reach threshold -> VERIFIED_45
    client.post(
        f"/api/v1/guide/profile/{guide_id}/verify-contribution",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={"contribution_id": "contrib-2"},
    )
    r3 = client.post(
        f"/api/v1/guide/profile/{guide_id}/verify-contribution",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={"contribution_id": "contrib-3"},
    )
    assert r3.status_code == 200
    assert r3.json()["is_verified_local_guide"] is True
    assert r3.json()["commission_tier"] == "VERIFIED_45"

    # Revoke c3 -> count drops to 2, reverts to STANDARD_35 with audit log
    rev = client.post(
        f"/api/v1/guide/profile/{guide_id}/revoke-contribution/contrib-3",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={"reason": "Invalid source evidence"},
    )
    assert rev.status_code == 200
    assert rev.json()["verified_contributions_count"] == 2
    assert rev.json()["is_verified_local_guide"] is False
    assert rev.json()["commission_tier"] == "STANDARD_35"
    assert len(fake_db.audits) >= 1


def test_t035_studio_owner_scoped_templates_and_multi_stop() -> None:
    guide_id = str(uuid.uuid4())
    other_guide_id = str(uuid.uuid4())
    dest_a = str(uuid.uuid4())
    dest_b = str(uuid.uuid4())

    class _FakeDB:
        def __init__(self) -> None:
            self.templates: list[dict] = [
                {
                    "id": str(uuid.uuid4()),
                    "creator_guide_id": other_guide_id,
                    "province_code": "48",
                    "title": "Other Guide Template",
                    "is_published": True,
                    "clone_count": 99,
                    "stops_json": [],
                }
            ]

        def fetch_one(self, sql: str, params: tuple = ()):
            return None

        def fetch_all(self, sql: str, params: tuple = ()):
            if "FROM destinations" in sql:
                return [
                    {"destination_id": dest_a, "canonical_name": "Cầu Rồng", "category": "SIGHTSEEING"},
                    {"destination_id": dest_b, "canonical_name": "Chợ Hàn", "category": "FOOD"},
                ]
            if "WHERE t.creator_guide_id = %s::uuid" in sql:
                return [t for t in self.templates if t["creator_guide_id"] == params[0]]
            return [t for t in self.templates if t["is_published"]]

        def execute_returning(self, sql: str, params: tuple = ()):
            row = {
                "id": params[0],
                "creator_guide_id": params[1],
                "province_code": params[2],
                "title": params[3],
                "description": params[4],
                "stops_json": json.loads(params[5]),
                "is_published": params[6],
                "clone_count": 0,
                "created_at": "2026-12-26T10:00:00Z",
            }
            self.templates.append(row)
            return row

    app = create_app()
    app.state.redis = FakeSecurityRedis()
    app.state.db = _FakeDB()
    client = TestClient(app)
    guide_tok = issue_test_token(app, guide_id, "TOUR_GUIDE")

    # Create multi-stop template across 2 days
    created = client.post(
        "/api/v1/guide/templates",
        headers={"Authorization": f"Bearer {guide_tok}"},
        json={
            "province_code": "48",
            "title": "Đà Nẵng 2 ngày",
            "stops": [
                {"destination_id": dest_a, "day_number": 1, "time_slot": "09:00"},
                {"destination_id": dest_b, "day_number": 2, "time_slot": "10:30"},
            ],
            "is_published": False,
        },
    )
    assert created.status_code == 201
    assert created.json()["stop_count"] == 2
    assert created.json()["days_count"] == 2

    # Studio listing returns ONLY own templates and clone stats (excludes other guide's 99 clones)
    studio = client.get("/api/v1/guide/studio/templates", headers={"Authorization": f"Bearer {guide_tok}"})
    assert studio.status_code == 200
    body = studio.json()
    assert body["stats"]["total_templates"] == 1
    assert body["stats"]["published_templates"] == 0
    assert body["stats"]["total_clones"] == 0
    assert all(item["creator_guide_id"] == guide_id for item in body["items"])


def test_t036_live_version_conflict_pin_checklist_reminder_and_two_client_delivery() -> None:
    from app.core.security import hash_api_key

    itin_id = str(uuid.uuid4())
    guide_id = str(uuid.uuid4())
    traveler_id = str(uuid.uuid4())
    dest_a = str(uuid.uuid4())
    dest_b = str(uuid.uuid4())
    dest_c = str(uuid.uuid4())
    raw_token = "live_test_token_t036"
    token_hash = hash_api_key(raw_token)

    class _FakeDB:
        def __init__(self) -> None:
            self.row = {
                "id": itin_id,
                "template_id": None,
                "creator_guide_id": guide_id,
                "owner_user_id": traveler_id,
                "title": "Live Trip",
                "version": 1,
                "is_live": True,
                "active_stops_json": [
                    {"destination_id": dest_a, "canonical_name": "Stop 0", "category": "SIGHTSEEING"},
                    {"destination_id": dest_b, "canonical_name": "Stop 1", "category": "FOOD"},
                ],
                "plan_b_history_json": [],
                "pickup_pin_lat": None,
                "pickup_pin_lng": None,
                "pickup_pin_label": None,
                "meeting_time_text": None,
                "checklist_json": [],
                "meeting_reminder_text": None,
                "meeting_reminder_at": None,
                "share_token_hash": token_hash,
                "share_revoked_at": None,
                "is_expired": False,
                "updated_at": "2026-12-26T10:00:00Z",
            }

        def fetch_one(self, sql: str, params: tuple = ()):
            if "WHERE id = %s::uuid" in sql:
                return dict(self.row) if params[0] == itin_id else None
            if "WHERE share_token_hash = %s" in sql:
                return dict(self.row) if params[0] == token_hash else None
            return None

        def fetch_all(self, sql: str, params: tuple = ()):
            if "FROM destinations" in sql:
                return [
                    {"destination_id": dest_c, "id": dest_c, "canonical_name": "Plan B Café", "category": "FOOD", "latitude": 16.05, "longitude": 108.21, "province_code": "48", "data_quality_score": 95},
                    {"destination_id": dest_a, "id": dest_a, "canonical_name": "Stop 0", "category": "SIGHTSEEING", "latitude": 16.06, "longitude": 108.22, "province_code": "48", "data_quality_score": 90},
                ]
            return []

        def execute_returning(self, sql: str, params: tuple = ()):
            if "checklist_json = COALESCE" in sql:
                self.row["version"] += 1
                if params[0] is not None:
                    self.row["pickup_pin_lat"] = params[0]
                if params[1] is not None:
                    self.row["pickup_pin_lng"] = params[1]
                if params[2] is not None:
                    self.row["pickup_pin_label"] = params[2]
                if params[3] is not None:
                    self.row["meeting_time_text"] = params[3]
                if params[4] is not None:
                    self.row["checklist_json"] = json.loads(params[4])
                if params[5] is not None:
                    self.row["meeting_reminder_text"] = params[5]
                if params[6] is not None:
                    self.row["meeting_reminder_at"] = params[6]
                return dict(self.row)
            if "UPDATE itinerary_clones_and_live" in sql and "plan_b_history_json" in sql:
                self.row["version"] += 1
                self.row["active_stops_json"] = json.loads(params[0])
                self.row["plan_b_history_json"] = json.loads(params[1])
                if params[2] is not None:
                    self.row["pickup_pin_lat"] = params[2]
                if params[3] is not None:
                    self.row["pickup_pin_lng"] = params[3]
                if params[4] is not None:
                    self.row["pickup_pin_label"] = params[4]
                if params[5] is not None:
                    self.row["meeting_time_text"] = params[5]
                return dict(self.row)
            return None

        def execute(self, sql: str, params: tuple = ()) -> int:
            if "share_revoked_at" in sql:
                self.row["share_revoked_at"] = "2026-12-26T11:00:00Z"
            return 1

    app = create_app()
    app.state.redis = FakeSecurityRedis()
    fake_db = _FakeDB()
    app.state.db = fake_db
    client = TestClient(app)
    owner_tok = issue_test_token(app, traveler_id, "TRAVELER")

    # Guest polls with since_version=1 before any update -> 304 Not Modified
    not_mod = client.get(f"/api/v1/guide/live-shared/{raw_token}?since_version=1")
    assert not_mod.status_code == 304

    # Non-zero stop_index=1 swap works and bumps version to 2
    swap = client.post(
        f"/api/v1/guide/live-itineraries/{itin_id}/plan-b",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={
            "stop_index": 1,
            "plan_b_destination_id": dest_c,
            "reason": "Trời mưa",
            "expected_version": 1,
        },
    )
    assert swap.status_code == 200
    assert swap.json()["version"] == 2
    assert swap.json()["active_stops_json"][1]["destination_id"] == dest_c

    # Stale expected_version=1 rejected with 409 conflict
    conflict = client.post(
        f"/api/v1/guide/live-itineraries/{itin_id}/plan-b",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={
            "stop_index": 1,
            "plan_b_destination_id": dest_c,
            "reason": "Stale update",
            "expected_version": 1,
        },
    )
    assert conflict.status_code == 409
    assert conflict.json()["error_code"] == "LIVE_VERSION_CONFLICT"

    # Update pickup pin, checklist, and meeting reminder -> version 3
    live_state = client.patch(
        f"/api/v1/guide/live-itineraries/{itin_id}/live-state",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={
            "pickup_pin_lat": 16.061,
            "pickup_pin_lng": 108.227,
            "pickup_pin_label": "Cổng Tây cầu Rồng",
            "meeting_time_text": "18:30",
            "checklist": [{"label": "Mang áo mưa", "done": False}],
            "meeting_reminder_text": "Tập trung trước 15 phút",
            "expected_version": 2,
        },
    )
    assert live_state.status_code == 200
    assert live_state.json()["version"] == 3

    # Guest receives v3 via polling and SSE stream
    poll = client.get(f"/api/v1/guide/live-shared/{raw_token}?since_version=1")
    assert poll.status_code == 200
    assert poll.headers["etag"] == '"v3"'
    assert poll.json()["version"] == 3
    assert poll.json()["pickup_pin_label"] == "Cổng Tây cầu Rồng"
    assert poll.json()["checklist_json"][0]["label"] == "Mang áo mưa"
    assert poll.json()["meeting_reminder_text"] == "Tập trung trước 15 phút"

    sse = client.get(f"/api/v1/guide/live-shared/{raw_token}/events?since_version=1&max_events=1")
    assert sse.status_code == 200
    assert "text/event-stream" in sse.headers["content-type"]
    assert "event: live_update" in sse.text
    assert '"version": 3' in sse.text

    # Revoked share stops both polling and SSE with 410 Gone
    rev = client.delete(f"/api/v1/guide/live-itineraries/{itin_id}/share", headers={"Authorization": f"Bearer {owner_tok}"})
    assert rev.status_code == 204
    assert client.get(f"/api/v1/guide/live-shared/{raw_token}").status_code == 410
    assert client.get(f"/api/v1/guide/live-shared/{raw_token}/events").status_code == 410
