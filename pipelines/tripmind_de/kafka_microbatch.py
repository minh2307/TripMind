"""Kafka Micro-Batch Consumer -> Bronze Iceberg + DLQ routing (FR-ING-003)."""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timezone
from typing import Any

import jsonschema
from kafka import KafkaConsumer, KafkaProducer

from pipelines.tripmind_de.lakehouse import append_idempotent, get_iceberg_catalog
from pipelines.tripmind_de.observability import observed_pipeline
from pipelines.tripmind_de.settings import PipelineSettings
from services.api.app.core.pii import redact_pii_text, strip_pii_keys


def _load_validators(settings: PipelineSettings) -> dict[str, jsonschema.Draft202012Validator]:
    schema_dir = settings.repo_root / "specs" / "kafka"
    validators: dict[str, jsonschema.Draft202012Validator] = {}
    for path in sorted(schema_dir.glob("*.schema.json")):
        schema = json.loads(path.read_text(encoding="utf-8"))
        validators[schema["title"]] = jsonschema.Draft202012Validator(schema)
    return validators


@observed_pipeline("process_kafka_messages")
def process_kafka_messages(
    settings: PipelineSettings,
    feedback_messages: list[bytes | str],
    telemetry_messages: list[bytes | str],
    affiliate_messages: list[bytes | str] | None = None,
    dlq_publisher: Any | None = None,
) -> dict[str, int]:
    """Validate message batch against JSON Schemas, write valid rows to Bronze Iceberg, send invalid to DLQ."""
    validators = _load_validators(settings)
    now_ts = datetime.now(timezone.utc).replace(tzinfo=None)

    valid_feedback: list[dict[str, Any]] = []
    valid_telemetry: list[dict[str, Any]] = []
    valid_affiliate: list[dict[str, Any]] = []
    dlq_events: list[dict[str, Any]] = []

    def handle_batch(topic: str, raw_list: list[bytes | str], target: list[dict[str, Any]]) -> None:
        validator = validators[topic]
        for raw in raw_list:
            raw_bytes = raw if isinstance(raw, (bytes, bytearray)) else str(raw).encode("utf-8", errors="surrogatepass")
            last_error = "Schema validation failed"
            parsed: dict[str, Any] | None = None
            for _attempt in range(3):
                try:
                    candidate = json.loads(raw_bytes.decode("utf-8"))
                    if not isinstance(candidate, dict):
                        raise ValueError("Payload must be a JSON object")
                    validator.validate(candidate)
                    parsed = candidate
                    break
                except UnicodeDecodeError:
                    last_error = "Invalid UTF-8 payload"
                except (ValueError, RecursionError):
                    last_error = "Invalid JSON object"
                except jsonschema.ValidationError:
                    last_error = "Schema validation failed"

            if parsed is None:
                dlq_event = {
                    "event_id": str(uuid.uuid4()),
                    "original_topic": topic,
                    "failed_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
                    "retry_count": 3,
                    "error_reason": last_error,
                    # The schema requires a string. Store only a fingerprint of the original bytes.
                    "raw_payload": f"sha256:{hashlib.sha256(raw_bytes).hexdigest()}",
                }
                validators["dlq_events"].validate(dlq_event)
                dlq_events.append(dlq_event)
                continue

            evt_time = datetime.fromisoformat(parsed["event_time"].replace("Z", "+00:00")).astimezone(timezone.utc).replace(tzinfo=None)
            if topic == "poi_feedback_events":
                suggested_fields = parsed.get("suggested_fields")
                target.append(
                    {
                        "event_id": parsed["event_id"],
                        "event_time": evt_time,
                        "schema_version": parsed["schema_version"],
                        "destination_id": parsed["destination_id"],
                        "issue_type": parsed["issue_type"],
                        "suggested_fields": json.dumps(strip_pii_keys(suggested_fields))
                        if suggested_fields is not None
                        else None,
                        "note_redacted": redact_pii_text(parsed.get("note_redacted")),
                        "ingested_at": now_ts,
                    }
                )
            elif topic == "search_telemetry_events":
                target.append(
                    {
                        "event_id": parsed["event_id"],
                        "event_time": evt_time,
                        "schema_version": parsed["schema_version"],
                        "query_normalized": redact_pii_text(parsed.get("query_normalized")),
                        "admin_unit_id": parsed.get("admin_unit_id"),
                        "category": parsed.get("category"),
                        "result_count": int(parsed["result_count"]),
                        "zero_result": bool(parsed["zero_result"]),
                        "ingested_at": now_ts,
                    }
                )
            elif topic == "affiliate_click_events":
                target.append(
                    {
                        "event_id": parsed["event_id"],
                        "event_time": evt_time,
                        "schema_version": parsed["schema_version"],
                        "click_id": parsed["click_id"],
                        "sub_id": parsed["sub_id"],
                        "partner_id": parsed["partner_id"],
                        "service_group": parsed["service_group"],
                        "destination_id": parsed.get("destination_id"),
                        "admin_unit_id": parsed.get("admin_unit_id"),
                        "attribution_type": parsed["attribution_type"],
                        "creator_guide_id": parsed.get("creator_guide_id"),
                        "is_self_click": bool(parsed["is_self_click"]),
                        "session_hash": parsed.get("session_hash"),
                        "estimated_commission_vnd": int(parsed["estimated_commission_vnd"])
                        if parsed.get("estimated_commission_vnd") is not None
                        else None,
                        "ingested_at": now_ts,
                    }
                )

    handle_batch("poi_feedback_events", feedback_messages, valid_feedback)
    handle_batch("search_telemetry_events", telemetry_messages, valid_telemetry)
    handle_batch("affiliate_click_events", affiliate_messages or [], valid_affiliate)

    catalog = get_iceberg_catalog(settings)
    fb_inserted = append_idempotent(
        catalog, "bronze.stream_poi_feedback", valid_feedback, ("event_id",)
    )
    tel_inserted = append_idempotent(
        catalog, "bronze.stream_search_telemetry", valid_telemetry, ("event_id",)
    )
    aff_inserted = append_idempotent(
        catalog, "bronze.stream_affiliate_clicks", valid_affiliate, ("event_id",)
    )

    if dlq_events:
        if dlq_publisher is not None:
            for ev in dlq_events:
                dlq_publisher(ev)
        else:
            producer = KafkaProducer(
                bootstrap_servers=settings.kafka_bootstrap_servers,
                value_serializer=lambda v: json.dumps(v).encode("utf-8"),
                request_timeout_ms=5000,
            )
            try:
                for ev in dlq_events:
                    producer.send("dlq_events", value=ev).get(timeout=5)
            finally:
                producer.close()

    return {
        "feedback_ingested": fb_inserted,
        "telemetry_ingested": tel_inserted,
        "affiliate_ingested": aff_inserted,
        "dlq_routed": len(dlq_events),
    }


