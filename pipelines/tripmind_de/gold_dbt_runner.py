"""Prepare DuckDB staging from Iceberg + PostGIS and execute dbt Gold Marts (FR-TRN-003)."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Any

import duckdb
import pyarrow as pa

from pipelines.tripmind_de.lakehouse import (
    get_iceberg_catalog,
    overwrite_table_rows,
    read_table_rows,
)
from pipelines.tripmind_de.settings import PipelineSettings


def materialize_dbt_staging(
    db_conn: Any,
    settings: PipelineSettings,
    duckdb_path: Path,
) -> None:
    """Populate DuckDB staging tables from PostGIS metadata + Iceberg Silver/Bronze/Quarantine."""
    catalog = get_iceberg_catalog(settings)
    silver_dests = read_table_rows(catalog, "silver.destinations")
    quarantine_rows = read_table_rows(catalog, "quarantine.poi_quarantine")
    telemetry_rows = read_table_rows(catalog, "bronze.stream_search_telemetry")

    with db_conn.cursor() as cur:
        cur.execute(
            """
            SELECT au.id::text, au.unit_code, au.name, au.normalized_name, au.level_type, au.sub_type,
                   p.unit_code AS parent_code, au.version, au.legal_reference,
                   au.effective_from, au.effective_to, au.is_current
            FROM administrative_units au
            LEFT JOIN administrative_units p ON p.id = au.parent_id
            """
        )
        admin_rows = [
            {
                "admin_unit_id": r[0],
                "unit_code": r[1],
                "name": r[2],
                "normalized_name": r[3],
                "level_type": r[4],
                "sub_type": r[5],
                "parent_code": r[6],
                "version": r[7],
                "legal_reference": r[8],
                "effective_from": r[9],
                "effective_to": r[10],
                "is_current": r[11],
            }
            for r in cur.fetchall()
        ]
        cur.execute("SELECT source_name, license_type, tos_approved, is_active FROM data_sources")
        source_rows = [
            {"source_name": r[0], "license_type": r[1], "tos_approved": r[2], "is_active": r[3]}
            for r in cur.fetchall()
        ]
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
                "layer": "SILVER" if r[1] == "SILVER" else "GOLD",
                "records_in": r[2],
                "records_passed": r[3],
                "records_quarantined": r[4],
                "schema_drift_detected": r[5],
                "executed_at": r[6],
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
            "CREATE TABLE stg_silver_destinations (destination_id VARCHAR, canonical_name VARCHAR, normalized_name VARCHAR, category VARCHAR, latitude DOUBLE, longitude DOUBLE, province_code VARCHAR, admin_unit_id VARCHAR, opening_hours_json VARCHAR, estimated_ticket_price_vnd BIGINT, verification_status VARCHAR, data_quality_score INTEGER, primary_source VARCHAR, primary_source_record_id VARCHAR, pipeline_run_id VARCHAR, updated_at TIMESTAMP)",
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
    finally:
        con.close()


def run_dbt_gold_marts(
    db_conn: Any,
    settings: PipelineSettings,
    duckdb_path: Path | None = None,
    dbt_bin: str = "dbt",
) -> dict[str, Any]:
    """Run dbt run && dbt test, then snapshot Gold outputs into Iceberg gold.* tables."""
    target_db = duckdb_path or Path("/tmp/tripmind_warehouse.duckdb")
    target_db.unlink(missing_ok=True)
    materialize_dbt_staging(db_conn, settings, target_db)

    dbt_dir = settings.repo_root / "dbt"
    env = os.environ.copy()
    env["TRIPMIND_DUCKDB_PATH"] = str(target_db)
    env["DBT_PROFILES_DIR"] = str(dbt_dir)

    subprocess.run([dbt_bin, "run"], cwd=str(dbt_dir), env=env, check=True)
    subprocess.run([dbt_bin, "test"], cwd=str(dbt_dir), env=env, check=True)

    con = duckdb.connect(str(target_db), read_only=True)
    try:
        dim_dest_rows = [
            {
                "destination_sk": r[0],
                "destination_id": r[1],
                "canonical_name": r[2],
                "category": r[3],
                "province_code": r[4],
                "data_quality_score": r[5],
                "verification_status": r[6],
                "is_stale": r[7],
                "updated_at": r[8],
            }
            for r in con.execute(
                """
                SELECT destination_sk, destination_id, canonical_name, category,
                       province_code, data_quality_score, verification_status, is_stale, updated_at
                FROM gold_dim_destination
                """
            ).fetchall()
        ]
        cov_rows = [
            {
                "date_key": r[0],
                "province_unit_sk": r[1],
                "province_code": r[2],
                "province_name": r[3],
                "total_pois": r[4],
                "avg_dq_score": r[5],
                "quarantine_count": r[6],
            }
            for r in con.execute(
                """
                SELECT date_key, province_unit_sk, province_code, province_name,
                       total_pois, avg_dq_score, quarantine_count
                FROM gold_fct_provincial_coverage
                """
            ).fetchall()
        ]
    finally:
        con.close()

    catalog = get_iceberg_catalog(settings)
    overwrite_table_rows(catalog, "gold.dim_destination", dim_dest_rows)
    overwrite_table_rows(catalog, "gold.fct_provincial_coverage", cov_rows)

    gold_table = catalog.load_table("gold.dim_destination")
    current_snap = gold_table.current_snapshot()
    return {
        "dbt_status": "PASSED",
        "gold_destinations_count": len(dim_dest_rows),
        "gold_provinces_coverage_count": len(cov_rows),
        "gold_snapshot_id": str(current_snap.snapshot_id) if current_snap else "none",
    }
