"""Replay reviewed corrections through Bronze and the ordinary Silver DQ gate."""
from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timezone
from typing import Any

from pipelines.tripmind_de.contracts import validate_bronze_schema_compatibility
from pipelines.tripmind_de.lakehouse import append_idempotent


def corrected_bronze_row(original: dict[str, Any], correction: dict[str, Any], quarantine_id: str) -> dict[str, Any]:
    """Retain source identity; only explicitly reviewed attributes can change."""
    allowed = {'raw_name', 'latitude', 'longitude', 'province_code', 'raw_payload_json'}
    if not correction or set(correction) - allowed:
        raise ValueError('Correction must contain reviewed Bronze attributes only')
    row = {**original, **correction}
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    row.update(ingestion_id=str(uuid.uuid5(uuid.NAMESPACE_URL, f'quarantine-replay:{quarantine_id}')),
               pipeline_run_id=str(uuid.uuid5(uuid.NAMESPACE_URL, f'quarantine-review:{quarantine_id}')),
               source_updated_at=now, collected_at=now)
    for field in ('source_updated_at', 'collected_at'):
        if isinstance(row.get(field), str):
            row[field] = datetime.fromisoformat(row[field])
    validate_bronze_schema_compatibility([row])
    row['payload_checksum'] = hashlib.sha256(json.dumps({k: row.get(k) for k in sorted(allowed)}, sort_keys=True).encode()).hexdigest()
    return row


def enqueue_approved_replays(db_conn: Any, catalog: Any) -> int:
    """A retry after Iceberg commit retains the same ingestion ID and writes zero duplicates."""
    with db_conn.cursor() as cur:
        cur.execute("SELECT corrected_bronze_json FROM quarantine_reviews WHERE resolution='APPROVED_REPLAY' FOR UPDATE")
        reviews = cur.fetchall()
        rows = []
        for (payload,) in reviews:
            row = json.loads(payload) if isinstance(payload, str) else dict(payload)
            for field in ('source_updated_at', 'collected_at'):
                if isinstance(row.get(field), str):
                    row[field] = datetime.fromisoformat(row[field])
            validate_bronze_schema_compatibility([row])
            rows.append(row)
        count = append_idempotent(catalog, 'bronze.raw_poi_events', rows, ('ingestion_id',)) if rows else 0
        db_conn.commit()
        return count


def complete_approved_replays(db_conn: Any, mappings: list[dict[str, Any]], run_id: str) -> None:
    """Only actual DQ-approved source mappings can finish a queued review."""
    ids = [row['ingestion_id'] for row in mappings]
    if not ids:
        return
    with db_conn.cursor() as cur:
        cur.execute("""UPDATE quarantine_reviews SET resolution='REPLAYED', replayed_at=NOW(),
            replay_pipeline_run_id=%s::uuid WHERE resolution='APPROVED_REPLAY'
            AND replay_ingestion_id = ANY(%s::uuid[]) RETURNING quarantine_id""", (run_id, ids))
        for (quarantine_id,) in cur.fetchall():
            cur.execute("""INSERT INTO audit_logs(action, resource_type, resource_id, metadata_json)
                VALUES ('QUARANTINE_REPLAYED', 'QUARANTINE_RECORD', %s, %s::jsonb)""",
                (str(quarantine_id), json.dumps({'pipeline_run_id': run_id})))
        db_conn.commit()


def schedule_approved_replays(db_conn: Any, catalog: Any = None, *, trigger_handler: Any = None) -> dict[str, Any]:
    """Drain-window scheduling needs no new POI batch; DagRun IDs deduplicate retries."""
    if trigger_handler is None:
        from pipelines.tripmind_de.kafka_microbatch import dispatch_pipeline_trigger
        trigger_handler = dispatch_pipeline_trigger
    with db_conn.cursor() as cur:
        cur.execute("SELECT quarantine_id::text FROM quarantine_reviews WHERE resolution='APPROVED_REPLAY' ORDER BY quarantine_id")
        pending = cur.fetchall()
    actions = []
    for row in pending:
        quarantine_id = row['quarantine_id'] if isinstance(row, dict) else row[0]
        event = {'event_id': str(uuid.uuid5(uuid.NAMESPACE_URL, f'quarantine-replay-run:{quarantine_id}')),
                 'trigger_reason': 'FEEDBACK_THRESHOLD', 'quarantine_id': quarantine_id}
        trigger_handler(event)
        actions.append(event)
    return {'scheduled_count': len(actions), 'actions': actions}
