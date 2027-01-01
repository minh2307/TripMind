"""Kafka Micro-Batch Consumer -> Bronze Iceberg + DLQ routing (FR-ING-003)."""

from __future__ import annotations

import hashlib
import json
import logging
import time
import uuid
from datetime import datetime, timezone
from typing import Any

import jsonschema
from kafka import KafkaConsumer, KafkaProducer

from pipelines.tripmind_de.lakehouse import append_idempotent, get_iceberg_catalog
from pipelines.tripmind_de.observability import observed_pipeline
from pipelines.tripmind_de.settings import PipelineSettings
from services.api.app.core.pii import redact_pii_text, strip_pii_keys

logger = logging.getLogger(__name__)
TOPICS = ("poi_feedback_events", "search_telemetry_events", "affiliate_click_events", "pipeline_trigger_events")


def dispatch_pipeline_trigger(event: dict[str, Any]) -> None:
    """Airflow's unique run ID is the durable idempotency key across consumer crashes."""
    from airflow.api.common.trigger_dag import trigger_dag
    from airflow.exceptions import DagRunAlreadyExists

    reason = event["trigger_reason"]
    dag_id = {
        "FEEDBACK_THRESHOLD": "dag_silver_transform_dq",
        "STALE_REFRESH": "dag_gold_serving_sync",
        "ADMIN_UNIT_UPDATE": "dag_admin_units_sync",
        "MANUAL_BACKFILL": "dag_bronze_ingestion_incremental",
    }[reason]
    conf = dict(event)
    if reason == "STALE_REFRESH":
        conf["mode"] = "freshness"
    elif reason == "MANUAL_BACKFILL":
        conf["mode"] = "backfill"
    try:
        trigger_dag(dag_id=dag_id, run_id=f"event-{event['event_id']}", conf=conf)
    except DagRunAlreadyExists:
        return


def dispatch_analytics_refresh(event_id: str) -> None:
    from airflow.api.common.trigger_dag import trigger_dag
    from airflow.exceptions import DagRunAlreadyExists
    try:
        trigger_dag(dag_id="dag_dbt_gold_marts", run_id=f"analytics-{event_id}", conf={"mode": "analytics_refresh"})
    except DagRunAlreadyExists:
        return


def _load_validators(settings: PipelineSettings) -> dict[str, jsonschema.Draft202012Validator]:
    schema_dir = settings.repo_root / "specs" / "kafka"
    validators: dict[str, jsonschema.Draft202012Validator] = {}
    for path in sorted(schema_dir.glob("*.schema.json")):
        schema = json.loads(path.read_text(encoding="utf-8"))
        validators[schema["title"]] = jsonschema.Draft202012Validator(
            schema, format_checker=jsonschema.FormatChecker(),
        )
    return validators


