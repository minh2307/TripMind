"""Silver Transformation, Spatial/Fuzzy Deduplication & Data Quality Gate (FR-TRN-001, FR-TRN-002)."""

from __future__ import annotations

import json
import math
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

import pyarrow as pa
from pyiceberg.types import StringType

from pipelines.tripmind_de.attribute_parser import parse_destination_attributes
from pipelines.tripmind_de.destination_enrichment import validated_enrichment_description
from pipelines.tripmind_de.contracts import (
    BreakingSchemaError, load_silver_contract, validate_bronze_schema_compatibility,
    validate_silver_schema, validate_silver_table_schema, run_silver_expectations,
)
from pipelines.tripmind_de.duckdb_spatial import connect_spatial
from pipelines.tripmind_de.admin_geometry import resolve_admin_geometry
from pipelines.tripmind_de.quarantine_replay import enqueue_approved_replays, complete_approved_replays
from pipelines.tripmind_de.lakehouse import (
    append_idempotent,
    get_iceberg_catalog,
    read_table_rows,
)
from pipelines.tripmind_de.observability import observed_pipeline, pipeline_run_id
from pipelines.tripmind_de.settings import PipelineSettings
from pipelines.tripmind_de.pinned_admin import pinned_admin_rows
from pipelines.tripmind_de.gold_release import SOURCE_TABLES, pin_snapshots
from pipelines.tripmind_de.text_utils import destination_name, haversine_meters, name_similarity, normalize_vi_text

VALID_CATEGORIES = frozenset({"BEACH", "MOUNTAIN", "CULTURE", "FOOD", "ENTERTAINMENT"})
SOURCE_PRIORITY = {
    "PUBLIC_TOURISM_PORTALS": 3,
    "WIKIDATA_WIKIPEDIA": 2,
    "OSM_OVERPASS_GEOFABRIK": 1,
}


def _source_identity(row: dict[str, Any]) -> tuple[str, str]:
    return row["source_name"], row["source_record_id"]


def _source_time(value: Any) -> datetime:
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if not isinstance(value, datetime):
        return datetime.min
    return value.astimezone(timezone.utc).replace(tzinfo=None) if value.tzinfo else value


