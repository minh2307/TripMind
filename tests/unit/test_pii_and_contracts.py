"""Unit tests for PII redaction, Vietnamese normalization, RFC 7807 errors, and FastAPI thin routes."""

from __future__ import annotations

import sys
import uuid
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
API_DIR = ROOT / "services" / "api"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(API_DIR) not in sys.path:
    sys.path.insert(0, str(API_DIR))

from app.core.pii import normalize_vi_text, redact_pii_text, strip_pii_keys
from app.core.security import hash_api_key
from auth_helpers import FakeSecurityRedis, issue_test_token
from app.main import create_app
from pipelines.tripmind_de.contracts import BreakingSchemaError, validate_bronze_schema_compatibility
from pipelines.tripmind_de.text_utils import haversine_meters, name_similarity


class _FakeDB:
    def __init__(self) -> None:
        self.executed: list[tuple[str, tuple]] = []

    def ping(self) -> bool:
        return True

    def fetch_one(self, sql: str, params: tuple = ()):
        if "FROM demo_trips" in sql:
            return {"owner_user_id": self.owner}
        if "COUNT(*)::int AS cnt FROM demo_itinerary_drafts" in sql:
            return {"cnt": 2}
        if "SUM(estimated_cost_usd)" in sql:
            return {"total_usd": 0.0}
        if "demo_share_links" in sql:
            return {
                "expires_at": None,
                "revoked_at": "2026-12-09T00:00:00Z",
                "is_expired": False,
                "title": "Demo",
                "start_date": "2026-12-10",
                "end_date": "2026-12-11",
                "transport_mode": "CAR",
                "draft_status": "PROPOSED",
                "itinerary_json": {},
            }
        return None

    def fetch_all(self, sql: str, params: tuple = ()):
        return []

    def execute(self, sql: str, params: tuple = ()) -> int:
        self.executed.append((sql, params))
        return 1


class _FakeRedis:
    def ping(self) -> bool:
        return True

    def get_json(self, _key: str):
        return None

    def set_json(self, _key: str, _val, ttl_seconds: int = 60) -> None:
        return None


class _FakeKafka:
    def __init__(self) -> None:
        self.published: list[tuple[str, dict]] = []

    def ping(self) -> bool:
        return True

    def publish(self, topic: str, payload: dict, key: str | None = None) -> bool:
        self.published.append((topic, payload))
        return True


class _FakeIceberg:
    def ping(self) -> bool:
        return True

    def list_quarantine_records(self, limit: int = 50):
        return []


def test_pii_redaction_and_vi_normalization() -> None:
    text = "Lien he user@example.com hoac 0905123456 tu IP 192.168.1.50 voi tm_live_abcdef123456"
    redacted = redact_pii_text(text) or ""
    assert "user@example.com" not in redacted
    assert "0905123456" not in redacted
    assert "192.168.1.50" not in redacted
    assert "tm_live_abcdef123456" not in redacted

    cleaned = strip_pii_keys({"email": "a@b.vn", "api_key": "secret", "opening_hours": "07:00-18:00"})
    assert "email" not in cleaned
    assert "api_key" not in cleaned
    assert cleaned["opening_hours"] == "07:00-18:00"

    assert normalize_vi_text("Thành phố Đà Nẵng") == "thanh pho da nang"


def test_spatial_distance_and_breaking_schema() -> None:
    dist = haversine_meters(16.0592, 108.2468, 16.0594, 108.2470)
    assert dist < 50.0
    assert name_similarity("Bãi biển Mỹ Khê", "Bai bien My Khe") == 1.0

    try:
        validate_bronze_schema_compatibility(
            [
                {
                    "ingestion_id": "1",
                    "pipeline_run_id": "2",
                    "source_name": "OSM",
                    "source_record_id": "3",
                    "province_code": "48",
                    "raw_payload_json": "{}",
                    "collected_at": "2026-12-10",
                    "payload_checksum": "abc",
                    "latitude": "BAD_STRING_TYPE",
                }
            ]
        )
        raise AssertionError("Expected BreakingSchemaError")
    except BreakingSchemaError:
        pass


def test_api_health_feedback_pii_redaction_and_guards() -> None:
    app = create_app()
    app.state.redis = FakeSecurityRedis()
    app.state.db = _FakeDB()
    app.state.redis = FakeSecurityRedis()
    fake_kafka = _FakeKafka()
    app.state.kafka = fake_kafka
    app.state.iceberg = _FakeIceberg()

    client = TestClient(app)

    assert client.get("/health").status_code == 200
    assert client.get("/ready").status_code == 200

    # Feedback endpoint redacts PII before Kafka produce
    dest_id = str(uuid.uuid4())
    resp = client.post(
        f"/api/v1/destinations/{dest_id}/feedback",
        json={
            "issue_type": "WRONG_HOURS",
            "suggested_fields": {"email": "leak@example.com", "opening_hours": "08:00-20:00"},
            "note": "Bao cao tu khach hang test@gmail.com sdt 0912345678",
        },
    )
    assert resp.status_code == 202
    assert len(fake_kafka.published) == 1
    topic, payload = fake_kafka.published[0]
    assert topic == "poi_feedback_events"
    assert "test@gmail.com" not in (payload["note_redacted"] or "")
    assert "0912345678" not in (payload["note_redacted"] or "")
    assert "email" not in (payload["suggested_fields"] or {})

    # Revoked ShareLink returns 410 Gone in RFC 7807 format
    share_resp = client.get("/api/v1/demo/shared-trips/some-token")
    assert share_resp.status_code == 410
    assert share_resp.json()["error_code"] == "SHARE_LINK_EXPIRED_OR_REVOKED"

    # Demo AI draft cap (>2) returns 409 Conflict
    user_id = str(uuid.uuid4())
    app.state.db.owner = user_id
    token = issue_test_token(app, user_id, "DEMO_USER")
    plan_resp = client.post(
        "/api/v1/demo/agent/plan",
        headers={"Authorization": f"Bearer {token}"},
        json={"trip_id": str(uuid.uuid4()), "prompt": "Da Nang 2 ngay", "transport_mode": "CAR"},
    )
    assert plan_resp.status_code == 409
    assert plan_resp.json()["error_code"] == "DEMO_DRAFT_LIMIT_EXCEEDED"
    assert hash_api_key("abc") != "abc"
