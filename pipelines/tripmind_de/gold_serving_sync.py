"""Volume Anomaly Gate & Atomic Gold -> PostgreSQL/PostGIS Serving Sync (FR-OBS-003, FR-API-001)."""

from __future__ import annotations

import json
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any

import redis

from pipelines.tripmind_de.lakehouse import get_iceberg_catalog, read_table_rows
from pipelines.tripmind_de.observability import observed_pipeline, pipeline_run_id
from pipelines.tripmind_de.rag_embeddings_sync import sync_rag_embeddings
from pipelines.tripmind_de.settings import PipelineSettings


class VolumeAnomalyError(RuntimeError):
    """Raised when provincial POI volume drops beyond configured threshold."""


def check_volume_anomaly(
    db_conn: Any,
    incoming_destinations: list[dict[str, Any]],
    drop_threshold: float,
) -> list[dict[str, Any]]:
    """Compare existing PostGIS destination counts per province against incoming Silver counts."""
    with db_conn.cursor() as cur:
        cur.execute("SELECT province_code, COUNT(*)::int FROM destinations GROUP BY province_code")
        existing_counts = {r[0]: int(r[1]) for r in cur.fetchall()}

    incoming_counts = Counter(d["province_code"] for d in incoming_destinations)
    anomalies: list[dict[str, Any]] = []

    for prov_code, old_cnt in existing_counts.items():
        if old_cnt <= 0:
            continue
        new_cnt = incoming_counts.get(prov_code, 0)
        drop_ratio = (old_cnt - new_cnt) / float(old_cnt)
        if drop_ratio > drop_threshold:
            anomalies.append(
                {
                    "province_code": prov_code,
                    "previous_count": old_cnt,
                    "incoming_count": new_cnt,
                    "drop_ratio": round(drop_ratio, 4),
                }
            )
    return anomalies


