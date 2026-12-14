"""Data Contract loader, ToS license gate (BRL-ING-001), and Schema Evolution gate (BRL-TRN-002)."""

from __future__ import annotations

import json
import math
import uuid
from datetime import datetime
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


def _compatible(value: Any, kind: str) -> bool:
    if kind == 'uuid':
        try:
            return isinstance(value, str) and str(uuid.UUID(value)) == value.lower()
        except ValueError:
            return False
    if kind == 'timestamp':
        return isinstance(value, datetime)
    if kind == 'string':
        return isinstance(value, str)
    if kind == 'double':
        return type(value) in (int, float) and math.isfinite(value)
    if kind in {'integer', 'bigint'}:
        bits = 31 if kind == 'integer' else 63
        return type(value) is int and -(2**bits) <= value < 2**bits
    raise BreakingSchemaError(f'Unsupported contract type: {kind}')


def validate_bronze_schema_compatibility(rows: list[dict[str, Any]]) -> None:
    """Check all Bronze fields before parsing, ordering, coercion or publication."""
    required = {
        'ingestion_id': 'uuid', 'pipeline_run_id': 'uuid', 'source_name': 'string',
        'source_record_id': 'string', 'province_code': 'string', 'raw_payload_json': 'string',
        'collected_at': 'timestamp', 'payload_checksum': 'string',
    }
    optional = {'raw_name': 'string', 'latitude': 'double', 'longitude': 'double', 'source_updated_at': 'timestamp'}
    for index, row in enumerate(rows):
        for name, kind in {**required, **optional}.items():
            if name in required and (name not in row or row[name] is None):
                raise BreakingSchemaError(f'Breaking schema drift at row {index}: missing required {name}')
            if row.get(name) is not None and not _compatible(row[name], kind):
                raise BreakingSchemaError(f'Breaking schema drift at row {index}: {name} must be {kind}')
        try:
            payload = json.loads(row['raw_payload_json'])
        except (TypeError, ValueError):
            raise BreakingSchemaError(f'Breaking schema drift at row {index}: invalid payload JSON') from None
        if not isinstance(payload, dict):
            raise BreakingSchemaError(f'Breaking schema drift at row {index}: payload must be object')


def validate_silver_schema(rows: list[dict[str, Any]], contract: dict[str, Any]) -> None:
    """Enforce every declared field, type, nullability, enum and range constraint."""
    for index, row in enumerate(rows):
        for column in contract['schema']['columns']:
            name = column['name']
            if name not in row:
                raise BreakingSchemaError(f'Silver row {index}: missing column {name}')
            value = row[name]
            if value is None:
                if not column.get('nullable', False):
                    raise BreakingSchemaError(f'Silver row {index}: {name} is required')
                continue
            if not _compatible(value, column['type']):
                raise BreakingSchemaError(f"Silver row {index}: {name} must be {column['type']}")
            if 'enum' in column and value not in column['enum']:
                raise BreakingSchemaError(f'Silver row {index}: {name} outside allowed values')
            if 'range' in column and not column['range'][0] <= value <= column['range'][1]:
                raise BreakingSchemaError(f'Silver row {index}: {name} outside allowed range')
        if row.get('opening_hours_json') is not None:
            try:
                json.loads(row['opening_hours_json'])
            except ValueError:
                raise BreakingSchemaError(f'Silver row {index}: invalid hours JSON') from None
        if row.get('estimated_ticket_price_vnd') is not None and row['estimated_ticket_price_vnd'] < 0:
            raise BreakingSchemaError(f'Silver row {index}: negative ticket price')
    keys = contract['schema']['primary_key']
    identities = [tuple(row[key] for key in keys) for row in rows]
    if len(identities) != len(set(identities)):
        raise BreakingSchemaError('Duplicate Silver primary key')


def run_silver_expectations(rows: list[dict[str, Any]], contract: dict[str, Any]) -> dict[str, Any]:
    """Execute the versioned contract's real GX suite; never substitute a PASS."""
    import great_expectations as gx
    import pandas as pd

    from great_expectations.data_context.types.base import DataContextConfig, InMemoryStoreBackendDefaults
    context = gx.get_context(mode='ephemeral', project_config=DataContextConfig(
        analytics_enabled=False, store_backend_defaults=InMemoryStoreBackendDefaults()))
    data = context.data_sources.add_pandas(name='silver_contract')
    batch = data.add_dataframe_asset(name='candidate').add_batch_definition_whole_dataframe(name='all')
    suite = gx.ExpectationSuite(name='silver_destination_contract')
    for rule in contract['great_expectations_gate']['rules']:
        kind, parameters = rule.split(':', 1)
        parameters = parameters.strip()
        if kind == 'expect_column_values_to_not_be_null':
            for column in parameters.split(','):
                suite.add_expectation(gx.expectations.ExpectColumnValuesToNotBeNull(column=column.strip()))
        elif kind == 'expect_column_values_to_be_between':
            column, limits = parameters.split(' ', 1)
            lower, upper = json.loads(limits)
            suite.add_expectation(gx.expectations.ExpectColumnValuesToBeBetween(column=column, min_value=lower, max_value=upper))
        elif kind == 'expect_column_values_to_be_in_set':
            column, values = parameters.split(' ', 1)
            suite.add_expectation(gx.expectations.ExpectColumnValuesToBeInSet(column=column, value_set=yaml.safe_load(values)))
        else:
            raise BreakingSchemaError(f'Unsupported GE contract rule {kind}')
    suite = context.suites.add(suite)
    validation = context.validation_definitions.add(gx.ValidationDefinition(name='silver_gate', data=batch, suite=suite))
    frame = pd.DataFrame(rows, columns=[c['name'] for c in contract['schema']['columns']])
    return validation.run(batch_parameters={'dataframe': frame}).to_json_dict()


def validate_silver_table_schema(table: Any, contract: dict[str, Any]) -> None:
    """Reject incompatible persisted Iceberg layouts before any candidate data commit."""
    types = {'uuid': 'string', 'string': 'string', 'double': 'double', 'integer': 'int',
             'bigint': 'long', 'timestamp': 'timestamp'}
    fields = {field.name: field for field in table.schema().fields}
    for column in contract['schema']['columns']:
        field = fields.get(column['name'])
        if field is None or str(field.field_type) != types[column['type']]:
            raise BreakingSchemaError(f"Incompatible Iceberg schema column {column['name']}")
        if not column.get('nullable', False) and not field.required:
            raise BreakingSchemaError(f"Required Iceberg column became nullable: {column['name']}")
