"""Apache Iceberg Lakehouse manager using PyIceberg REST Catalog + MinIO S3."""

from __future__ import annotations

import os
from typing import Any

import boto3
import pyarrow as pa
from botocore.exceptions import ClientError
from pyiceberg.catalog.rest import RestCatalog
from pyiceberg.exceptions import NamespaceAlreadyExistsError, TableAlreadyExistsError
from pyiceberg.partitioning import PartitionField, PartitionSpec
from pyiceberg.schema import Schema
from pyiceberg.transforms import DayTransform, IdentityTransform
from pyiceberg.types import (
    BooleanType,
    DateType,
    DoubleType,
    IntegerType,
    ListType,
    LongType,
    NestedField,
    StringType,
    TimestampType,
)

from pipelines.tripmind_de.settings import PipelineSettings

NAMESPACES = ("bronze", "silver", "quarantine", "gold")


TABLE_DEFINITIONS: dict[str, tuple[Schema, PartitionSpec]] = {
    "bronze.raw_poi_events": (
        Schema(
            NestedField(1, "ingestion_id", StringType(), required=True),
            NestedField(2, "pipeline_run_id", StringType(), required=True),
            NestedField(3, "source_name", StringType(), required=True),
            NestedField(4, "source_record_id", StringType(), required=True),
            NestedField(5, "province_code", StringType(), required=True),
            NestedField(6, "raw_name", StringType(), required=False),
            NestedField(7, "latitude", DoubleType(), required=False),
            NestedField(8, "longitude", DoubleType(), required=False),
            NestedField(9, "raw_payload_json", StringType(), required=True),
            NestedField(10, "source_updated_at", TimestampType(), required=False),
            NestedField(11, "collected_at", TimestampType(), required=True),
            NestedField(12, "payload_checksum", StringType(), required=True),
        ),
        PartitionSpec(
            PartitionField(3, 1000, IdentityTransform(), "source_name"),
            PartitionField(5, 1001, IdentityTransform(), "province_code"),
            PartitionField(11, 1002, DayTransform(), "collected_at_day"),
        ),
    ),
    "bronze.raw_admin_units_vn": (
        Schema(
            NestedField(1, "unit_code", StringType(), required=True),
            NestedField(2, "name", StringType(), required=True),
            NestedField(3, "level_type", StringType(), required=True),
            NestedField(4, "sub_type", StringType(), required=True),
            NestedField(5, "parent_code", StringType(), required=False),
            NestedField(6, "geometry_geojson", StringType(), required=False),
            NestedField(7, "effective_from", DateType(), required=True),
            NestedField(8, "legacy_aliases", ListType(9, StringType(), element_required=False), required=False),
            NestedField(10, "version", StringType(), required=True),
            NestedField(11, "collected_at", TimestampType(), required=True),
            NestedField(12, "dataset_checksum", StringType(), required=False),
        ),
        PartitionSpec(
            PartitionField(10, 1000, IdentityTransform(), "version"),
            PartitionField(3, 1001, IdentityTransform(), "level_type"),
        ),
    ),
    "bronze.stream_poi_feedback": (
        Schema(
            NestedField(1, "event_id", StringType(), required=True),
            NestedField(2, "event_time", TimestampType(), required=True),
            NestedField(3, "schema_version", StringType(), required=True),
            NestedField(4, "destination_id", StringType(), required=True),
            NestedField(5, "issue_type", StringType(), required=True),
            NestedField(6, "suggested_fields", StringType(), required=False),
            NestedField(7, "note_redacted", StringType(), required=False),
            NestedField(8, "ingested_at", TimestampType(), required=True),
        ),
        PartitionSpec(PartitionField(2, 1000, DayTransform(), "event_day")),
    ),
    "bronze.stream_search_telemetry": (
        Schema(
            NestedField(1, "event_id", StringType(), required=True),
            NestedField(2, "event_time", TimestampType(), required=True),
            NestedField(3, "schema_version", StringType(), required=True),
            NestedField(4, "query_normalized", StringType(), required=False),
            NestedField(5, "admin_unit_id", StringType(), required=False),
            NestedField(6, "category", StringType(), required=False),
            NestedField(7, "result_count", IntegerType(), required=True),
            NestedField(8, "zero_result", BooleanType(), required=True),
            NestedField(9, "ingested_at", TimestampType(), required=True),
        ),
        PartitionSpec(PartitionField(2, 1000, DayTransform(), "event_day")),
    ),
    "bronze.stream_affiliate_clicks": (
        Schema(
            NestedField(1, "event_id", StringType(), required=True),
            NestedField(2, "event_time", TimestampType(), required=True),
            NestedField(3, "schema_version", StringType(), required=True),
            NestedField(4, "click_id", StringType(), required=True),
            NestedField(5, "sub_id", StringType(), required=True),
            NestedField(6, "partner_id", StringType(), required=True),
            NestedField(7, "service_group", StringType(), required=True),
            NestedField(8, "destination_id", StringType(), required=False),
            NestedField(9, "admin_unit_id", StringType(), required=False),
            NestedField(10, "attribution_type", StringType(), required=True),
            NestedField(11, "creator_guide_id", StringType(), required=False),
            NestedField(12, "is_self_click", BooleanType(), required=True),
            NestedField(13, "session_hash", StringType(), required=False),
            NestedField(14, "estimated_commission_vnd", LongType(), required=False),
            NestedField(15, "ingested_at", TimestampType(), required=True),
        ),
        PartitionSpec(PartitionField(2, 1000, DayTransform(), "event_day")),
    ),
    "bronze.stream_pipeline_triggers": (
        Schema(
            NestedField(1, "event_id", StringType(), required=True),
            NestedField(2, "event_time", TimestampType(), required=True),
            NestedField(3, "schema_version", StringType(), required=True),
            NestedField(4, "source_name", StringType(), required=True),
            NestedField(5, "province_code", StringType(), required=False),
            NestedField(6, "trigger_reason", StringType(), required=True),
            NestedField(7, "ingested_at", TimestampType(), required=True),
            NestedField(8, "source_snapshot_id", LongType(), required=False),
            NestedField(9, "start_date", StringType(), required=False),
            NestedField(10, "end_date", StringType(), required=False),
        ),
        PartitionSpec(PartitionField(2, 1000, DayTransform(), "event_day")),
    ),
    "silver.destinations": (
        Schema(
            NestedField(1, "destination_id", StringType(), required=True),
            NestedField(2, "canonical_name", StringType(), required=True),
            NestedField(3, "normalized_name", StringType(), required=True),
            NestedField(4, "category", StringType(), required=True),
            NestedField(5, "latitude", DoubleType(), required=True),
            NestedField(6, "longitude", DoubleType(), required=True),
            NestedField(7, "province_code", StringType(), required=True),
            NestedField(8, "admin_unit_id", StringType(), required=True),
            NestedField(9, "opening_hours_json", StringType(), required=False),
            NestedField(10, "estimated_ticket_price_vnd", LongType(), required=False),
            NestedField(11, "verification_status", StringType(), required=True),
            NestedField(12, "data_quality_score", IntegerType(), required=True),
            NestedField(13, "primary_source", StringType(), required=True),
            NestedField(14, "primary_source_record_id", StringType(), required=True),
            NestedField(15, "pipeline_run_id", StringType(), required=True),
            NestedField(16, "updated_at", TimestampType(), required=True),
            NestedField(17, "description", StringType(), required=False),
        ),
        PartitionSpec(PartitionField(7, 1000, IdentityTransform(), "province_code")),
    ),
    "silver.destination_aliases": (
        Schema(
            NestedField(1, "alias_id", StringType(), required=True),
            NestedField(2, "destination_id", StringType(), required=True),
            NestedField(3, "province_code", StringType(), required=True),
            NestedField(4, "alias_name", StringType(), required=True),
            NestedField(5, "normalized_alias", StringType(), required=True),
            NestedField(6, "source_name", StringType(), required=True),
        ),
        PartitionSpec(PartitionField(3, 1000, IdentityTransform(), "province_code")),
    ),
    "silver.destination_source_mappings": (
        Schema(
            NestedField(1, "mapping_id", StringType(), required=True),
            NestedField(2, "destination_id", StringType(), required=True),
            NestedField(3, "source_name", StringType(), required=True),
            NestedField(4, "source_record_id", StringType(), required=True),
            NestedField(5, "license_type", StringType(), required=True),
            NestedField(6, "bronze_object_uri", StringType(), required=True),
            NestedField(7, "collected_at", TimestampType(), required=True),
            NestedField(8, "pipeline_run_id", StringType(), required=True),
            NestedField(9, "ingestion_id", StringType(), required=False),
            NestedField(10, "payload_checksum", StringType(), required=False),
        ),
        PartitionSpec(PartitionField(3, 1000, IdentityTransform(), "source_name")),
    ),
    "quarantine.poi_quarantine": (
        Schema(
            NestedField(1, "quarantine_id", StringType(), required=True),
            NestedField(2, "pipeline_run_id", StringType(), required=True),
            NestedField(3, "source_name", StringType(), required=True),
            NestedField(4, "source_record_id", StringType(), required=False),
            NestedField(5, "failure_stage", StringType(), required=True),
            NestedField(6, "failure_reason", StringType(), required=True),
            NestedField(7, "raw_payload_json", StringType(), required=True),
            NestedField(8, "resolution_status", StringType(), required=True),
            NestedField(9, "failed_at", TimestampType(), required=True),
        ),
        PartitionSpec(
            PartitionField(3, 1000, IdentityTransform(), "source_name"),
            PartitionField(9, 1001, DayTransform(), "failed_day"),
        ),
    ),
    "gold.dim_destination": (
        Schema(
            NestedField(1, "destination_sk", StringType(), required=True),
            NestedField(2, "destination_id", StringType(), required=True),
            NestedField(3, "canonical_name", StringType(), required=True),
            NestedField(4, "category", StringType(), required=True),
            NestedField(5, "province_code", StringType(), required=True),
            NestedField(6, "data_quality_score", IntegerType(), required=True),
            NestedField(7, "verification_status", StringType(), required=True),
            NestedField(8, "is_stale", BooleanType(), required=True),
            NestedField(9, "updated_at", TimestampType(), required=True),
            NestedField(10, "normalized_name", StringType(), required=False),
            NestedField(11, "latitude", DoubleType(), required=False),
            NestedField(12, "longitude", DoubleType(), required=False),
            NestedField(13, "admin_unit_sk", StringType(), required=False),
            NestedField(14, "opening_hours_json", StringType(), required=False),
            NestedField(15, "estimated_ticket_price_vnd", LongType(), required=False),
            NestedField(16, "primary_source", StringType(), required=False),
            NestedField(17, "description", StringType(), required=False),
        ),
        PartitionSpec(PartitionField(5, 1000, IdentityTransform(), "province_code")),
    ),
    "gold.dim_administrative_unit": (
        Schema(
            NestedField(1, "admin_unit_sk", StringType(), required=True),
            NestedField(2, "admin_unit_id", StringType(), required=True),
            NestedField(3, "unit_code", StringType(), required=True),
            NestedField(4, "name", StringType(), required=True),
            NestedField(5, "normalized_name", StringType(), required=True),
            NestedField(6, "level_type", StringType(), required=True),
            NestedField(7, "sub_type", StringType(), required=True),
            NestedField(8, "parent_code", StringType(), required=False),
            NestedField(9, "version", StringType(), required=True),
            NestedField(10, "legal_reference", StringType(), required=False),
            NestedField(11, "effective_from", DateType(), required=True),
            NestedField(12, "effective_to", DateType(), required=False),
            NestedField(13, "is_current", BooleanType(), required=True),
        ),
        PartitionSpec(),
    ),
    "gold.dim_data_source": (
        Schema(
            NestedField(1, "source_sk", StringType(), required=True),
            NestedField(2, "source_name", StringType(), required=True),
            NestedField(3, "license_type", StringType(), required=True),
            NestedField(4, "tos_approved", BooleanType(), required=True),
            NestedField(5, "is_active", BooleanType(), required=True),
        ),
        PartitionSpec(),
    ),
    "gold.dim_date": (
        Schema(
            NestedField(1, "date_key", IntegerType(), required=True),
            NestedField(2, "full_date", DateType(), required=True),
            NestedField(3, "year", IntegerType(), required=True),
            NestedField(4, "quarter", IntegerType(), required=True),
            NestedField(5, "month", IntegerType(), required=True),
            NestedField(6, "day_of_week", IntegerType(), required=True),
        ),
        PartitionSpec(),
    ),
    "gold.dim_affiliate_partner": (
        Schema(
            NestedField(1, "partner_sk", StringType(), required=True),
            NestedField(2, "partner_id", StringType(), required=True),
            NestedField(3, "partner_name", StringType(), required=True),
            NestedField(4, "service_group", StringType(), required=True),
            NestedField(5, "tracking_template", StringType(), required=True),
            NestedField(6, "default_net_commission_vnd", LongType(), required=True),
            NestedField(7, "is_active", BooleanType(), required=True),
        ),
        PartitionSpec(PartitionField(4, 1000, IdentityTransform(), "service_group")),
    ),
    "gold.fct_provincial_coverage": (
        Schema(
            NestedField(1, "date_key", IntegerType(), required=True),
            NestedField(2, "province_unit_sk", StringType(), required=True),
            NestedField(3, "province_code", StringType(), required=True),
            NestedField(4, "province_name", StringType(), required=True),
            NestedField(5, "total_pois", IntegerType(), required=True),
            NestedField(6, "avg_dq_score", DoubleType(), required=True),
            NestedField(7, "quarantine_count", IntegerType(), required=True),
            NestedField(8, "pct_has_hours", DoubleType(), required=True),
            NestedField(9, "pct_has_price", DoubleType(), required=True),
            NestedField(10, "pct_stale", DoubleType(), required=True),
        ),
        PartitionSpec(PartitionField(3, 1000, IdentityTransform(), "province_code")),
    ),
    "gold.fct_poi_snapshot_daily": (
        Schema(
            NestedField(1, "date_key", IntegerType(), required=True),
            NestedField(2, "destination_sk", StringType(), required=True),
            NestedField(3, "admin_unit_sk", StringType(), required=True),
            NestedField(4, "source_sk", StringType(), required=True),
            NestedField(5, "dq_score", IntegerType(), required=True),
            NestedField(6, "has_opening_hours", BooleanType(), required=True),
            NestedField(7, "has_ticket_price", BooleanType(), required=True),
            NestedField(8, "is_stale", BooleanType(), required=True),
        ),
        PartitionSpec(PartitionField(1, 1000, IdentityTransform(), "date_key")),
    ),
    "gold.fct_data_quality_run": (
        Schema(
            NestedField(1, "run_id", StringType(), required=True),
            NestedField(2, "date_key", IntegerType(), required=True),
            NestedField(3, "layer", StringType(), required=True),
            NestedField(4, "records_in", IntegerType(), required=True),
            NestedField(5, "records_passed", IntegerType(), required=True),
            NestedField(6, "records_quarantined", IntegerType(), required=True),
            NestedField(7, "schema_drift_detected", BooleanType(), required=True),
            NestedField(8, "executed_at", TimestampType(), required=True),
        ),
        PartitionSpec(PartitionField(2, 1000, IdentityTransform(), "date_key")),
    ),
    "gold.fct_search_demand_daily": (
        Schema(
            NestedField(1, "date_key", IntegerType(), required=True),
            NestedField(2, "admin_unit_sk", StringType(), required=False),
            NestedField(3, "category", StringType(), required=True),
            NestedField(4, "search_count", IntegerType(), required=True),
            NestedField(5, "zero_result_count", IntegerType(), required=True),
        ),
        PartitionSpec(PartitionField(1, 1000, IdentityTransform(), "date_key")),
    ),
    "gold.fct_affiliate_attribution_daily": (
        Schema(
            NestedField(1, "date_key", IntegerType(), required=True),
            NestedField(2, "admin_unit_sk", StringType(), required=False),
            NestedField(3, "partner_sk", StringType(), required=True),
            NestedField(4, "service_group", StringType(), required=True),
            NestedField(5, "attribution_type", StringType(), required=True),
            NestedField(6, "creator_guide_id", StringType(), required=False),
            NestedField(7, "click_count", IntegerType(), required=True),
            NestedField(8, "unique_session_count", IntegerType(), required=True),
            NestedField(9, "estimated_commission_vnd", LongType(), required=True),
            NestedField(10, "guide_share_vnd", LongType(), required=True),
            NestedField(11, "platform_share_vnd", LongType(), required=True),
        ),
        PartitionSpec(PartitionField(1, 1000, IdentityTransform(), "date_key")),
    ),
    "gold.release_manifests": (
        Schema(
            NestedField(1, "release_id", StringType(), required=True),
            NestedField(2, "run_id", StringType(), required=True),
            NestedField(3, "processing_date", DateType(), required=True),
            NestedField(4, "status", StringType(), required=True),
            NestedField(5, "manifest_json", StringType(), required=True),
            NestedField(6, "created_at", TimestampType(), required=True),
        ),
        PartitionSpec(),
    ),
}


