"""PII protection at the Bronze and DLQ write boundaries."""

import hashlib
import json

from pipelines.tripmind_de import kafka_microbatch
from pipelines.tripmind_de.settings import get_pipeline_settings


def test_kafka_redacts_retained_feedback_before_bronze_write(monkeypatch) -> None:
    monkeypatch.setattr(kafka_microbatch, "get_iceberg_catalog", lambda _settings: object())
    bronze = {}

    def capture_rows(_catalog, table, rows, _dedup_keys):
        bronze[table] = rows
        return len(rows)

    monkeypatch.setattr(kafka_microbatch, "append_idempotent", capture_rows)
    record = {
        "event_id": "095c54bc-a292-4f01-9b33-6c40f41cbe7f",
        "event_time": "2026-12-11T00:00:00Z",
        "schema_version": "1.0.0",
        "destination_id": "0151c554-fa66-4e53-88b2-8635c34acd9a",
        "issue_type": "WRONG_HOURS",
        "suggested_fields": {
            "hours": "08:00-18:00",
            "source_id": "node:123456789",
            "details": [{"email": "reviewer@example.com", "extra": "Call 0912345678"}],
        },
        "note_redacted": "Contact reviewer@example.com, peer 2001:db8::a3.",
    }
    published = []

    counts = kafka_microbatch.process_kafka_messages(
        get_pipeline_settings(), [json.dumps(record)], [], dlq_publisher=published.append
    )

    assert counts == {"feedback_ingested": 1, "telemetry_ingested": 0, "affiliate_ingested": 0, "dlq_routed": 0}
    assert not published
    [row] = bronze["bronze.stream_poi_feedback"]
    assert row["event_id"] == record["event_id"]
    assert row["destination_id"] == record["destination_id"]
    assert json.loads(row["suggested_fields"]) == {
        "hours": "08:00-18:00",
        "source_id": "node:123456789",
        "details": [{"extra": "Call [REDACTED_PHONE]"}],
    }
    assert row["note_redacted"] == "Contact [REDACTED_EMAIL], peer [REDACTED_IP]."


def test_kafka_redacts_retained_search_queries_before_bronze_write(monkeypatch) -> None:
    monkeypatch.setattr(kafka_microbatch, "get_iceberg_catalog", lambda _settings: object())
    bronze = {}

    def capture_rows(_catalog, table, rows, _dedup_keys):
        bronze[table] = rows
        return len(rows)

    monkeypatch.setattr(kafka_microbatch, "append_idempotent", capture_rows)
    record = {
        "event_id": "095c54bc-a292-4f01-9b33-6c40f41cbe7f",
        "event_time": "2026-12-11T00:00:00Z",
        "schema_version": "1.0.0",
        "query_normalized": "da nang reviewer@example.com 2001:db8::a3",
        "admin_unit_id": "0151c554-fa66-4e53-88b2-8635c34acd9a",
        "result_count": 2,
        "zero_result": False,
    }
    published = []

    counts = kafka_microbatch.process_kafka_messages(
        get_pipeline_settings(), [], [json.dumps(record)], dlq_publisher=published.append
    )

    assert counts == {"feedback_ingested": 0, "telemetry_ingested": 1, "affiliate_ingested": 0, "dlq_routed": 0}
    assert not published
    [row] = bronze["bronze.stream_search_telemetry"]
    assert row["event_id"] == record["event_id"]
    assert row["admin_unit_id"] == record["admin_unit_id"]
    assert row["query_normalized"] == "da nang [REDACTED_EMAIL] [REDACTED_IP]"


def test_kafka_dlq_keeps_safe_references_and_reasons_for_poison_payloads(monkeypatch, capsys) -> None:
    monkeypatch.setattr(kafka_microbatch, "get_iceberg_catalog", lambda _settings: object())
    bronze = {}

    def capture_rows(_catalog, table, rows, _dedup_keys):
        bronze[table] = rows
        return len(rows)

    monkeypatch.setattr(kafka_microbatch, "append_idempotent", capture_rows)
    record = {
        "event_id": "095c54bc-a292-4f01-9b33-6c40f41cbe7f",
        "event_time": "2026-12-11T00:00:00Z",
        "schema_version": "1.0.0",
        "destination_id": "0151c554-fa66-4e53-88b2-8635c34acd9a",
        "issue_type": "WRONG_HOURS",
    }
    valid = json.dumps(record)
    invalid_schema = json.dumps({**record, "issue_type": ["reviewer@example.com", {"password": "opaque-secret"}]})
    invalid_json = b'{"phone":"0912345678","note":"192.0.2.91", "token":"tm_live_testing123"'
    invalid_utf8 = valid[:-1].encode() + b',"note_redacted":"\xffreviewer@example.com"}'
    poison_payloads = [invalid_schema, invalid_json, invalid_utf8, invalid_json]
    published = []

    counts = kafka_microbatch.process_kafka_messages(
        get_pipeline_settings(), [valid, *poison_payloads], [], dlq_publisher=published.append
    )

    assert [event.get("raw_payload", "").startswith("sha256:") for event in published] == [True] * 4
    assert counts == {"feedback_ingested": 1, "telemetry_ingested": 0, "affiliate_ingested": 0, "dlq_routed": 4}
    assert [row["event_id"] for row in bronze["bronze.stream_poi_feedback"]] == [record["event_id"]]
    for event, source in zip(published, poison_payloads, strict=True):
        source_bytes = source.encode() if isinstance(source, str) else source
        assert event["raw_payload"] == f"sha256:{hashlib.sha256(source_bytes).hexdigest()}"
        assert event["original_topic"] == "poi_feedback_events"
        assert event["error_reason"]
    captured = capsys.readouterr()
    all_output = json.dumps(published) + captured.out + captured.err
    for private in ["reviewer@example.com", "opaque-secret", "0912345678", "192.0.2.91", "tm_live_testing123"]:
        assert private not in all_output
