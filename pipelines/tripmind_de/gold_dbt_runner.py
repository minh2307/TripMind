"""Prepare DuckDB staging from Iceberg + PostGIS and execute dbt Gold Marts (FR-TRN-003)."""

from __future__ import annotations

import os
import hashlib
import json
import uuid
from datetime import date
import subprocess
from pathlib import Path
from typing import Any

import duckdb
import pyarrow as pa

from pipelines.tripmind_de.lakehouse import (
    get_iceberg_catalog,
    read_table_rows,
)
from pipelines.tripmind_de.observability import observed_pipeline
from pipelines.tripmind_de.gold_release import (GOLD_TABLES, SILVER_TABLES, SOURCE_TABLES, ReleaseValidationError, build_release, load_release, merge_history, pin_snapshots, read_release_table)
from pipelines.tripmind_de.settings import PipelineSettings
from pipelines.tripmind_de.pinned_admin import pinned_admin_rows


def materialize_dbt_staging(
    db_conn: Any,
    settings: PipelineSettings,
    duckdb_path: Path,
    snapshots: dict[str, int],
    source_registry: dict[str, dict],
) -> None:
    """Populate DuckDB staging tables from PostGIS metadata + Iceberg Silver/Bronze/Quarantine."""
    catalog = get_iceberg_catalog(settings)
    def pinned(identifier):
        if identifier not in snapshots:
            raise ReleaseValidationError(f"Missing staging snapshot: {identifier}")
        return read_table_rows(catalog, identifier, snapshot_id=snapshots[identifier])

    silver_dests = pinned("silver.destinations")
    quarantine_rows = pinned("quarantine.poi_quarantine")
    telemetry_rows = pinned("bronze.stream_search_telemetry")
    affiliate_click_rows = pinned("bronze.stream_affiliate_clicks")

    admin_rows = pinned_admin_rows(db_conn, catalog, snapshots["bronze.raw_admin_units_vn"])
    mappings = pinned("silver.destination_source_mappings")
    source_rows = {}
    for mapping in mappings:
        name = mapping["source_name"]
        metadata = source_registry.get(name)
        if (not metadata or not metadata.get("tos_approved") or not metadata.get("is_active")
                or metadata.get("license_type") != mapping["license_type"]):
            raise ReleaseValidationError("Pinned Silver source approval metadata is required")
        row = {"source_name": name, "license_type": mapping["license_type"],
               "tos_approved": metadata["tos_approved"], "is_active": metadata["is_active"]}
        if name in source_rows and source_rows[name] != row:
            raise ReleaseValidationError("Conflicting pinned source license metadata")
        source_rows[name] = row
    source_rows = list(source_rows.values())
    admin_rows = [{key: row[key] for key in ("admin_unit_id", "unit_code", "name", "normalized_name",
        "level_type", "sub_type", "parent_code", "version", "legal_reference", "effective_from",
        "effective_to", "is_current")} for row in admin_rows]
    with db_conn.cursor() as cur:
        cur.execute(
            """
            SELECT dq.id::text, pr.layer, pr.records_in, pr.records_out, pr.records_quarantined,
                   dq.schema_drift_detected, dq.created_at
            FROM data_quality_runs dq
            JOIN pipeline_runs pr ON pr.id = dq.pipeline_run_id
            """
        )
        dq_rows = [
            {
                "run_id": r[0],
                "layer": {"INGEST": "BRONZE", "STREAMING": "BRONZE", "SILVER": "SILVER", "GOLD": "GOLD", "SERVING_SYNC": "GOLD"}[r[1]],
                "records_in": r[2],
                "records_passed": r[3],
                "records_quarantined": r[4],
                "schema_drift_detected": r[5],
                "executed_at": r[6],
            }
            for r in cur.fetchall()
        ]

        cur.execute("SELECT to_regclass('public.affiliate_partners'), to_regclass('public.guide_profiles')")
        reg_row = cur.fetchone()
        affiliate_partner_rows: list[dict[str, Any]] = []
        if reg_row and reg_row[0] is not None:
            cur.execute(
                """
                SELECT id::text, partner_name, service_group,
                       base_url || '?' || tracking_param_name || '={sub_id}' AS tracking_template,
                       default_net_commission_vnd, is_active
                FROM affiliate_partners
                """
            )
            affiliate_partner_rows = [
                {
                    "partner_id": r[0],
                    "partner_name": r[1],
                    "service_group": r[2],
                    "tracking_template": r[3],
                    "default_net_commission_vnd": r[4],
                    "is_active": r[5],
                }
                for r in cur.fetchall()
            ]

        guide_profile_rows: list[dict[str, Any]] = []
        if reg_row and reg_row[1] is not None:
            cur.execute(
                """
                SELECT user_id::text, is_verified_local_guide, commission_tier
                FROM guide_profiles
                """
            )
            guide_profile_rows = [
                {
                    "user_id": r[0],
                    "is_verified_local_guide": r[1],
                    "commission_tier": r[2],
                }
                for r in cur.fetchall()
            ]

    con = duckdb.connect(str(duckdb_path))
    try:
        def load_arrow_table(
            name: str,
            rows: list[dict[str, Any]],
            empty_sql: str,
            arrow_schema: pa.Schema | None = None,
        ) -> None:
            con.execute(f"DROP TABLE IF EXISTS {name}")
            if rows:
                arrow_tbl = pa.Table.from_pylist(rows, schema=arrow_schema) if arrow_schema else pa.Table.from_pylist(rows)
                con.register("tmp_tbl", arrow_tbl)
                con.execute(f"CREATE TABLE {name} AS SELECT * FROM tmp_tbl")
                con.unregister("tmp_tbl")
            else:
                con.execute(empty_sql)

        load_arrow_table(
            "stg_admin_units",
            admin_rows,
            "CREATE TABLE stg_admin_units (admin_unit_id VARCHAR, unit_code VARCHAR, name VARCHAR, normalized_name VARCHAR, level_type VARCHAR, sub_type VARCHAR, parent_code VARCHAR, version VARCHAR, legal_reference VARCHAR, effective_from DATE, effective_to DATE, is_current BOOLEAN)",
        )
        load_arrow_table(
            "stg_data_sources",
            source_rows,
            "CREATE TABLE stg_data_sources (source_name VARCHAR, license_type VARCHAR, tos_approved BOOLEAN, is_active BOOLEAN)",
        )
        load_arrow_table(
            "stg_silver_destinations",
            silver_dests,
            "CREATE TABLE stg_silver_destinations (destination_id VARCHAR, canonical_name VARCHAR, normalized_name VARCHAR, category VARCHAR, latitude DOUBLE, longitude DOUBLE, province_code VARCHAR, admin_unit_id VARCHAR, opening_hours_json VARCHAR, estimated_ticket_price_vnd BIGINT, verification_status VARCHAR, data_quality_score INTEGER, primary_source VARCHAR, primary_source_record_id VARCHAR, pipeline_run_id VARCHAR, updated_at TIMESTAMP, description VARCHAR)",
        )
        load_arrow_table(
            "stg_quarantine_poi",
            quarantine_rows,
            "CREATE TABLE stg_quarantine_poi (quarantine_id VARCHAR, pipeline_run_id VARCHAR, source_name VARCHAR, source_record_id VARCHAR, failure_stage VARCHAR, failure_reason VARCHAR, raw_payload_json VARCHAR, resolution_status VARCHAR, failed_at TIMESTAMP)",
        )
        load_arrow_table(
            "stg_dq_runs",
            dq_rows,
            "CREATE TABLE stg_dq_runs (run_id VARCHAR, layer VARCHAR, records_in INTEGER, records_passed INTEGER, records_quarantined INTEGER, schema_drift_detected BOOLEAN, executed_at TIMESTAMP)",
        )
        telemetry_schema = pa.schema(
            [
                pa.field("event_id", pa.string()),
                pa.field("event_time", pa.timestamp("us")),
                pa.field("schema_version", pa.string()),
                pa.field("query_normalized", pa.string()),
                pa.field("admin_unit_id", pa.string()),
                pa.field("category", pa.string()),
                pa.field("result_count", pa.int32()),
                pa.field("zero_result", pa.bool_()),
                pa.field("ingested_at", pa.timestamp("us")),
            ]
        )
        load_arrow_table(
            "stg_search_telemetry",
            telemetry_rows,
            "CREATE TABLE stg_search_telemetry (event_id VARCHAR, event_time TIMESTAMP, schema_version VARCHAR, query_normalized VARCHAR, admin_unit_id VARCHAR, category VARCHAR, result_count INTEGER, zero_result BOOLEAN, ingested_at TIMESTAMP)",
            arrow_schema=telemetry_schema,
        )
        partner_schema = pa.schema(
            [
                pa.field("partner_id", pa.string()),
                pa.field("partner_name", pa.string()),
                pa.field("service_group", pa.string()),
                pa.field("tracking_template", pa.string()),
                pa.field("default_net_commission_vnd", pa.int64()),
                pa.field("is_active", pa.bool_()),
            ]
        )
        load_arrow_table(
            "stg_affiliate_partners",
            affiliate_partner_rows,
            "CREATE TABLE stg_affiliate_partners (partner_id VARCHAR, partner_name VARCHAR, service_group VARCHAR, tracking_template VARCHAR, default_net_commission_vnd BIGINT, is_active BOOLEAN)",
            arrow_schema=partner_schema,
        )
        guide_schema = pa.schema(
            [
                pa.field("user_id", pa.string()),
                pa.field("is_verified_local_guide", pa.bool_()),
                pa.field("commission_tier", pa.string()),
            ]
        )
        load_arrow_table(
            "stg_guide_profiles",
            guide_profile_rows,
            "CREATE TABLE stg_guide_profiles (user_id VARCHAR, is_verified_local_guide BOOLEAN, commission_tier VARCHAR)",
            arrow_schema=guide_schema,
        )
        aff_click_schema = pa.schema(
            [
                pa.field("event_id", pa.string()),
                pa.field("event_time", pa.timestamp("us")),
                pa.field("schema_version", pa.string()),
                pa.field("click_id", pa.string()),
                pa.field("sub_id", pa.string()),
                pa.field("partner_id", pa.string()),
                pa.field("service_group", pa.string()),
                pa.field("destination_id", pa.string()),
                pa.field("admin_unit_id", pa.string()),
                pa.field("attribution_type", pa.string()),
                pa.field("creator_guide_id", pa.string()),
                pa.field("is_self_click", pa.bool_()),
                pa.field("session_hash", pa.string()),
                pa.field("estimated_commission_vnd", pa.int64()),
                pa.field("ingested_at", pa.timestamp("us")),
            ]
        )
        load_arrow_table(
            "stg_affiliate_clicks",
            affiliate_click_rows,
            "CREATE TABLE stg_affiliate_clicks (event_id VARCHAR, event_time TIMESTAMP, schema_version VARCHAR, click_id VARCHAR, sub_id VARCHAR, partner_id VARCHAR, service_group VARCHAR, destination_id VARCHAR, admin_unit_id VARCHAR, attribution_type VARCHAR, creator_guide_id VARCHAR, is_self_click BOOLEAN, session_hash VARCHAR, estimated_commission_vnd BIGINT, ingested_at TIMESTAMP)",
            arrow_schema=aff_click_schema,
        )
    finally:
        con.close()