def ensure_minio_bucket(settings: PipelineSettings) -> None:
    """Create the MinIO lakehouse bucket if it does not exist."""
    s3 = boto3.client(
        "s3",
        endpoint_url=settings.minio_endpoint,
        aws_access_key_id=settings.minio_root_user,
        aws_secret_access_key=settings.minio_root_password,
        region_name="us-east-1",
    )
    try:
        s3.head_bucket(Bucket=settings.minio_bucket)
    except ClientError:
        s3.create_bucket(Bucket=settings.minio_bucket)


def get_iceberg_catalog(settings: PipelineSettings) -> RestCatalog:
    """Return configured PyIceberg RestCatalog targeting MinIO S3."""
    if settings.minio_endpoint:
        # PyArrow S3 probes AWS EC2 IMDS (~2-6s timeout per scan) against custom endpoints like MinIO.
        os.environ.setdefault("AWS_EC2_METADATA_DISABLED", "true")
    return RestCatalog(
        name="tripmind_lakehouse",
        **{
            "uri": settings.iceberg_rest_uri,
            "s3.endpoint": settings.minio_endpoint,
            "s3.access-key-id": settings.minio_root_user,
            "s3.secret-access-key": settings.minio_root_password,
            "s3.path-style-access": "true",
            "s3.region": "us-east-1",
        },
    )