@observed_pipeline("dag_kafka_feedback_microbatch")
def consume_kafka_microbatch(
    settings: PipelineSettings,
    group_id: str = "tripmind-bronze-microbatch",
    max_records: int = 500,
    poll_timeout_ms: int = 2000,
) -> dict[str, int]:
    """Poll Kafka topics, persist valid events to Iceberg, send bad records to DLQ, then commit offsets."""
    consumer = KafkaConsumer(
        "poi_feedback_events",
        "search_telemetry_events",
        "affiliate_click_events",
        bootstrap_servers=settings.kafka_bootstrap_servers,
        group_id=group_id,
        enable_auto_commit=False,
        auto_offset_reset="earliest",
        max_poll_records=max_records,
    )
    try:
        batches = consumer.poll(timeout_ms=poll_timeout_ms, max_records=max_records)
        feedback_msgs: list[bytes] = []
        telemetry_msgs: list[bytes] = []
        affiliate_msgs: list[bytes] = []
        for tp, records in batches.items():
            for rec in records:
                if tp.topic == "poi_feedback_events":
                    feedback_msgs.append(rec.value)
                elif tp.topic == "search_telemetry_events":
                    telemetry_msgs.append(rec.value)
                elif tp.topic == "affiliate_click_events":
                    affiliate_msgs.append(rec.value)

        if not feedback_msgs and not telemetry_msgs and not affiliate_msgs:
            return {"feedback_ingested": 0, "telemetry_ingested": 0, "affiliate_ingested": 0, "dlq_routed": 0}

        result = process_kafka_messages(settings, feedback_msgs, telemetry_msgs, affiliate_messages=affiliate_msgs)
        # Commit offsets ONLY after Iceberg write & DLQ routing succeed (ARCHITECTURE-LAKEHOUSE.md)
        consumer.commit()
        return result
    finally:
        consumer.close()
