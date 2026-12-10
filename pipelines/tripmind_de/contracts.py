"""Data Contract loader, ToS license gate (BRL-ING-001), and Schema Evolution gate (BRL-TRN-002)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from pipelines.tripmind_de.settings import PipelineSettings


class LicenseGateError(RuntimeError):
    """Raised when attempting to ingest from a source with tos_approved != True."""


class BreakingSchemaError(RuntimeError):
    """Raised when incoming Silver batch violates contract schema compatibility."""


def load_source_contracts(settings: PipelineSettings) -> dict[str, dict[str, Any]]:
    """Load all source contracts keyed by source.name."""
    contracts_dir = settings.repo_root / "contracts" / "sources"
    result: dict[str, dict[str, Any]] = {}
    for path in sorted(contracts_dir.glob("*.yaml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        source_name = data["source"]["name"]
        result[source_name] = data
    return result


def load_silver_contract(settings: PipelineSettings) -> dict[str, Any]:
    path = settings.repo_root / "contracts" / "silver" / "silver_destination.contract.yaml"
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def enforce_tos_gate(db_conn: Any, source_name: str) -> dict[str, Any]:
    """Verify source exists in data_sources and has tos_approved=TRUE & is_active=TRUE."""
    with db_conn.cursor() as cur:
        cur.execute(
            """
            SELECT id::text, source_name, license_type, tos_approved, is_active, rate_limit_rpm
            FROM data_sources
            WHERE source_name = %s
            """,
            (source_name,),
        )
        row = cur.fetchone()

    if not row or not row[3] or not row[4]:
        with db_conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO audit_logs (action, resource_type, resource_id, metadata_json)
                VALUES ('INGESTION_BLOCKED_TOS', 'data_source', %s, %s::jsonb)
                """,
                (source_name, '{"reason": "tos_approved is false or source inactive"}'),
            )
            db_conn.commit()
        raise LicenseGateError(f"Source '{source_name}' failed ToS/license gate (BRL-ING-001).")

    return {
        "id": row[0],
        "source_name": row[1],
        "license_type": row[2],
        "tos_approved": bool(row[3]),
        "is_active": bool(row[4]),
        "rate_limit_rpm": int(row[5]),
    }


def validate_bronze_schema_compatibility(rows: list[dict[str, Any]]) -> None:
    """Detect breaking schema drift (missing required columns or incompatible coord types)."""
    required_cols = {"ingestion_id", "pipeline_run_id", "source_name", "source_record_id", "province_code", "raw_payload_json", "collected_at", "payload_checksum"}
    if not rows:
        return
    for idx, row in enumerate(rows):
        missing = required_cols - set(row.keys())
        if missing:
            raise BreakingSchemaError(
                f"Breaking schema drift at row {idx}: missing required columns {sorted(missing)}"
            )
        lat = row.get("latitude")
        lng = row.get("longitude")
        if lat is not None and not isinstance(lat, (int, float)):
            raise BreakingSchemaError(f"Breaking schema drift at row {idx}: latitude must be numeric, got {type(lat).__name__}")
        if lng is not None and not isinstance(lng, (int, float)):
            raise BreakingSchemaError(f"Breaking schema drift at row {idx}: longitude must be numeric, got {type(lng).__name__}")
