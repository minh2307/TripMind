"""Silver Transformation, Spatial/Fuzzy Deduplication & Data Quality Gate (FR-TRN-001, FR-TRN-002)."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from pipelines.tripmind_de.contracts import BreakingSchemaError, validate_bronze_schema_compatibility
from pipelines.tripmind_de.duckdb_spatial import connect_spatial, read_bronze_rows
from pipelines.tripmind_de.lakehouse import (
    append_idempotent,
    get_iceberg_catalog,
    overwrite_table_rows,
)
from pipelines.tripmind_de.observability import observed_pipeline, pipeline_run_id
from pipelines.tripmind_de.settings import PipelineSettings
from pipelines.tripmind_de.text_utils import haversine_meters, name_similarity, normalize_vi_text

VALID_CATEGORIES = frozenset({"BEACH", "MOUNTAIN", "CULTURE", "FOOD", "ENTERTAINMENT"})
SOURCE_PRIORITY = {
    "PUBLIC_TOURISM_PORTALS": 3,
    "WIKIDATA_WIKIPEDIA": 2,
    "OSM_OVERPASS_GEOFABRIK": 1,
}


def _infer_category(raw_payload: dict[str, Any]) -> str:
    cat = str(raw_payload.get("category") or "").upper().strip()
    if cat in VALID_CATEGORIES:
        return cat
    tags = raw_payload.get("tags") or {}
    natural = str(tags.get("natural", "")).lower()
    tourism = str(tags.get("tourism", "")).lower()
    amenity = str(tags.get("amenity", "")).lower()
    if natural == "beach":
        return "BEACH"
    if natural in {"peak", "mountain", "ridge"}:
        return "MOUNTAIN"
    if amenity in {"restaurant", "cafe", "food_court"}:
        return "FOOD"
    if tourism in {"theme_park", "zoo", "aquarium"}:
        return "ENTERTAINMENT"
    return "CULTURE"


def _compute_dq_score(
    has_hours: bool,
    has_price: bool,
    has_description: bool,
    source_count: int,
) -> int:
    score = 55
    if has_hours:
        score += 15
    if has_price:
        score += 15
    if has_description:
        score += 5
    if source_count > 1:
        score += 10
    return min(100, score)


@observed_pipeline("dag_silver_transform_dq")
def run_silver_transform_and_dq(
    db_conn: Any,
    settings: PipelineSettings,
    bronze_override: list[dict[str, Any]] | None = None,
    dag_id: str = "dag_silver_transform_dq",
) -> dict[str, Any]:
    """Run DQ gate, spatial+fuzzy dedup, and materialize Silver Iceberg tables."""
    run_id = pipeline_run_id()
    catalog = get_iceberg_catalog(settings)

    with db_conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO pipeline_runs (id, dag_id, layer, status)
            VALUES (%s::uuid, %s, 'SILVER', 'RUNNING')
            """,
            (run_id, dag_id),
        )
        cur.execute("SELECT source_name, license_type FROM data_sources")
        license_by_source = {r[0]: r[1] for r in cur.fetchall()}
        cur.execute(
            """
            SELECT unit_code, id::text
            FROM administrative_units
            WHERE is_current = TRUE AND level_type = 'PROVINCE_CITY'
            """
        )
        admin_by_province = {r[0]: r[1] for r in cur.fetchall()}
        db_conn.commit()

    if bronze_override is not None:
        bronze_rows = bronze_override
    else:
        with connect_spatial(settings) as reader:
            bronze_rows = read_bronze_rows(reader, catalog)

    try:
        validate_bronze_schema_compatibility(bronze_rows)
    except BreakingSchemaError as exc:
        with db_conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO data_quality_runs (
                    pipeline_run_id, suite_name, passed, schema_drift_detected, evaluated_count, failed_count
                )
                VALUES (%s::uuid, 'silver_destination_contract', FALSE, TRUE, %s, %s)
                """,
                (run_id, len(bronze_rows), len(bronze_rows)),
            )
            cur.execute(
                """
                INSERT INTO system_alerts (pipeline_run_id, severity, alert_code, message)
                VALUES (%s::uuid, 'CRITICAL', 'BREAKING_SCHEMA_DRIFT', %s)
                """,
                (run_id, str(exc)),
            )
            cur.execute(
                """
                UPDATE pipeline_runs
                SET status = 'FAILED', records_in = %s, records_quarantined = %s, finished_at = NOW(), error_message = %s
                WHERE id = %s::uuid
                """,
                (len(bronze_rows), len(bronze_rows), str(exc), run_id),
            )
            db_conn.commit()
        raise

    now_ts = datetime.now(timezone.utc).replace(tzinfo=None)
    stale_cutoff = now_ts - timedelta(days=settings.freshness_sla_days)

    valid_candidates: list[dict[str, Any]] = []
    quarantine_rows: list[dict[str, Any]] = []

    for row in bronze_rows:
        payload = json.loads(row["raw_payload_json"])
        raw_name = (row.get("raw_name") or payload.get("name") or "").strip()
        lat = row.get("latitude")
        lng = row.get("longitude")
        province_code = str(row.get("province_code") or "").strip()
        admin_unit_id = admin_by_province.get(province_code)
        category = _infer_category(payload)
        ticket_price = payload.get("estimated_ticket_price_vnd")
        if ticket_price is None:
            ticket_price = payload.get("ticket_price_vnd_raw")
        opening_hours = payload.get("opening_hours_json")
        if opening_hours is None and payload.get("opening_hours_raw"):
            opening_hours = {"raw": payload.get("opening_hours_raw")}

        failures: list[str] = []
        if not raw_name:
            failures.append("MISSING_CANONICAL_NAME")
        if lat is None or lng is None:
            failures.append("MISSING_COORDINATES")
        elif not (8.0 <= float(lat) <= 23.5 and 102.0 <= float(lng) <= 110.0):
            failures.append("OUTSIDE_VIETNAM_BOUNDING_BOX")
        if not admin_unit_id:
            failures.append("UNKNOWN_PROVINCE_CODE")
        if ticket_price is not None and (not isinstance(ticket_price, int) or ticket_price < 0):
            failures.append("INVALID_TICKET_PRICE")

        if failures:
            quarantine_rows.append(
                {
                    "quarantine_id": str(uuid.uuid4()),
                    "pipeline_run_id": run_id,
                    "source_name": row["source_name"],
                    "source_record_id": row.get("source_record_id"),
                    "failure_stage": "SILVER_DQ_GATE",
                    "failure_reason": "; ".join(failures),
                    "raw_payload_json": row["raw_payload_json"],
                    "resolution_status": "OPEN",
                    "failed_at": now_ts,
                }
            )
            continue

        updated_at = row.get("source_updated_at") or row.get("collected_at") or now_ts
        if isinstance(updated_at, datetime) and updated_at.tzinfo is not None:
            updated_at = updated_at.astimezone(timezone.utc).replace(tzinfo=None)

        valid_candidates.append(
            {
                "raw_name": raw_name,
                "normalized_name": normalize_vi_text(raw_name),
                "category": category,
                "latitude": float(lat),
                "longitude": float(lng),
                "province_code": province_code,
                "admin_unit_id": admin_unit_id,
                "opening_hours_json": json.dumps(opening_hours, ensure_ascii=False)
                if isinstance(opening_hours, dict)
                else (str(opening_hours) if opening_hours is not None else None),
                "estimated_ticket_price_vnd": int(ticket_price) if ticket_price is not None else None,
                "description": payload.get("description") or payload.get("description_vi"),
                "source_name": row["source_name"],
                "source_record_id": row["source_record_id"],
                "license_type": license_by_source.get(row["source_name"], "OPEN_DATA"),
                "bronze_object_uri": (
                    f"s3://{settings.minio_bucket}/iceberg/bronze/raw_poi_events/"
                    f"source={row['source_name']}/prov={province_code}/{row['payload_checksum'][:12]}"
                ),
                "collected_at": row["collected_at"].replace(tzinfo=None)
                if isinstance(row["collected_at"], datetime) and row["collected_at"].tzinfo
                else row["collected_at"],
                "updated_at": updated_at,
                "verified_flag": bool(payload.get("verified")),
            }
        )

    # Spatial (<= 150m) + Fuzzy Name (>= 0.82) Deduplication
    clusters: list[list[dict[str, Any]]] = []
    for cand in valid_candidates:
        placed = False
        for cluster in clusters:
            rep = cluster[0]
            if rep["province_code"] != cand["province_code"]:
                continue
            dist_m = haversine_meters(rep["latitude"], rep["longitude"], cand["latitude"], cand["longitude"])
            sim = name_similarity(rep["raw_name"], cand["raw_name"])
            if dist_m <= 150.0 and sim >= 0.82:
                cluster.append(cand)
                placed = True
                break
        if not placed:
            clusters.append([cand])

    silver_destinations: list[dict[str, Any]] = []
    silver_aliases: list[dict[str, Any]] = []
    silver_mappings: list[dict[str, Any]] = []

    for cluster in clusters:
        # Sort contributors by source priority & richness so Golden Record selection is deterministic
        cluster_sorted = sorted(
            cluster,
            key=lambda c: (
                int(c["opening_hours_json"] is not None) + int(c["estimated_ticket_price_vnd"] is not None),
                SOURCE_PRIORITY.get(c["source_name"], 0),
                c["updated_at"],
            ),
            reverse=True,
        )
        primary = cluster_sorted[0]
        # Deterministic UUID5 for idempotent replay across Bronze -> Silver -> Gold
        det_key = f"{primary['province_code']}:{primary['normalized_name']}:{round(primary['latitude'], 3)}:{round(primary['longitude'], 3)}"
        dest_id = str(uuid.uuid5(uuid.NAMESPACE_DNS, det_key))

        # Merge verified optional attributes without fabricating NULLs
        merged_hours = next((c["opening_hours_json"] for c in cluster_sorted if c["opening_hours_json"] is not None), None)
        merged_price = next(
            (c["estimated_ticket_price_vnd"] for c in cluster_sorted if c["estimated_ticket_price_vnd"] is not None),
            None,
        )
        merged_desc = next((c["description"] for c in cluster_sorted if c["description"]), None)
        distinct_sources = {c["source_name"] for c in cluster_sorted}
        dq_score = _compute_dq_score(
            has_hours=merged_hours is not None,
            has_price=merged_price is not None,
            has_description=merged_desc is not None,
            source_count=len(distinct_sources),
        )
        latest_updated = max(c["updated_at"] for c in cluster_sorted)
        if latest_updated < stale_cutoff:
            verification_status = "STALE"
        elif any(c["verified_flag"] for c in cluster_sorted) or (merged_hours is not None and merged_price is not None):
            verification_status = "VERIFIED"
        else:
            verification_status = "UNVERIFIED"

        silver_destinations.append(
            {
                "destination_id": dest_id,
                "canonical_name": primary["raw_name"],
                "normalized_name": primary["normalized_name"],
                "category": primary["category"],
                "latitude": primary["latitude"],
                "longitude": primary["longitude"],
                "province_code": primary["province_code"],
                "admin_unit_id": primary["admin_unit_id"],
                "opening_hours_json": merged_hours,
                "estimated_ticket_price_vnd": merged_price,
                "verification_status": verification_status,
                "data_quality_score": dq_score,
                "primary_source": primary["source_name"],
                "primary_source_record_id": primary["source_record_id"],
                "pipeline_run_id": run_id,
                "updated_at": latest_updated,
            }
        )

        seen_aliases: set[str] = set()
        seen_mappings: set[tuple[str, str]] = set()
        for contrib in cluster_sorted:
            norm_alias = contrib["normalized_name"]
            if norm_alias not in seen_aliases:
                seen_aliases.add(norm_alias)
                silver_aliases.append(
                    {
                        "alias_id": str(uuid.uuid5(uuid.NAMESPACE_DNS, f"{dest_id}:alias:{norm_alias}")),
                        "destination_id": dest_id,
                        "province_code": primary["province_code"],
                        "alias_name": contrib["raw_name"],
                        "normalized_alias": norm_alias,
                        "source_name": contrib["source_name"],
                    }
                )
            map_key = (contrib["source_name"], contrib["source_record_id"])
            if map_key not in seen_mappings:
                seen_mappings.add(map_key)
                silver_mappings.append(
                    {
                        "mapping_id": str(uuid.uuid5(uuid.NAMESPACE_DNS, f"{dest_id}:map:{map_key[0]}:{map_key[1]}")),
                        "destination_id": dest_id,
                        "source_name": contrib["source_name"],
                        "source_record_id": contrib["source_record_id"],
                        "license_type": contrib["license_type"],
                        "bronze_object_uri": contrib["bronze_object_uri"],
                        "collected_at": contrib["collected_at"],
                        "pipeline_run_id": run_id,
                    }
                )

    if quarantine_rows:
        append_idempotent(catalog, "quarantine.poi_quarantine", quarantine_rows, ("quarantine_id",))

    overwrite_table_rows(catalog, "silver.destinations", silver_destinations)
    overwrite_table_rows(catalog, "silver.destination_aliases", silver_aliases)
    overwrite_table_rows(catalog, "silver.destination_source_mappings", silver_mappings)

    with db_conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO data_quality_runs (
                pipeline_run_id, suite_name, passed, schema_drift_detected, evaluated_count, failed_count
            )
            VALUES (%s::uuid, 'silver_destination_contract', TRUE, FALSE, %s, %s)
            """,
            (run_id, len(bronze_rows), len(quarantine_rows)),
        )
        cur.execute(
            """
            UPDATE pipeline_runs
            SET status = 'SUCCESS', records_in = %s, records_out = %s, records_quarantined = %s, finished_at = NOW()
            WHERE id = %s::uuid
            """,
            (len(bronze_rows), len(silver_destinations), len(quarantine_rows), run_id),
        )
        db_conn.commit()

    return {
        "pipeline_run_id": run_id,
        "records_in": len(bronze_rows),
        "silver_destinations": len(silver_destinations),
        "aliases_count": len(silver_aliases),
        "source_mappings_count": len(silver_mappings),
        "quarantined_count": len(quarantine_rows),
    }