def newest_source_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Collapse source versions before quality/richness can resurrect old attributes."""
    newest: dict[tuple[str, str], dict[str, Any]] = {}
    def order(row):
        return (
            _source_time(row.get("source_updated_at") or row.get("collected_at")),
            _source_time(row.get("collected_at")), row["payload_checksum"],
        )
    for row in rows:
        key = _source_identity(row)
        if key not in newest or order(row) > order(newest[key]):
            newest[key] = row
    return [newest[key] for key in sorted(newest)]


def select_source_filter(rows: list[dict], selection: dict, snapshot_id: int) -> list[dict]:
    """Validate the exact historical selection before collapsing source versions."""
    if selection.get("source_snapshot_id") != snapshot_id:
        raise ValueError("Backfill selection belongs to a different Bronze snapshot")
    start = _source_time(selection["start_date"])
    end = _source_time(selection["end_date"])
    if start >= end or not selection.get("source_name") or selection["source_name"] == "ALL":
        raise ValueError("Backfill selection requires an explicit source and ordered dates")
    selected = [row for row in rows if row["source_name"] == selection["source_name"]
        and (selection["province_code"] == "ALL" or row["province_code"] == selection["province_code"])
        and row.get("source_updated_at") is not None
        and start <= _source_time(row["source_updated_at"]) < end]
    if sorted(row["ingestion_id"] for row in selected) != selection.get("ingestion_ids"):
        raise ValueError("Backfill ingestion IDs do not match the pinned source/date/province selection")
    return selected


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


def _cluster_candidates(candidates, previous_ids):
    """Keep ordered first-match semantics while visiting only viable representatives."""
    clusters = []
    cells = {}
    persistent = {}
    for cand in candidates:
        # At Vietnam's latitudes a 0.002 degree cell is wider than 150m on both axes.
        x, y = math.floor(cand['longitude'] / 0.002), math.floor(cand['latitude'] / 0.002)
        possible = set()
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                possible.update(cells.get((cand['province_code'], x + dx, y + dy), ()))
        known_id = previous_ids.get(_source_identity(cand))
        if known_id:
            possible.update(persistent.get(known_id, ()))
        chosen = None
        for index in sorted(possible):
            cluster = clusters[index]
            rep = cluster[0]
            if known_id and index in persistent.get(known_id, ()):
                chosen = index
                break
            if rep['province_code'] != cand['province_code']:
                continue
            if cand['name_is_placeholder'] or any(c['name_is_placeholder'] for c in cluster):
                continue
            if haversine_meters(rep['latitude'], rep['longitude'], cand['latitude'], cand['longitude']) <= 150.0:
                if name_similarity(rep['raw_name'], cand['raw_name']) >= 0.82:
                    chosen = index
                    break
        if chosen is None:
            chosen = len(clusters)
            clusters.append([])
            cells.setdefault((cand['province_code'], x, y), set()).add(chosen)
        clusters[chosen].append(cand)
        if known_id:
            persistent.setdefault(known_id, set()).add(chosen)
    return clusters


@observed_pipeline("dag_silver_transform_dq")
def run_silver_transform_and_dq(
    db_conn: Any,
    settings: PipelineSettings,
    bronze_override: list[dict[str, Any]] | None = None,
    dag_id: str = "dag_silver_transform_dq",
    source_snapshots: dict[str, int] | None = None,
    source_filter: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run DQ gate, spatial+fuzzy dedup, and materialize Silver Iceberg tables."""
    if bronze_override is not None and (source_snapshots is not None or source_filter is not None):
        raise ValueError("An override cannot claim evidence for a pinned Bronze snapshot")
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
        cur.execute("SELECT source_name, license_type, tos_approved, is_active FROM data_sources")
        source_registry = {r[0]: {"source_name": r[0], "license_type": r[1],
            "tos_approved": r[2], "is_active": r[3]} for r in cur.fetchall()}
        license_by_source = {name: row["license_type"] for name, row in source_registry.items()}
        admin_rows = []
        if bronze_override is not None:
            cur.execute("""SELECT unit_code, id::text, ST_AsGeoJSON(boundary_geom)
                FROM administrative_units WHERE is_current=TRUE AND level_type='PROVINCE_CITY'""")
            admin_rows = cur.fetchall()
        db_conn.commit()

    pinned_sources = source_snapshots is not None
    source_snapshots = dict(source_snapshots or {})
    if pinned_sources and (not source_snapshots.get("bronze.raw_poi_events") or any(type(v) is not int or v <= 0 for v in source_snapshots.values())):
        raise ValueError("Source snapshots require exact positive snapshot IDs including bronze.raw_poi_events")
    if bronze_override is None:
        if pinned_sources and not source_snapshots.get("bronze.raw_admin_units_vn"):
            raise ValueError("Source snapshot IDs require the exact administrative snapshot")
        if not pinned_sources:
            source_snapshots.update(pin_snapshots(catalog, ["bronze.raw_admin_units_vn"]))
        admin_history = pinned_admin_rows(db_conn, catalog, source_snapshots["bronze.raw_admin_units_vn"])
        admin_rows = [(r["unit_code"], r["id"], r["geometry_geojson"]) for r in admin_history
                      if r["is_current"] and r["level_type"] == "PROVINCE_CITY"]
    commune_rows = [r for r in admin_history if r["is_current"] and r["level_type"] == "COMMUNE_WARD_SPECIAL"] if bronze_override is None else []
    admin_by_province = {r[0]: r[1] for r in admin_rows}
    geometries = [{"unit_code": r[0], "id": r[1], "geometry_geojson": r[2]}
                  for r in admin_rows if len(r) > 2 and r[2]]
    if bronze_override is not None:
        bronze_rows = bronze_override
    else:
        if not pinned_sources:
            enqueue_approved_replays(db_conn, catalog)
        # Pin the catalog metadata used by the scan before any concurrent ingestion.
        source_table = catalog.load_table("bronze.raw_poi_events")
        snapshot = (source_table.snapshot_by_id(source_snapshots["bronze.raw_poi_events"])
                    if pinned_sources else source_table.current_snapshot())
        if pinned_sources and snapshot is None:
            raise ValueError("Pinned Bronze snapshot does not exist")
        if snapshot is not None:
            source_snapshots["bronze.raw_poi_events"] = snapshot.snapshot_id
            bronze_rows = read_table_rows(catalog, "bronze.raw_poi_events", snapshot_id=snapshot.snapshot_id)
        else:
            bronze_rows = []

    if bronze_override is None:
        source_snapshots.update(pin_snapshots(catalog, [name for name in SOURCE_TABLES if name not in source_snapshots]))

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

    if source_filter is not None:
        bronze_rows = select_source_filter(bronze_rows, source_filter, source_snapshots["bronze.raw_poi_events"])
    for source in {row["source_name"] for row in bronze_rows}:
        if source not in source_registry:
            raise ValueError("Silver contributors require approved active source metadata")
    approved_sources = {name for name, registration in source_registry.items()
                        if registration["tos_approved"] and registration["is_active"]}
    # Bronze retains history even after a registered source loses approval.
    eligible_rows = [row for row in bronze_rows if row["source_name"] in approved_sources]
    records_excluded_source_policy = len(bronze_rows) - len(eligible_rows)
    if bronze_rows and not eligible_rows:
        raise ValueError("Silver contributors require approved active source metadata")
    bronze_rows = eligible_rows

    contract = load_silver_contract(settings)
    current_rows = newest_source_rows(bronze_rows)
    now_ts = datetime.now(timezone.utc).replace(tzinfo=None)
    stale_cutoff = now_ts - timedelta(days=settings.freshness_sla_days)

    valid_candidates: list[dict[str, Any]] = []
    quarantine_rows: list[dict[str, Any]] = []
    previous_mappings = read_table_rows(catalog, "silver.destination_source_mappings")
    previous_ids = {_source_identity(row): row["destination_id"] for row in previous_mappings}
    previous_aliases = [] if pinned_sources else read_table_rows(catalog, "silver.destination_aliases")
    name_history: dict[tuple[str, str], set[str]] = {}
    for row in bronze_rows:
        name = destination_name(row.get("raw_name"), json.loads(row["raw_payload_json"]))
        if name:
            name_history.setdefault(_source_identity(row), set()).add(name)

    spatial = connect_spatial(settings) if geometries or commune_rows else None
    for row in current_rows:
        payload = json.loads(row["raw_payload_json"])
        raw_name = destination_name(row.get("raw_name"), payload)
        lat = row.get("latitude")
        lng = row.get("longitude")
        province_code = str(row.get("province_code") or "").strip()
        admin_unit_id = admin_by_province.get(province_code)
        category = _infer_category(payload)
        failures: list[str] = []
        try:
            opening_hours, ticket_price = parse_destination_attributes(payload)
        except ValueError:
            opening_hours, ticket_price = None, None
            failures.append("INVALID_TICKET_PRICE")
        if not raw_name:
            failures.append("MISSING_CANONICAL_NAME")
        if lat is None or lng is None:
            failures.append("MISSING_COORDINATES")
        elif not (8.0 <= float(lat) <= 23.5 and 102.0 <= float(lng) <= 110.0):
            failures.append("OUTSIDE_VIETNAM_BOUNDING_BOX")
        if bronze_override is None and not geometries:
            admin_unit_id = None
            failures.append("MISSING_APPROVED_ADMIN_GEOMETRY")
        if spatial is not None and lat is not None and lng is not None:
            try:
                matched = resolve_admin_geometry(spatial, geometries, float(lng), float(lat))
            except ValueError:
                matched = None
                failures.append("AMBIGUOUS_ADMIN_BOUNDARY")
            if matched:
                province_code = matched["unit_code"]
                admin_unit_id = matched["id"]
                children = [unit for unit in commune_rows if unit["parent_code"] == province_code]
                if children:
                    try:
                        commune = resolve_admin_geometry(spatial, children, float(lng), float(lat))
                    except ValueError:
                        commune = None
                        failures.append("AMBIGUOUS_ADMIN_BOUNDARY")
                    if commune:
                        admin_unit_id = commune["id"]
                    else:
                        admin_unit_id = None
                        failures.append("OUTSIDE_APPROVED_COMMUNE_GEOMETRY")
            else:
                admin_unit_id = None
                failures.append("OUTSIDE_APPROVED_ADMIN_GEOMETRY")
        if not admin_unit_id:
            failures.append("UNKNOWN_PROVINCE_CODE")

        if failures:
            quarantine_rows.append(
                {
                    "quarantine_id": str(uuid.uuid5(uuid.NAMESPACE_URL, f"quarantine:{row['source_name']}:{row['source_record_id']}:{row['payload_checksum']}")),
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

        enriched_description = validated_enrichment_description(
            payload, row["source_name"], row["source_record_id"], previous_ids.get(_source_identity(row)),
            approved_sources=approved_sources,
        )
        valid_candidates.append(
            {
                "raw_name": raw_name,
                "name_is_placeholder": payload.get("name_is_placeholder") is True,
                "normalized_name": normalize_vi_text(raw_name),
                "category": category,
                "latitude": float(lat),
                "longitude": float(lng),
                "province_code": province_code,
                "admin_unit_id": admin_unit_id,
                "opening_hours_json": json.dumps(opening_hours, ensure_ascii=False)
                if opening_hours is not None else None,
                "estimated_ticket_price_vnd": ticket_price,
                "description": payload.get("description") or payload.get("description_vi")
                or enriched_description,
                "source_name": row["source_name"],
                "source_record_id": row["source_record_id"],
                "ingestion_id": row["ingestion_id"],
                "payload_checksum": row["payload_checksum"],
                "license_type": license_by_source.get(row["source_name"], "OPEN_DATA"),
                "bronze_object_uri": (
                    f"s3://{settings.minio_bucket}/iceberg/bronze/raw_poi_events/"
                    f"source={row['source_name']}/prov={province_code}/{row['payload_checksum'][:12]}"
                ),
                "collected_at": row["collected_at"].replace(tzinfo=None)
                if isinstance(row["collected_at"], datetime) and row["collected_at"].tzinfo
                else row["collected_at"],
                "updated_at": updated_at,
            }
        )

    if spatial is not None:
        spatial.close()

    # Spatial (<= 150m) + Fuzzy Name (>= 0.82) Deduplication
    clusters = _cluster_candidates(valid_candidates, previous_ids)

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
                _source_identity(c),
            ),
            reverse=True,
        )
        primary = cluster_sorted[0]
        # Reuse persistent source mappings even after a rename, move or primary-source change.
        known_ids = sorted({previous_ids[_source_identity(c)] for c in cluster if _source_identity(c) in previous_ids})
        anchor = min(_source_identity(c) for c in cluster)
        dest_id = known_ids[0] if known_ids else str(uuid.uuid5(uuid.NAMESPACE_URL, json.dumps(anchor)))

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
        elif merged_hours is not None and merged_price is not None:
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
                "description": merged_desc,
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
        aliases_to_keep = [
            (al["alias_name"], al["source_name"])
            for al in previous_aliases if al["destination_id"] in (known_ids or [dest_id])
            and al["source_name"] in approved_sources
        ]
        for contrib in cluster_sorted:
            aliases_to_keep.extend((name, contrib["source_name"]) for name in sorted(name_history[_source_identity(contrib)]))
        for name, source in aliases_to_keep:
            norm_alias = normalize_vi_text(name)
            if norm_alias in seen_aliases:
                continue
            seen_aliases.add(norm_alias)
            silver_aliases.append({
                "alias_id": str(uuid.uuid5(uuid.NAMESPACE_DNS, f"{dest_id}:alias:{norm_alias}")),
                "destination_id": dest_id, "province_code": primary["province_code"],
                "alias_name": name, "normalized_alias": norm_alias, "source_name": source,
            })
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
                        "ingestion_id": contrib["ingestion_id"],
                        "payload_checksum": contrib["payload_checksum"],
                        "license_type": contrib["license_type"],
                        "bronze_object_uri": contrib["bronze_object_uri"],
                        "collected_at": contrib["collected_at"],
                        "pipeline_run_id": run_id,
                    }
                )

    if quarantine_rows:
        append_idempotent(catalog, "quarantine.poi_quarantine", quarantine_rows, ("quarantine_id",))

    table = catalog.load_table("silver.destinations")
    if "description" not in {field.name for field in table.schema().fields}:
        with table.update_schema() as update:
            update.add_column("description", StringType())

    # Every gate runs before any approved Silver snapshot is replaced.
    ratio = len(quarantine_rows) / len(current_rows) if current_rows else 0.0
    schema_drift = False
    ge_result = None
    gate_error = None
    try:
        validate_silver_schema(silver_destinations, contract)
        validate_silver_table_schema(catalog.load_table("silver.destinations"), contract)
        ge_result = run_silver_expectations(silver_destinations, contract)
        if not ge_result["success"]:
            raise ValueError("Silver Great Expectations suite failed")
        if ratio > contract["great_expectations_gate"]["max_batch_failure_ratio"]:
            raise ValueError(f"Silver failure ratio {ratio:.3f} exceeds contract threshold")
    except (BreakingSchemaError, ValueError) as exc:
        schema_drift = isinstance(exc, BreakingSchemaError)
        gate_error = exc
    if gate_error:
        with db_conn.cursor() as cur:
            cur.execute(
                """INSERT INTO data_quality_runs
                (pipeline_run_id, suite_name, passed, schema_drift_detected, evaluated_count, failed_count)
                VALUES (%s::uuid, 'silver_destination_contract', FALSE, %s, %s, %s)""",
                (run_id, schema_drift, len(current_rows), len(quarantine_rows)),
            )
            cur.execute(
                """INSERT INTO system_alerts (pipeline_run_id, severity, alert_code, message)
                VALUES (%s::uuid, 'CRITICAL', 'SILVER_DQ_GATE_FAILED', %s)""", (run_id, str(gate_error)),
            )
            cur.execute(
                """UPDATE pipeline_runs SET status='FAILED', records_in=%s, records_quarantined=%s,
                finished_at=NOW(), error_message=%s WHERE id=%s::uuid""",
                (len(current_rows), len(quarantine_rows), str(gate_error), run_id),
            )
            db_conn.commit()
        raise gate_error

    silver_snapshots = {}
    for table_id, rows in (
        ("silver.destinations", silver_destinations),
        ("silver.destination_aliases", silver_aliases),
        ("silver.destination_source_mappings", silver_mappings),
    ):
        table = catalog.load_table(table_id)
        table.overwrite(pa.Table.from_pylist(rows, schema=table.schema().as_arrow()))
        # This handle contains our commit, even if another run commits before the next table.
        silver_snapshots[table_id] = table.current_snapshot().snapshot_id

    with db_conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO data_quality_runs (
                pipeline_run_id, suite_name, passed, schema_drift_detected, evaluated_count, failed_count
            )
            VALUES (%s::uuid, 'silver_destination_contract', TRUE, FALSE, %s, %s)
            """,
            (run_id, len(current_rows), len(quarantine_rows)),
        )
        cur.execute(
            """
            UPDATE pipeline_runs
            SET status = 'SUCCESS', records_in = %s, records_out = %s, records_quarantined = %s, finished_at = NOW()
            WHERE id = %s::uuid
            """,
            (len(bronze_rows) + records_excluded_source_policy, len(silver_destinations), len(quarantine_rows), run_id),
        )
        db_conn.commit()

    if bronze_override is None:
        complete_approved_replays(db_conn, silver_mappings, run_id)
    dq_sources = {name: source_snapshots[name] for name in ("bronze.raw_poi_events", "bronze.raw_admin_units_vn") if name in source_snapshots}
    return {
        "source_snapshots": source_snapshots,
        "source_filter": source_filter,
        "silver_snapshots": silver_snapshots,
        "dq_evidence": {"status": "PASS", "run_id": run_id, "source_filter": source_filter,
            "source_registry": source_registry, "source_snapshots": dq_sources, "silver_snapshots": silver_snapshots,
            "artifact": f"data_quality_runs:{run_id}:silver_destination_contract",
            "metrics": {"evaluated_count": len(current_rows), "failed_count": len(quarantine_rows),
                "source_policy_excluded_count": records_excluded_source_policy,
                "failure_ratio": ratio, "threshold": contract["great_expectations_gate"]["max_batch_failure_ratio"],
                "ge_statistics": ge_result["statistics"], "silver_snapshots": silver_snapshots,
                "source_snapshots": dq_sources}},
        "schema_evidence": {"status": "PASS", "run_id": run_id, "source_filter": source_filter,
            "source_registry": source_registry, "source_snapshots": dq_sources, "silver_snapshots": silver_snapshots,
            "artifact": f"{contract['id']}:{contract['contract_version']}",
            "metrics": {"schema_compatible": True, "silver_snapshots": silver_snapshots, "source_snapshots": dq_sources}},
        "pipeline_run_id": run_id,
        "records_in": len(bronze_rows) + records_excluded_source_policy,
        "records_excluded_source_policy": records_excluded_source_policy,
        "silver_destinations": len(silver_destinations),
        "aliases_count": len(silver_aliases),
        "source_mappings_count": len(silver_mappings),
        "quarantined_count": len(quarantine_rows),
    }
