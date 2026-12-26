"""Sprint 1 Verification Script (CROSS-01 .. CROSS-04).

Validates YAML Data Contracts, OpenAPI 3.0.3 contract, Kafka JSON Schemas
(including positive and negative sample payloads), and SQL Star Schema DDLs.
"""

from __future__ import annotations

import json
import argparse
import sqlite3
from pathlib import Path

import jsonschema
import yaml

ROOT = Path(__file__).resolve().parent.parent


def validate_data_contracts() -> int:
    """Validate all YAML Data Contracts under contracts/."""
    files = sorted(ROOT.glob("contracts/**/*.yaml"))
    assert len(files) == 6, f"Expected 6 contracts, found {len(files)}"
    for path in files:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        for key in ("contract_version", "id", "domain", "status", "storage"):
            assert key in data, f"Missing '{key}' in {path}"
        if "source" in data:
            manual_only = data["status"] in {"manual_qa_only", "disabled"} and data["source"].get("ingestion_mode") in {
                "manual_qa_only", "disabled",
            }
            assert data["source"].get("tos_approved") is True or manual_only, (
                f"Source contract {path} must have tos_approved=true"
            )
    return len(files)


def validate_openapi() -> int:
    """Reject contract drift against the mounted FastAPI application."""
    from scripts.openapi_contract import build_openapi_contract, normalized_operations

    spec_path = ROOT / "specs/openapi/gold-data-api.v1.yaml"
    spec = yaml.safe_load(spec_path.read_text(encoding="utf-8"))
    assert spec["openapi"] == "3.0.3"
    runtime = build_openapi_contract()
    expected = normalized_operations(runtime)
    stored = normalized_operations(spec)
    assert stored.keys() == expected.keys(), (
        f"OpenAPI drift: missing operations {sorted(expected.keys() - stored.keys())}, "
        f"extra operations {sorted(stored.keys() - expected.keys())}"
    )
    for (path, method), operation in expected.items():
        changed = [field for field, value in operation.items() if stored[path, method][field] != value]
        assert not changed, f"OpenAPI drift: {method.upper()} {path}: {', '.join(changed)}"
    assert spec["components"] == runtime["components"], "OpenAPI drift: component schemas, security or problem responses"
    return len(spec["paths"])


def validate_kafka_schemas() -> int:
    """Validate Kafka JSON Schemas and test valid/invalid payloads."""
    schema_dir = ROOT / "specs/kafka"
    files = sorted(schema_dir.glob("*.schema.json"))
    required_files = {
        "poi_feedback_events.schema.json",
        "search_telemetry_events.schema.json",
        "pipeline_trigger_events.schema.json",
        "dlq_events.schema.json",
    }
    missing_files = required_files - {path.name for path in files}
    assert not missing_files, f"Missing Sprint 1 Kafka schemas: {sorted(missing_files)}"

    validators: dict[str, jsonschema.Draft202012Validator] = {}
    for path in files:
        schema = json.loads(path.read_text(encoding="utf-8"))
        jsonschema.Draft202012Validator.check_schema(schema)
        assert schema["title"] not in validators, f"Duplicate Kafka schema title: {schema['title']}"
        validators[schema["title"]] = jsonschema.Draft202012Validator(schema)

    valid_samples = {
        "poi_feedback_events": {
            "event_id": "11111111-1111-4111-8111-111111111111",
            "event_time": "2026-12-10T09:00:00Z",
            "schema_version": "1.0.0",
            "destination_id": "22222222-2222-4222-8222-222222222222",
            "issue_type": "WRONG_HOURS",
            "suggested_fields": {"opening_hours": "07:00-21:00"},
            "note_redacted": "Cập nhật giờ mở cửa mùa đông",
        },
        "search_telemetry_events": {
            "event_id": "33333333-3333-4333-8333-333333333333",
            "event_time": "2026-12-10T09:01:00Z",
            "schema_version": "1.0.0",
            "query_normalized": "hoi an",
            "admin_unit_id": "44444444-4444-4444-8444-444444444444",
            "category": "CULTURE",
            "result_count": 12,
            "zero_result": False,
        },
        "pipeline_trigger_events": {
            "event_id": "55555555-5555-4555-8555-555555555555",
            "event_time": "2026-12-10T09:02:00Z",
            "schema_version": "1.0.0",
            "source_name": "OSM_OVERPASS_GEOFABRIK",
            "province_code": "48",
            "trigger_reason": "FEEDBACK_THRESHOLD",
        },
        "dlq_events": {
            "event_id": "66666666-6666-4666-8666-666666666666",
            "original_topic": "poi_feedback_events",
            "failed_at": "2026-12-10T09:03:00Z",
            "retry_count": 3,
            "error_reason": "Schema validation failed",
            "raw_payload": "{\"broken\": true}",
        },
    }

    for topic, payload in valid_samples.items():
        validators[topic].validate(payload)

    # Negative check: reject unexpected PII field due to additionalProperties=false
    bad_payload = dict(valid_samples["search_telemetry_events"], user_email="leak@example.com")
    try:
        validators["search_telemetry_events"].validate(bad_payload)
        raise AssertionError("Expected rejection of extra PII field user_email")
    except jsonschema.ValidationError:
        pass

    return len(files)


def validate_sql_ddls() -> int:
    """Validate SQL files and execute Star Schema DDL in SQLite memory DB."""
    sql_files = sorted(ROOT.glob("sql/**/*.sql"))
    required_files = {
        ROOT / "sql/iceberg/01_lakehouse_namespaces_and_tables.sql",
        ROOT / "sql/dbt_gold/02_gold_star_schema.sql",
        ROOT / "sql/postgis/03_operational_postgis_schema.sql",
    }
    missing_files = required_files - set(sql_files)
    assert not missing_files, f"Missing Sprint 1 SQL files: {sorted(str(path) for path in missing_files)}"
    for path in sql_files:
        text = path.read_text(encoding="utf-8")
        assert text.count("(") == text.count(")"), f"Unbalanced parentheses in {path}"

    star_sql = (ROOT / "sql/dbt_gold/02_gold_star_schema.sql").read_text(encoding="utf-8")
    conn = sqlite3.connect(":memory:")
    conn.executescript(star_sql)
    tables = [
        r[0]
        for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
        ).fetchall()
    ]
    assert len(tables) == 8, f"Expected 8 Star Schema tables, got {tables}"
    conn.close()
    return len(tables)


def main() -> None:
    import sys

    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refresh-openapi", action="store_true", help="Regenerate the v1 contract from the mounted API.")
    if parser.parse_args().refresh_openapi:
        from scripts.openapi_contract import build_openapi_contract

        output = ROOT / "specs/openapi/gold-data-api.v1.yaml"
        output.write_text("# Generated by scripts/validate_sprint1.py --refresh-openapi\n"
                          + yaml.safe_dump(build_openapi_contract(), sort_keys=False, allow_unicode=True), encoding="utf-8")
    n_contracts = validate_data_contracts()
    n_paths = validate_openapi()
    n_kafka = validate_kafka_schemas()
    n_star = validate_sql_ddls()
    print(
        f"SPRINT 1 VALIDATION PASSED: "
        f"{n_contracts} data contracts, "
        f"{n_paths} OpenAPI paths, "
        f"{n_kafka} Kafka schemas, "
        f"{n_star} Star Schema tables verified."
    )


if __name__ == "__main__":
    main()
