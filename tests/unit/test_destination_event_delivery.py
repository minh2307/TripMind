"""Feedback ACKs require durability; telemetry must not hold search responses."""

import sys
import threading
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "services/api"))
from app.db.kafka_bus import KafkaEventBus
from app.main import create_app
from auth_helpers import FakeSecurityRedis


def client_with(kafka):
    app = create_app()
    app.state.redis = FakeSecurityRedis()
    app.state.kafka = kafka
    app.state.db = object()
    return TestClient(app)


@pytest.mark.parametrize("mode", ["missing", "failed", "exception"])
def test_feedback_failure_is_retryable_not_accepted(mode):
    class Bus:
        def publish(self, *args, **kwargs):
            if mode == "exception":
                raise RuntimeError("broker offline")
            return False
    response = client_with(None if mode == "missing" else Bus()).post(
        f"/api/v1/destinations/{uuid.uuid4()}/feedback", json={"issue_type": "WRONG_HOURS"},
    )
    assert response.status_code == 503
    assert response.json()["error_code"] == "FEEDBACK_DELIVERY_UNAVAILABLE"


def test_feedback_retry_reuses_logical_event_identity():
    events = []
    class Bus:
        def publish(self, topic, payload, key=None):
            events.append((payload, key))
            return True
    client = client_with(Bus())
    event_id, destination_id = str(uuid.uuid4()), str(uuid.uuid4())
    for _ in range(2):
        response = client.post(
            f"/api/v1/destinations/{destination_id}/feedback",
            headers={"Idempotency-Key": event_id},
            json={"issue_type": "WRONG_HOURS", "note": "reviewer@example.com"},
        )
        assert response.status_code == 202
        assert response.json()["event_id"] == event_id
        assert response.json()["status"] == "queued"
    assert {item[0]["event_id"] for item in events} == {event_id}
    assert {item[1] for item in events} == {destination_id}
    assert "reviewer@example.com" not in str(events)


def test_cache_hit_returns_while_broker_publish_is_blocked(monkeypatch):
    started, release = threading.Event(), threading.Event()
    bus = KafkaEventBus("unused:9092", "specs/kafka")
    def blocked_publish(*args, **kwargs):
        started.set()
        assert release.wait(5)
        return False
    monkeypatch.setattr(bus, "publish", blocked_publish)
    client = client_with(bus)
    client.app.state.redis.get_json = lambda key: {"items": [], "total": 0}
    completed = threading.Event()
    responses = []
    def search():
        responses.append(client.get("/api/v1/destinations?q=reviewer@example.com"))
        completed.set()
    request = threading.Thread(target=search)
    request.start()
    try:
        assert started.wait(2)
        assert completed.wait(1), "search waited for the Kafka ACK"
        assert responses[0].status_code == 200
    finally:
        release.set()
        request.join(5)
        bus.close()


def test_telemetry_queue_is_bounded_and_records_drops(monkeypatch):
    bus = KafkaEventBus("unused:9092", "specs/kafka", telemetry_queue_size=1)
    release, started = threading.Event(), threading.Event()
    def blocked_publish(*args, **kwargs):
        started.set()
        release.wait(5)
        return True
    monkeypatch.setattr(bus, "publish", blocked_publish)
    event = {"event_id": str(uuid.uuid4()), "event_time": "2026-12-12T00:00:00Z",
             "schema_version": "1.0.0", "result_count": 0, "zero_result": True}
    try:
        assert bus.publish_best_effort("search_telemetry_events", event)
        assert started.wait(1)
        assert bus.publish_best_effort("search_telemetry_events", event)
        assert not bus.publish_best_effort("search_telemetry_events", event)
        assert bus.telemetry_dropped == 1
    finally:
        release.set()
        bus.close()