@observed_pipeline("process_kafka_messages")
def process_kafka_messages(
    settings: PipelineSettings,
    feedback_messages: list[Any],
    telemetry_messages: list[Any],
    affiliate_messages: list[Any] | None = None,
    dlq_publisher: Any | None = None,
    trigger_messages: list[Any] | None = None,
    trigger_handler: Any | None = None,
) -> dict[str, int]:
    """Validate message batch against JSON Schemas, write valid rows to Bronze Iceberg, send invalid to DLQ."""
    validators = _load_validators(settings)
    now_ts = datetime.now(timezone.utc).replace(tzinfo=None)

    valid_feedback: list[dict[str, Any]] = []
    valid_telemetry: list[dict[str, Any]] = []
    valid_affiliate: list[dict[str, Any]] = []
    valid_triggers: list[dict[str, Any]] = []
    dlq_events: list[dict[str, Any]] = []

    def handle_batch(topic: str, raw_list: list[Any], target: list[dict[str, Any]]) -> None:
        validator = validators[topic]
        for record in raw_list:
            raw = record.value if hasattr(record, "value") else record
            raw_bytes = raw if isinstance(raw, (bytes, bytearray)) else str(raw).encode("utf-8", errors="surrogatepass")
            last_error = "Schema validation failed"
            parsed: dict[str, Any] | None = None
            for _attempt in range(3):
                try:
                    candidate = json.loads(raw_bytes.decode("utf-8"))
                    if not isinstance(candidate, dict):
                        raise ValueError("Payload must be a JSON object")
                    validator.validate(candidate)
                    evt_time = datetime.fromisoformat(candidate["event_time"].replace("Z", "+00:00"))
                    if evt_time.tzinfo is None:
                        raise ValueError("Missing event timezone")
                    evt_time = evt_time.astimezone(timezone.utc).replace(tzinfo=None)
                    for name in ("event_id", "destination_id", "admin_unit_id", "partner_id", "creator_guide_id"):
                        if candidate.get(name) is not None:
                            candidate[name] = str(uuid.UUID(candidate[name]))
                    for name, limit in (("result_count", 2**31 - 1), ("estimated_commission_vnd", 2**63 - 1)):
                        if candidate.get(name) is not None and not 0 <= candidate[name] <= limit:
                            raise ValueError("Integer outside storage range")
                    if topic == "pipeline_trigger_events" and candidate["trigger_reason"] == "MANUAL_BACKFILL":
                        # Historical replay must pin a source snapshot, never recrawl current data.
                        if not all(candidate.get(name) for name in ("source_snapshot_id", "start_date", "end_date", "province_code")):
                            raise ValueError("Backfill requires snapshot, dates and province")
                    parsed = candidate
                    break
                except UnicodeDecodeError:
                    last_error = "Invalid UTF-8 payload"
                except (ValueError, OverflowError, RecursionError):
                    last_error = "Invalid JSON object"
                except jsonschema.ValidationError:
                    last_error = "Schema validation failed"

            if parsed is None:
                identity = (
                    f"{topic}:{record.partition}:{record.offset}" if hasattr(record, "offset")
                    else f"{topic}:sha256:{hashlib.sha256(raw_bytes).hexdigest()}"
                )
                dlq_event = {
                    "event_id": str(uuid.uuid5(uuid.NAMESPACE_URL, identity)),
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
            elif topic == "pipeline_trigger_events":
                target.append({**parsed, "event_time": evt_time, "ingested_at": now_ts})

    handle_batch("poi_feedback_events", feedback_messages, valid_feedback)
    handle_batch("search_telemetry_events", telemetry_messages, valid_telemetry)
    handle_batch("affiliate_click_events", affiliate_messages or [], valid_affiliate)
    handle_batch("pipeline_trigger_events", trigger_messages or [], valid_triggers)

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
    trigger_inserted = append_idempotent(catalog, "bronze.stream_pipeline_triggers", valid_triggers, ("event_id",))
    for event in valid_triggers:
        # Dispatch even after an idempotent write replay: the first attempt may have crashed here.
        (trigger_handler or dispatch_pipeline_trigger)(event)

    if dlq_events:
        if dlq_publisher is not None:
            for ev in dlq_events:
                dlq_publisher(ev)
        else:
            producer = KafkaProducer(
                bootstrap_servers=settings.kafka_bootstrap_servers,
                value_serializer=lambda v: json.dumps(v).encode("utf-8"),
                key_serializer=lambda key: key.encode("utf-8"),
                acks="all",
                retries=3,
                request_timeout_ms=5000,
                max_block_ms=3000,
                api_version_auto_timeout_ms=3000,
            )
            try:
                futures = [producer.send("dlq_events", key=ev["event_id"], value=ev) for ev in dlq_events]
                for fut in futures:
                    fut.get(timeout=5)
            finally:
                producer.close()

    result = {
        "feedback_ingested": fb_inserted,
        "telemetry_ingested": tel_inserted,
        "affiliate_ingested": aff_inserted,
        "dlq_routed": len(dlq_events),
    }
    if trigger_messages is not None:
        result["triggers_ingested"] = trigger_inserted
    return result


def _consumer(settings: PipelineSettings, group_id: str, max_records: int) -> Any:
    return KafkaConsumer(
        *TOPICS, bootstrap_servers=settings.kafka_bootstrap_servers, group_id=group_id,
        enable_auto_commit=False, auto_offset_reset="earliest", max_poll_records=max_records,
    )


@observed_pipeline("dag_kafka_feedback_microbatch")
def consume_kafka_microbatch(
    settings: PipelineSettings,
    group_id: str = "tripmind-bronze-microbatch",
    max_records: int = 500,
    poll_timeout_ms: int = 2000,
    *,
    consumer: Any | None = None,
    trigger_handler: Any | None = None,
    refresh_handler: Any | None = None,
) -> dict[str, int]:
    """Poll Kafka topics, persist valid events to Iceberg, send bad records to DLQ, then commit offsets."""
    owned_consumer = consumer is None
    consumer = consumer or _consumer(settings, group_id, max_records)
    try:
        batches = consumer.poll(timeout_ms=poll_timeout_ms, max_records=max_records)
        feedback_msgs: list[bytes] = []
        telemetry_msgs: list[bytes] = []
        affiliate_msgs: list[bytes] = []
        trigger_msgs: list[Any] = []
        positions: list[str] = []
        for tp, records in batches.items():
            for rec in records:
                if tp.topic == "poi_feedback_events":
                    feedback_msgs.append(rec)
                elif tp.topic == "search_telemetry_events":
                    telemetry_msgs.append(rec)
                elif tp.topic == "affiliate_click_events":
                    affiliate_msgs.append(rec)
                elif tp.topic == "pipeline_trigger_events":
                    trigger_msgs.append(rec)
                positions.append(f"{tp.topic}:{rec.partition}:{rec.offset}")

        if not positions:
            return {"feedback_ingested": 0, "telemetry_ingested": 0, "affiliate_ingested": 0, "dlq_routed": 0}

        result = process_kafka_messages(
            settings, feedback_msgs, telemetry_msgs, affiliate_messages=affiliate_msgs,
            trigger_messages=trigger_msgs, trigger_handler=trigger_handler,
        )
        if feedback_msgs or telemetry_msgs or affiliate_msgs:
            refresh_id = str(uuid.uuid5(uuid.NAMESPACE_URL, "|".join(sorted(positions))))
            (refresh_handler or dispatch_analytics_refresh)(refresh_id)
        # Commit offsets ONLY after Iceberg write & DLQ routing succeed (ARCHITECTURE-LAKEHOUSE.md)
        consumer.commit()
        if hasattr(consumer, "end_offsets"):
            ends = consumer.end_offsets(list(batches))
            result["consumer_lag"] = sum(max(0, end - consumer.position(tp)) for tp, end in ends.items())
            logger.info("Kafka drain lag_records=%s", result["consumer_lag"])
        return result
    finally:
        if owned_consumer:
            consumer.close()


def drain_kafka(
    settings: PipelineSettings, *, duration_seconds: float = 300, max_records: int = 500,
    poll_timeout_ms: int = 1000, group_id: str = "tripmind-bronze-microbatch", stop_event: Any = None,
) -> dict[str, int]:
    """Continuously drain with one consumer and a bounded restart/checkpoint window."""
    if not 0 < duration_seconds <= 3600 or not 1 <= poll_timeout_ms <= 5000 or not 1 <= max_records <= 10000:
        raise ValueError("Drain duration, poll timeout or batch size outside bounds")
    deadline = time.monotonic() + duration_seconds
    totals = {"polls": 0}
    consumer = _consumer(settings, group_id, max_records)
    try:
        while time.monotonic() < deadline and not (stop_event and stop_event.is_set()):
            remaining_ms = max(1, int((deadline - time.monotonic()) * 1000))
            result = consume_kafka_microbatch(
                settings, group_id, max_records, min(poll_timeout_ms, remaining_ms), consumer=consumer,
            )
            totals["polls"] += 1
            for key, value in result.items():
                totals[key] = value if key == "consumer_lag" else totals.get(key, 0) + value
        return totals
    finally:
        consumer.close()