@observed_pipeline("dag_gold_serving_sync")
def sync_gold_to_postgis(
    db_conn: Any,
    settings: PipelineSettings,
    silver_override: list[dict[str, Any]] | None = None,
    aliases_override: list[dict[str, Any]] | None = None,
    mappings_override: list[dict[str, Any]] | None = None,
    gold_snapshot_id: str = "iceberg-gold-latest",
    dag_id: str = "dag_gold_serving_sync",
) -> dict[str, Any]:
    """Run Volume Anomaly Gate, then atomically upsert Gold POIs into PostGIS and invalidate Redis."""
    catalog = get_iceberg_catalog(settings)
    destinations = silver_override if silver_override is not None else read_table_rows(catalog, "silver.destinations")
    aliases = aliases_override if aliases_override is not None else read_table_rows(catalog, "silver.destination_aliases")
    mappings = (
        mappings_override if mappings_override is not None else read_table_rows(catalog, "silver.destination_source_mappings")
    )

    run_id = pipeline_run_id()
    with db_conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO pipeline_runs (id, dag_id, layer, status, records_in)
            VALUES (%s::uuid, %s, 'SERVING_SYNC', 'RUNNING', %s)
            """,
            (run_id, dag_id, len(destinations)),
        )
        db_conn.commit()

    anomalies = check_volume_anomaly(db_conn, destinations, settings.volume_anomaly_drop_threshold)
    if anomalies:
        with db_conn.cursor() as cur:
            for item in anomalies:
                cur.execute(
                    """
                    INSERT INTO system_alerts (pipeline_run_id, severity, alert_code, province_code, message, metadata_json)
                    VALUES (%s::uuid, 'CRITICAL', 'VOLUME_ANOMALY', %s, %s, %s::jsonb)
                    """,
                    (
                        run_id,
                        item["province_code"],
                        f"Volume drop {item['drop_ratio']*100:.1f}% exceeds {settings.volume_anomaly_drop_threshold*100:.0f}% threshold",
                        json.dumps(item),
                    ),
                )
            cur.execute(
                """
                UPDATE pipeline_runs
                SET status = 'BLOCKED_ANOMALY', finished_at = NOW(), error_message = %s
                WHERE id = %s::uuid
                """,
                (f"Blocked due to volume anomaly in {len(anomalies)} province(s)", run_id),
            )
            db_conn.commit()
        raise VolumeAnomalyError(f"Volume anomaly detected: {anomalies}")

    now_ts = datetime.now(timezone.utc).replace(tzinfo=None)
    stale_cutoff = now_ts - timedelta(days=settings.freshness_sla_days)

    with db_conn.cursor() as cur:
        cur.execute("SELECT source_name, id::text FROM data_sources")
        source_ids = {r[0]: r[1] for r in cur.fetchall()}

        incoming_ids: list[str] = []
        for dest in destinations:
            dest_id = dest["destination_id"]
            incoming_ids.append(dest_id)
            updated_at = dest["updated_at"]
            if isinstance(updated_at, datetime) and updated_at.tzinfo is not None:
                updated_at = updated_at.astimezone(timezone.utc).replace(tzinfo=None)
            is_stale = updated_at < stale_cutoff or dest["verification_status"] == "STALE"

            cur.execute(
                """
                INSERT INTO destinations (
                    id, canonical_name, normalized_name, category, location,
                    administrative_unit_id, province_code, opening_hours_json,
                    estimated_ticket_price_vnd, verification_status, data_quality_score,
                    primary_source, primary_source_record_id, is_stale,
                    pipeline_run_id, collected_at, updated_at
                )
                VALUES (
                    %s::uuid, %s, %s, %s, ST_SetSRID(ST_MakePoint(%s, %s), 4326)::geography,
                    %s::uuid, %s, %s::jsonb,
                    %s, %s, %s,
                    %s, %s, %s,
                    %s::uuid, NOW(), %s
                )
                ON CONFLICT (id) DO UPDATE SET
                    canonical_name = EXCLUDED.canonical_name,
                    normalized_name = EXCLUDED.normalized_name,
                    category = EXCLUDED.category,
                    location = EXCLUDED.location,
                    administrative_unit_id = EXCLUDED.administrative_unit_id,
                    province_code = EXCLUDED.province_code,
                    opening_hours_json = EXCLUDED.opening_hours_json,
                    estimated_ticket_price_vnd = EXCLUDED.estimated_ticket_price_vnd,
                    verification_status = EXCLUDED.verification_status,
                    data_quality_score = EXCLUDED.data_quality_score,
                    primary_source = EXCLUDED.primary_source,
                    primary_source_record_id = EXCLUDED.primary_source_record_id,
                    is_stale = EXCLUDED.is_stale,
                    pipeline_run_id = EXCLUDED.pipeline_run_id,
                    updated_at = EXCLUDED.updated_at
                """,
                (
                    dest_id,
                    dest["canonical_name"],
                    dest["normalized_name"],
                    dest["category"],
                    float(dest["longitude"]),
                    float(dest["latitude"]),
                    dest["admin_unit_id"],
                    dest["province_code"],
                    dest.get("opening_hours_json"),
                    dest.get("estimated_ticket_price_vnd"),
                    "STALE" if is_stale else dest["verification_status"],
                    int(dest["data_quality_score"]),
                    dest["primary_source"],
                    dest["primary_source_record_id"],
                    is_stale,
                    run_id,
                    updated_at,
                ),
            )

        for al in aliases:
            if al["destination_id"] not in incoming_ids:
                continue
            cur.execute(
                """
                INSERT INTO destination_aliases (destination_id, alias_name, normalized_alias, source_name)
                VALUES (%s::uuid, %s, %s, %s)
                ON CONFLICT (destination_id, normalized_alias) DO NOTHING
                """,
                (al["destination_id"], al["alias_name"], al["normalized_alias"], al["source_name"]),
            )

        for mp in mappings:
            if mp["destination_id"] not in incoming_ids:
                continue
            src_uuid = source_ids.get(mp["source_name"])
            if not src_uuid:
                continue
            cur.execute(
                """
                INSERT INTO destination_source_mappings (
                    destination_id, source_id, source_record_id, license_type,
                    bronze_object_uri, collected_at, pipeline_run_id
                )
                VALUES (%s::uuid, %s::uuid, %s, %s, %s, %s, %s::uuid)
                ON CONFLICT (destination_id, source_id, source_record_id) DO UPDATE SET
                    bronze_object_uri = EXCLUDED.bronze_object_uri,
                    pipeline_run_id = EXCLUDED.pipeline_run_id
                """,
                (
                    mp["destination_id"],
                    src_uuid,
                    mp["source_record_id"],
                    mp["license_type"],
                    mp["bronze_object_uri"],
                    mp["collected_at"],
                    run_id,
                ),
            )
            cur.execute(
                """
                INSERT INTO data_lineage_records (
                    destination_id, pipeline_run_id, bronze_object_uri, silver_record_id, gold_snapshot_id
                )
                VALUES (%s::uuid, %s::uuid, %s, %s, %s)
                """,
                (
                    mp["destination_id"],
                    run_id,
                    mp["bronze_object_uri"],
                    mp["destination_id"],
                    gold_snapshot_id,
                ),
            )

        cur.execute(
            """
            UPDATE pipeline_runs
            SET status = 'SUCCESS', records_out = %s, finished_at = NOW()
            WHERE id = %s::uuid
            """,
            (len(destinations), run_id),
        )
        db_conn.commit()

    # Incremental RAG embedding sync (RSK-016)
    rag_res = {"chunks_upserted": 0, "skipped_unchanged": 0}
    try:
        rag_res = sync_rag_embeddings(db_conn)
    except Exception:
        pass

    # Invalidate Gold search cache in Redis after commit succeeds
    try:
        r = redis.Redis.from_url(settings.redis_url, decode_responses=True, socket_timeout=2.0)
        keys = list(r.scan_iter(match="gold:*"))
        if keys:
            r.delete(*keys)
        r.close()
    except Exception:
        pass

    return {
        "pipeline_run_id": run_id,
        "synced_destinations": len(destinations),
        "rag_chunks_upserted": rag_res["chunks_upserted"],
        "status": "SUCCESS",
    }
