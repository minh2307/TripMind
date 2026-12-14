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

    app = create_app()
    app.state.redis = FakeSecurityRedis()
    app.state.db = _FakeDB()
    fake_kafka = _FakeKafka()
    app.state.kafka = fake_kafka
    client = TestClient(app)

    guide_token = issue_test_token(app, guide_id, "TOUR_GUIDE")
    resp = client.get(
        f"/api/v1/affiliate/redirect?partner_id={partner_id}&creator_guide_id={guide_id}",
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
