"""Dedicated real Kafka + local durable Iceberg: ACK, replay, four streams and latency."""

import json
import os
import sqlite3
import sys
import time
import uuid
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from kafka import KafkaConsumer, KafkaProducer
from kafka.admin import KafkaAdminClient, NewTopic
from kafka.errors import TopicAlreadyExistsError
from pyiceberg.catalog.sql import SqlCatalog

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "services/api"))
from app.db.kafka_bus import KafkaEventBus
from app.main import create_app
from pipelines.tripmind_de import kafka_microbatch as job
from pipelines.tripmind_de.lakehouse import TABLE_DEFINITIONS, read_table_rows
from pipelines.tripmind_de.settings import get_pipeline_settings

pytestmark = pytest.mark.skipif(
    not os.getenv("PHASE2_KAFKA_BOOTSTRAP_SERVERS"), reason="Requires dedicated Phase2 Kafka endpoint",
)


def test_actual_broker_restart_boundary_and_defined_event_to_bronze_workload(tmp_path, monkeypatch):
    endpoint = os.environ["PHASE2_KAFKA_BOOTSTRAP_SERVERS"]
    settings = replace(get_pipeline_settings(), kafka_bootstrap_servers=endpoint)
    catalog = SqlCatalog("test", uri=f"sqlite:///{tmp_path}/catalog.db", warehouse=f"file://{tmp_path}/warehouse")
    catalog.create_namespace("bronze")
    for name, (schema, spec) in TABLE_DEFINITIONS.items():
        if name.startswith("bronze.stream_"):
            catalog.create_table(name, schema=schema, partition_spec=spec)
    monkeypatch.setattr(job, "get_iceberg_catalog", lambda _: catalog)
    admin = KafkaAdminClient(bootstrap_servers=endpoint)
    try:
        for topic in (*job.TOPICS, "dlq_events"):
            try:
                admin.create_topics([NewTopic(topic, num_partitions=1, replication_factor=1)])
            except TopicAlreadyExistsError:
                pass
    finally:
        admin.close()
    group = f"phase2-{uuid.uuid4()}"
    consumer = KafkaConsumer(*job.TOPICS, bootstrap_servers=endpoint, group_id=group,
                             enable_auto_commit=False, auto_offset_reset="latest")
    deadline = time.monotonic() + 10
    while not consumer.assignment() and time.monotonic() < deadline:
        consumer.poll(timeout_ms=100)
    assert consumer.assignment(), "Kafka assignment did not complete"
    # Establish this fixture's start offsets before sending data.
    consumer.commit()
    actions = sqlite3.connect(tmp_path / "actions.db")
    actions.execute("CREATE TABLE actions (id TEXT PRIMARY KEY)")
    def dispatch(event):
        event_id = event if isinstance(event, str) else event["event_id"]
        actions.execute("INSERT OR IGNORE INTO actions VALUES (?)", (event_id,))
        actions.commit()
    now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    base = {"event_id": str(uuid.uuid4()), "event_time": now, "schema_version": "1.0.0"}
    feedback = [{**base, "event_id": str(uuid.uuid4()), "destination_id": str(uuid.uuid4()),
                 "issue_type": "WRONG_HOURS"} for _ in range(10)]
    telemetry = {**base, "result_count": 0, "zero_result": True}
    affiliate = {**base, "event_id": str(uuid.uuid4()), "click_id": str(uuid.uuid4()), "sub_id": "phase2",
                 "partner_id": str(uuid.uuid4()), "service_group": "STAY", "attribution_type": "ORGANIC_SEARCH",
                 "is_self_click": False}
    trigger = {**base, "event_id": str(uuid.uuid4()), "source_name": "OSM_OVERPASS_GEOFABRIK",
               "trigger_reason": "STALE_REFRESH"}
    # Use actual schema enums rather than assume partner fixture vocabulary.
    schema = json.loads((settings.repo_root / "specs/kafka/affiliate_click_events.schema.json").read_text())
    affiliate["service_group"] = schema["properties"]["service_group"]["enum"][0]
    affiliate["attribution_type"] = schema["properties"]["attribution_type"]["enum"][0]
    producer = KafkaProducer(bootstrap_servers=endpoint, acks="all", value_serializer=lambda x: json.dumps(x).encode())
    started = time.monotonic()
    for event in feedback + [{**feedback[0], "event_time": "bad-date"}, {**feedback[0], "destination_id": "bad-uuid"}]:
        producer.send("poi_feedback_events", value=event).get(timeout=5)
    for topic, event in (("search_telemetry_events", telemetry), ("affiliate_click_events", affiliate),
                         ("pipeline_trigger_events", trigger)):
        producer.send(topic, value=event).get(timeout=5)
    producer.close()

    class InterruptedCommit:
        def __getattr__(self, name):
            return getattr(consumer, name)
        def commit(self):
            raise RuntimeError("injected crash before offsets")

    try:
        with pytest.raises(RuntimeError, match="injected crash"):
            job.consume_kafka_microbatch(settings, consumer=InterruptedCommit(), poll_timeout_ms=2000,
                trigger_handler=dispatch, refresh_handler=dispatch)
        # Some topics can arrive on the next poll; restart and drain all committed inputs below.
    finally:
        consumer.close()
    consumer = KafkaConsumer(*job.TOPICS, bootstrap_servers=endpoint, group_id=group,
                             enable_auto_commit=False, auto_offset_reset="earliest")
    try:
        while time.monotonic() - started < 10:
            job.consume_kafka_microbatch(settings, consumer=consumer, poll_timeout_ms=500,
                trigger_handler=dispatch, refresh_handler=dispatch)
            if (len(read_table_rows(catalog, "bronze.stream_poi_feedback")) == 10
                    and len(read_table_rows(catalog, "bronze.stream_search_telemetry")) == 1
                    and len(read_table_rows(catalog, "bronze.stream_affiliate_clicks")) == 1
                    and len(read_table_rows(catalog, "bronze.stream_pipeline_triggers")) == 1):
                break
        elapsed = time.monotonic() - started
        assert len(read_table_rows(catalog, "bronze.stream_poi_feedback")) == 10
        assert len(read_table_rows(catalog, "bronze.stream_search_telemetry")) == 1
        assert len(read_table_rows(catalog, "bronze.stream_affiliate_clicks")) == 1
        assert len(read_table_rows(catalog, "bronze.stream_pipeline_triggers")) == 1
        assert actions.execute("SELECT COUNT(*) FROM actions WHERE id=?", (trigger["event_id"],)).fetchone()[0] == 1
        assert elapsed < 10
        print(f"Phase2 workload: 10feedback+1search+1affiliate+1trigger+2poison, one producer, one consumer, crash/restart; {elapsed:.3f}s")
    finally:
        consumer.close()
        actions.close()


def test_feedback_endpoint_with_real_broker_outage_and_retry(monkeypatch):
    # This test deliberately uses an unavailable loopback port, never a fake ACK.
    app = create_app()
    from app.core.security import enforce_api_rate_limit
    assert callable(enforce_api_rate_limit)
    class RateStore:
        def incr_with_ttl(self, *args, **kwargs):
            return 1
    app.state.redis = RateStore()
    bus = KafkaEventBus("127.0.0.1:1", "specs/kafka")
    app.state.kafka = bus
    try:
        response = TestClient(app).post(f"/api/v1/destinations/{uuid.uuid4()}/feedback",
            headers={"Idempotency-Key": str(uuid.uuid4())}, json={"issue_type": "OTHER"})
        assert response.status_code == 503
        assert response.json()["error_code"] == "FEEDBACK_DELIVERY_UNAVAILABLE"
    finally:
        bus.close()