@observed_pipeline("dag_dbt_gold_marts")
def run_dbt_gold_marts(
    db_conn: Any,
    settings: PipelineSettings,
    duckdb_path: Path | None = None,
    dbt_bin: str = "dbt",
    *,
    run_id: str | None = None,
    processing_date: date | str | None = None,
    source_snapshots: dict[str, int] | None = None,
    silver_snapshots: dict[str, int] | None = None,
    dq_evidence: dict | None = None,
    schema_evidence: dict | None = None,
    source_filter: dict | None = None,
) -> dict[str, Any]:
    """Build ten marts from pinned inputs; only verified outputs receive a release ID."""
    if not silver_snapshots or not dq_evidence or not schema_evidence:
        raise ReleaseValidationError("Approved Silver snapshot and DQ/schema evidence are required")
    if not set(SILVER_TABLES).issubset(silver_snapshots):
        raise ReleaseValidationError("All three Silver snapshots are required")
    for gate in (dq_evidence, schema_evidence):
        if gate.get("status") != "PASS" or not gate.get("artifact") or not gate.get("metrics"):
            raise ReleaseValidationError("DQ/schema checks did not pass")
    catalog = get_iceberg_catalog(settings)
    sources = dict(source_snapshots or {})
    if not set(SOURCE_TABLES).issubset(sources):
        raise ReleaseValidationError("All five exact source snapshots are required")
    for identifier, snapshot_id in sources.items():
        if type(snapshot_id) is not int or snapshot_id <= 0 or catalog.load_table(identifier).snapshot_by_id(snapshot_id) is None:
            raise ReleaseValidationError(f"Unknown exact source snapshot: {identifier}")
    if source_filter is None:
        source_filter = dq_evidence.get("source_filter")
    for gate in (dq_evidence, schema_evidence):
        if gate.get("source_filter") != source_filter:
            raise ReleaseValidationError("Source filter differs from the approved Silver evidence")
    for gate in (dq_evidence, schema_evidence):
        checked_sources = gate.get("source_snapshots", {})
        if (gate.get("silver_snapshots") != silver_snapshots
                or not {"bronze.raw_poi_events", "bronze.raw_admin_units_vn"}.issubset(checked_sources)
                or any(sources.get(name) != snapshot for name, snapshot in checked_sources.items())):
            raise ReleaseValidationError("Silver evidence belongs to different input snapshots")
    source_registry = dq_evidence.get("source_registry", {})
    if schema_evidence.get("source_registry") != source_registry:
        raise ReleaseValidationError("Source metadata differs between Silver gates")
    # Isolate both the warehouse and dbt artifacts for overlapping DAG runs.
    run_id = run_id or str(uuid.uuid4())
    processing_date = date.fromisoformat(str(processing_date)) if processing_date else date.today()
    workspace = Path("/tmp/tripmind-gold") / hashlib.sha256(run_id.encode()).hexdigest()
    workspace.mkdir(parents=True, exist_ok=True)
    target_db = duckdb_path or workspace / "warehouse.duckdb"
    materialize_dbt_staging(db_conn, settings, target_db, {**sources, **silver_snapshots}, source_registry)
    dbt_dir = settings.repo_root / "dbt"
    env = os.environ.copy()
    env["TRIPMIND_DUCKDB_PATH"] = str(target_db)
    env["DBT_PROFILES_DIR"] = str(dbt_dir)
    results = []
    for command in ("run", "test"):
        subprocess.run([dbt_bin, "--log-path", str(workspace / "logs"), command,
                        "--target-path", str(workspace / "target"),
                        "--vars", json.dumps({"processing_date": str(processing_date)})],
                       cwd=str(dbt_dir), env=env, check=True)
        artifact = workspace / "target" / "run_results.json"
        parsed = json.loads(artifact.read_text())
        if not parsed["results"] or any(result["status"] not in ("success", "pass") for result in parsed["results"]):
            raise ReleaseValidationError("dbt did not produce successful run/test evidence")
        results.extend(parsed["results"])
        (workspace / f"{command}_results.json").write_text(json.dumps(parsed))
    from pipelines.tripmind_de.gold_serving_sync import active_release_id, check_volume_anomaly, validate_lineage, VolumeAnomalyError
    incoming = read_table_rows(catalog, "silver.destinations", snapshot_id=silver_snapshots["silver.destinations"])
    with db_conn.cursor() as cur:
        cur.execute("SELECT source_name,id::text FROM data_sources")
        source_ids = dict(cur.fetchall())
    mappings = read_table_rows(catalog, "silver.destination_source_mappings",
                               snapshot_id=silver_snapshots["silver.destination_source_mappings"])
    validate_lineage(catalog, {"source_snapshots":sources,"silver_snapshots":silver_snapshots,"gold_snapshots":{}},
                     incoming,mappings,source_ids)
    anomalies = check_volume_anomaly(db_conn, incoming, settings.volume_anomaly_drop_threshold)
    if anomalies:
        raise VolumeAnomalyError(f"Volume anomaly detected before Gold approval: {anomalies}")
    # Only complete approved releases can supply history; partial table-head writes cannot.
    try:
        history_release = load_release(catalog, active_release_id(db_conn))
    except ReleaseValidationError as exc:
        if str(exc) != "No approved release has been published":
            raise
        manifests = read_table_rows(catalog, "gold.release_manifests")
        latest = max(manifests, key=lambda row: row["created_at"], default=None)
        history_release = load_release(catalog, latest["release_id"]) if latest else None
    con = duckdb.connect(str(target_db), read_only=True)
    counts = {}
    gold_snapshots = {}
    try:
        for identifier in GOLD_TABLES:
            result = con.execute(f"SELECT * FROM gold_{identifier.split('.')[1]}")
            names = [column[0] for column in result.description]
            rows = [dict(zip(names, row, strict=True)) for row in result.fetchall()]
            counts[identifier] = len(rows)
            previous = read_release_table(catalog, history_release, identifier) if history_release else []
            table = catalog.load_table(identifier)
            merged = merge_history(identifier, previous, rows, processing_date=processing_date)
            table.overwrite(pa.Table.from_pylist(merged, schema=table.schema().as_arrow()))
            gold_snapshots[identifier] = table.current_snapshot().snapshot_id
    finally:
        con.close()
    evidence = dict(dq=dq_evidence, schema=schema_evidence,
                    dbt=dict(status="PASS", run_id=run_id, artifact=str(workspace / "test_results.json"),
                             metrics={"models": len(GOLD_TABLES), "checks": len(results)}),
                    volume=dict(status="PASS", run_id=run_id, artifact=f"volume-check:{run_id}",
                                metrics={"incoming": len(incoming), "anomalies": 0,
                                         "drop_threshold": settings.volume_anomaly_drop_threshold}))
    for gate in ('dbt', 'volume'):
        evidence[gate]['silver_snapshots'] = dict(silver_snapshots)
        evidence[gate]['source_filter'] = source_filter
    evidence['dbt']['source_snapshots'] = dict(sources)
    evidence['dbt']['gold_snapshots'] = dict(gold_snapshots)
    release = build_release(catalog, run_id=run_id, processing_date=processing_date,
                            source_snapshots=sources, silver_snapshots=silver_snapshots,
                            gold_snapshots=gold_snapshots, evidence=evidence, source_filter=source_filter)
    return {**release, "dbt_status": "PASSED", "gold_destinations_count": counts["gold.dim_destination"],
            "gold_provinces_coverage_count": counts["gold.fct_provincial_coverage"],
            "gold_snapshot_id": str(release["gold_snapshots"]["gold.dim_destination"])}


def refresh_gold_analytics(db_conn: Any, settings: PipelineSettings, *, base_release_id: str | None = None,
                           run_id: str | None = None, processing_date: date | str | None = None,
                           dbt_bin: str = "dbt") -> dict[str, Any]:
    """Refresh event marts using the currently published, previously approved Silver inputs."""
    from pipelines.tripmind_de.gold_serving_sync import active_release_id
    catalog = get_iceberg_catalog(settings)
    release = load_release(catalog, base_release_id or active_release_id(db_conn))
    sources = dict(release["source_snapshots"])
    sources.update(pin_snapshots(catalog, ("bronze.stream_search_telemetry", "bronze.stream_affiliate_clicks",
                                           "quarantine.poi_quarantine")))
    return run_dbt_gold_marts(db_conn, settings, dbt_bin=dbt_bin, run_id=run_id,
                             processing_date=processing_date, source_snapshots=sources,
                             silver_snapshots=release["silver_snapshots"], dq_evidence=release["evidence"]["dq"],
                             schema_evidence=release["evidence"]["schema"], source_filter=release.get("source_filter"))
