"""Poison events and restart boundaries must preserve logical Kafka records."""

import json
import uuid
from types import SimpleNamespace

import pytest
from kafka.structs import TopicPartition
from pyiceberg.catalog.sql import SqlCatalog

from pipelines.tripmind_de import kafka_microbatch as job
from pipelines.tripmind_de.lakehouse import TABLE_DEFINITIONS, read_table_rows
from pipelines.tripmind_de.settings import get_pipeline_settings


@pytest.fixture
def catalog(tmp_path, monkeypatch):
    cat = SqlCatalog("test", uri=f"sqlite:///{tmp_path}/catalog.db", warehouse=f"file://{tmp_path}/warehouse")
    cat.create_namespace("bronze")
    for name, (schema, spec) in TABLE_DEFINITIONS.items():
        if name.startswith("bronze.stream_"):
            cat.create_table(name, schema=schema, partition_spec=spec)
    monkeypatch.setattr(job, "get_iceberg_catalog", lambda _: cat)
    monkeypatch.setattr(job, "dispatch_analytics_refresh", lambda _: None)
    return cat


def feedback(**changes):
    return {
        "event_id": str(uuid.uuid4()), "event_time": "2026-12-12T00:00:00Z",
        "schema_version": "1.0.0", "destination_id": str(uuid.uuid4()),
        "issue_type": "WRONG_HOURS", **changes,
    }


@pytest.mark.parametrize("changes", [
    {"event_time": "bad-date"}, {"event_time": "2026-12-12T10:00:00"},
    {"event_id": "bad-uuid"}, {"destination_id": "bad-uuid"},
    {"event_time": "99999-12-12T00:00:00Z"},
])
def test_poison_format_goes_to_dlq_without_crashing(catalog, changes):
    dlq = []
    result = job.process_kafka_messages(
        get_pipeline_settings(), [json.dumps(feedback(**changes))], [], dlq_publisher=dlq.append,
    )
    assert result["feedback_ingested"] == 0
    assert result["dlq_routed"] == 1
    assert not read_table_rows(catalog, "bronze.stream_poi_feedback")


def test_restart_after_write_before_commit_keeps_ids_and_offsets(catalog, monkeypatch):
    topic = "poi_feedback_events"
    records = [
        SimpleNamespace(topic=topic, partition=2, offset=i, value=json.dumps(feedback()).encode())
        for i in range(10)
    ]
    records += [SimpleNamespace(topic=topic, partition=2, offset=10, value=b"bad-json")]
    dlq = []
    commits = []
    fail_commit = [True]

    class Consumer:
        def __init__(self, *args, **kwargs):
            assert kwargs["enable_auto_commit"] is False

        def poll(self, **kwargs):
            return {TopicPartition(topic, 2): records}

        def commit(self):
            if fail_commit[0]:
                raise RuntimeError("crash before offset commit")
            commits.append(True)

        def close(self):
            pass

    class Producer:
        def __init__(self, **kwargs):
            assert kwargs["acks"] == "all"

        def send(self, topic, value, key=None):
            dlq.append((key, value))
            return SimpleNamespace(get=lambda **kwargs: None)

        def close(self):
            pass

    monkeypatch.setattr(job, "KafkaConsumer", Consumer)
    monkeypatch.setattr(job, "KafkaProducer", Producer)
    with pytest.raises(RuntimeError, match="crash"):
        job.consume_kafka_microbatch(get_pipeline_settings())
    fail_commit[0] = False
    result = job.consume_kafka_microbatch(get_pipeline_settings())
    assert result["feedback_ingested"] == 0
    assert len(read_table_rows(catalog, "bronze.stream_poi_feedback")) == 10
    assert len(commits) == 1
    assert len(dlq) == 2
    assert dlq[0][0] == dlq[1][0] == dlq[0][1]["event_id"]
    assert dlq[0][1]["event_id"] == dlq[1][1]["event_id"]
    # Same bytes at a different offset are distinct source records.
    records[-1].offset = 11
    job.consume_kafka_microbatch(get_pipeline_settings())
    assert dlq[-1][0] != dlq[0][0]


def test_dlq_failure_does_not_commit_offsets(catalog, monkeypatch):
    committed = []
    class Consumer:
        def __init__(self, *args, **kwargs):
            pass
        def poll(self, **kwargs):
            return {TopicPartition("poi_feedback_events", 0): [
                SimpleNamespace(topic="poi_feedback_events", partition=0, offset=1, value=b"bad")
            ]}
        def commit(self):
            committed.append(True)
        def close(self):
            pass
    class Producer:
        def __init__(self, **kwargs):
            pass
        def send(self, *args, **kwargs):
            raise RuntimeError("DLQ unavailable")
        def close(self):
            pass
    monkeypatch.setattr(job, "KafkaConsumer", Consumer)
    monkeypatch.setattr(job, "KafkaProducer", Producer)
    with pytest.raises(RuntimeError, match="DLQ unavailable"):
        job.consume_kafka_microbatch(get_pipeline_settings())
    assert not committed
