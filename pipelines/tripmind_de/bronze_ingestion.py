"""Incremental Bronze Ingestion with Watermark & Idempotent Checksum (FR-ING-002)."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any

from pipelines.tripmind_de.contracts import enforce_tos_gate
from pipelines.tripmind_de.lakehouse import append_idempotent, get_iceberg_catalog
from pipelines.tripmind_de.observability import observed_pipeline, pipeline_run_id
from pipelines.tripmind_de.settings import PipelineSettings
from pipelines.tripmind_de.source_control import source_lock
from pipelines.tripmind_de.text_utils import compute_payload_checksum


def get_watermark(db_conn: Any, source_id: str, province_code: str = "ALL") -> datetime | None:
    with db_conn.cursor() as cur:
        cur.execute(
            """
            SELECT last_watermark
            FROM ingestion_watermarks
            WHERE source_id = %s::uuid AND province_code = %s
            """,
            (source_id, province_code),
        )
        row = cur.fetchone()
    return row[0] if row else None


@observed_pipeline("dag_bronze_ingestion_incremental")
def _ingest_bronze_batch(
    db_conn: Any,
    settings: PipelineSettings,
    source_name: str,
    records: list[dict[str, Any]],
    province_code: str = "ALL",
    replay: bool = False,
    dag_id: str = "dag_bronze_ingestion_incremental",
    watermark_scope: str | None = None,
) -> dict[str, Any]:
    """Enforce ToS gate, filter by watermark unless replay, write Bronze Iceberg, then commit watermark."""
    source_meta = enforce_tos_gate(db_conn, source_name)
    source_id = source_meta["id"]
    run_id = pipeline_run_id()

    with db_conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO pipeline_runs (id, dag_id, layer, source_id, status, records_in)
            VALUES (%s::uuid, %s, 'INGEST', %s::uuid, 'RUNNING', %s)
            """,
            (run_id, dag_id, source_id, len(records)),
        )
        db_conn.commit()

    try:
        scope = watermark_scope or province_code
        current_wm = None if replay else get_watermark(db_conn, source_id, scope)
        now_ts = datetime.now(timezone.utc).replace(tzinfo=None)
        bronze_rows: list[dict[str, Any]] = []
        max_source_ts: datetime | None = current_wm

        for rec in records:
            src_updated_raw = rec.get("source_updated_at")
            if isinstance(src_updated_raw, str):
                src_updated = datetime.fromisoformat(src_updated_raw.replace("Z", "+00:00"))
            else:
                src_updated = src_updated_raw
            if src_updated is not None and src_updated.tzinfo is None:
                src_updated = src_updated.replace(tzinfo=timezone.utc)

            if current_wm is not None and src_updated is not None:
                wm_cmp = current_wm if current_wm.tzinfo else current_wm.replace(tzinfo=timezone.utc)
                rec_cmp = src_updated if src_updated.tzinfo else src_updated.replace(tzinfo=timezone.utc)
                if rec_cmp <= wm_cmp:
                    continue

            if src_updated is not None:
                rec_cmp = src_updated if src_updated.tzinfo else src_updated.replace(tzinfo=timezone.utc)
                if max_source_ts is None:
                    max_source_ts = rec_cmp
                else:
                    max_cmp = max_source_ts if max_source_ts.tzinfo else max_source_ts.replace(tzinfo=timezone.utc)
                    if rec_cmp > max_cmp:
                        max_source_ts = rec_cmp

            raw_payload = rec.get("raw_payload", rec)
            checksum = compute_payload_checksum(
                {
                    "source_name": source_name,
                    "source_record_id": str(rec["source_record_id"]),
                    "province_code": str(rec["province_code"]),
                    "raw_name": rec.get("raw_name"),
                    "latitude": rec.get("latitude"),
                    "longitude": rec.get("longitude"),
                    "raw_payload": {k: v for k, v in raw_payload.items() if k != "snapshot_at"}
                    if source_name == "WIKIDATA_WIKIPEDIA" and isinstance(raw_payload, dict)
                    else raw_payload,
                }
            )
            bronze_rows.append(
                {
                    "ingestion_id": str(uuid.uuid4()),
                    "pipeline_run_id": run_id,
                    "source_name": source_name,
                    "source_record_id": str(rec["source_record_id"]),
                    "province_code": str(rec["province_code"]),
                    "raw_name": rec.get("raw_name"),
                    "latitude": float(rec["latitude"]) if rec.get("latitude") is not None else None,
                    "longitude": float(rec["longitude"]) if rec.get("longitude") is not None else None,
                    "raw_payload_json": json.dumps(raw_payload, ensure_ascii=False, default=str),
                    "source_updated_at": src_updated.astimezone(timezone.utc).replace(tzinfo=None)
                    if src_updated is not None
                    else None,
                    "collected_at": now_ts,
                    "payload_checksum": checksum,
                }
            )

        catalog = get_iceberg_catalog(settings)
        inserted = append_idempotent(
            catalog=catalog,
            table_id="bronze.raw_poi_events",
            rows=bronze_rows,
            dedup_key_fields=("source_name", "source_record_id", "payload_checksum", "source_updated_at"),
        )

        snapshot = catalog.load_table("bronze.raw_poi_events").current_snapshot()
        with db_conn.cursor() as cur:
            if max_source_ts is not None and not replay:
                cur.execute(
                    """
                    INSERT INTO ingestion_watermarks (source_id, province_code, last_watermark, last_run_id)
                    VALUES (%s::uuid, %s, %s, %s::uuid)
                    ON CONFLICT (source_id, province_code)
                    DO UPDATE SET
                        last_watermark = GREATEST(ingestion_watermarks.last_watermark, EXCLUDED.last_watermark),
                        last_run_id = EXCLUDED.last_run_id,
                        updated_at = NOW()
                    """,
                    (source_id, scope, max_source_ts, run_id),
                )
            cur.execute(
                """
                UPDATE pipeline_runs
                SET status = 'SUCCESS', records_out = %s, finished_at = NOW()
                WHERE id = %s::uuid
                """,
                (inserted, run_id),
            )
            db_conn.commit()

        return {
            "pipeline_run_id": run_id,
            "source_name": source_name,
            "source_snapshots": {"bronze.raw_poi_events": snapshot.snapshot_id} if snapshot else {},
            "records_in": len(records),
            "records_filtered_by_watermark": len(bronze_rows),
            "records_inserted_iceberg": inserted,
        }
    except Exception as exc:
        with db_conn.cursor() as cur:
            cur.execute(
                """
                UPDATE pipeline_runs
                SET status = 'FAILED', finished_at = NOW(), error_message = %s
                WHERE id = %s::uuid
                """,
                (str(exc), run_id),
            )
            db_conn.commit()
        raise


def ingest_bronze_batch(
    db_conn,
    settings,
    source_name,
    records,
    province_code="ALL",
    replay=False,
    dag_id="dag_bronze_ingestion_incremental",
    watermark_scope=None,
):
    """Lock every writer, including manual replay, around watermark and Iceberg commit."""
    source = enforce_tos_gate(db_conn, source_name)
    with source_lock(db_conn, source["id"]):
        return _ingest_bronze_batch(
            db_conn, settings, source_name, records, province_code, replay, dag_id, watermark_scope
        )