def ensure_lakehouse_tables(settings: PipelineSettings) -> list[str]:
    """Create all Iceberg namespaces and Medallion tables idempotently."""
    ensure_minio_bucket(settings)
    catalog = get_iceberg_catalog(settings)
    for ns in NAMESPACES:
        try:
            catalog.create_namespace(ns)
        except NamespaceAlreadyExistsError:
            pass

    created: list[str] = []
    for table_id, (schema, spec) in TABLE_DEFINITIONS.items():
        try:
            catalog.create_table(identifier=table_id, schema=schema, partition_spec=spec)
            created.append(table_id)
        except TableAlreadyExistsError:
            table = catalog.load_table(table_id)
            additions = [
                field for field in schema.fields if field.name not in {existing.name for existing in table.schema().fields}]
            optional = [field for field in schema.fields if not field.required and
                        field.name in {existing.name for existing in table.schema().fields} and
                        table.schema().find_field(field.name).required]
            if additions or optional:
                with table.update_schema() as update:
                    for field in optional:
                        update.make_column_optional(field.name)
                    for field in additions:
                        # Existing snapshots predate additive fields; make their historical values nullable.
                        update.add_column(field.name, field.field_type, required=False)
            created.append(table_id)
        table = catalog.load_table(table_id)
        if table.current_snapshot() is None:
            # Empty inputs are real, committed snapshots, never guessed latest/zero sentinel IDs.
            table.overwrite(pa.Table.from_pylist([], schema=table.schema().as_arrow()))
    return created


