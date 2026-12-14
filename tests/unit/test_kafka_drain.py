"""Continuous bounded drain handles all topics and durable deterministic actions."""

import json
import uuid
from types import SimpleNamespace

from kafka.structs import TopicPartition

from pipelines.tripmind_de import kafka_microbatch as job
from pipelines.tripmind_de.settings import get_pipeline_settings


def test_trigger_is_persisted_then_dispatched_and_replay_has_same_action(monkeypatch):
    trace = []
    monkeypatch.setattr(job, "get_iceberg_catalog", lambda _: object())
    def append(cat, table, rows, keys):
        if rows:
            trace.append((table, rows))
        return len(rows)
    monkeypatch.setattr(job, "append_idempotent", append)
    event_id = str(uuid.uuid4())
    event = {"event_id": event_id, "event_time": "2026-12-12T00:00:00Z",
             "schema_version": "1.0.0", "source_name": "OSM_OVERPASS_GEOFABRIK",
             "trigger_reason": "STALE_REFRESH"}
    for _ in range(2):
        result = job.process_kafka_messages(
            get_pipeline_settings(), [], [], trigger_messages=[json.dumps(event)],
            trigger_handler=lambda ev: trace.append(("action", ev["event_id"])),
        )
        assert result["triggers_ingested"] == 1
    assert [entry[0] for entry in trace] == ["bronze.stream_pipeline_triggers", "action"] * 2
    assert trace[1][1] == trace[3][1] == event_id


def test_four_topic_consumer_schedules_refresh_on_replay_even_zero_inserted(monkeypatch):
    event_id = str(uuid.uuid4())
    event = {"event_id": event_id, "event_time": "2026-12-12T00:00:00Z",
             "schema_version": "1.0.0", "result_count": 0, "zero_result": True}
    record = SimpleNamespace(topic="search_telemetry_events", partition=0, offset=12,
                             value=json.dumps(event).encode())
    refreshes = []
    committed = []
    class Consumer:
        def __init__(self, *topics, **kwargs):
            assert "pipeline_trigger_events" in topics
        def poll(self, **kwargs):
            return {TopicPartition("search_telemetry_events", 0): [record]}
        def commit(self):
            committed.append(len(refreshes))
        def close(self):
            pass
    monkeypatch.setattr(job, "KafkaConsumer", Consumer)
    monkeypatch.setattr(job, "get_iceberg_catalog", lambda _: object())
    monkeypatch.setattr(job, "append_idempotent", lambda *args: 0)
    for _ in range(2):
        job.consume_kafka_microbatch(get_pipeline_settings(), refresh_handler=refreshes.append)
    assert len(refreshes) == 2 and refreshes[0] == refreshes[1]
    assert committed == [1, 2]


def test_drain_reuses_consumer_and_stops_at_deadline(monkeypatch):
    now = [0.0]
    created, closed = [], []
    class Consumer:
        def __init__(self, *args, **kwargs):
            created.append(True)
        def poll(self, **kwargs):
            now[0] += kwargs["timeout_ms"] / 1000
            return {}
        def close(self):
            closed.append(True)
    monkeypatch.setattr(job, "KafkaConsumer", Consumer)
    monkeypatch.setattr(job.time, "monotonic", lambda: now[0])
    result = job.drain_kafka(get_pipeline_settings(), duration_seconds=3, poll_timeout_ms=1000)
    assert len(created) == len(closed) == 1
    assert result["polls"] == 3
    assert now[0] == 3