def _iceberg_arrow_schema(table: Any) -> pa.Schema:
    return table.schema().as_arrow()


def append_idempotent(
    catalog: RestCatalog,
    table_id: str,
    rows: list[dict[str, Any]],
    dedup_key_fields: tuple[str, ...],
) -> int:
    """Append only rows whose dedup_key tuple is not already present in the Iceberg table."""
    if not rows:
        return 0
    table = catalog.load_table(table_id)
    try:
        existing_rows = table.scan(selected_fields=dedup_key_fields).to_arrow().to_pylist()
    except TypeError:
        existing_rows = table.scan().to_arrow().to_pylist()
    existing_keys = {tuple(r.get(k) for k in dedup_key_fields) for r in existing_rows}

    new_rows: list[dict[str, Any]] = []
    seen_in_batch: set[tuple[Any, ...]] = set()
    for row in rows:
        key = tuple(row.get(k) for k in dedup_key_fields)
        if key not in existing_keys and key not in seen_in_batch:
            new_rows.append(row)
            seen_in_batch.add(key)

    if not new_rows:
        return 0

    arrow_schema = _iceberg_arrow_schema(table)
    pa_table = pa.Table.from_pylist(new_rows, schema=arrow_schema)
    table.append(pa_table)
    return len(new_rows)


def overwrite_table_rows(catalog: RestCatalog, table_id: str, rows: list[dict[str, Any]]) -> int:
    """Replace table snapshot atomically with new rows (creating a new Iceberg snapshot for Time Travel)."""
    table = catalog.load_table(table_id)
    arrow_schema = _iceberg_arrow_schema(table)
    pa_table = pa.Table.from_pylist(rows, schema=arrow_schema)
    table.overwrite(pa_table)
    return len(rows)


def read_table_rows(catalog: RestCatalog, table_id: str, snapshot_id: int | None = None) -> list[dict[str, Any]]:
    """Read Iceberg table rows, optionally at a historical snapshot_id (Time Travel)."""
    table = catalog.load_table(table_id)
    scan = table.scan(snapshot_id=snapshot_id) if snapshot_id is not None else table.scan()
    return scan.to_arrow().to_pylist()
