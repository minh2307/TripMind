-- =============================================================================
-- TripMind Data Platform - Sprint 1 Deliverable (CROSS-03)
-- Apache Iceberg Lakehouse Namespaces & Tables DDL (Spark/Trino/Iceberg SQL)
-- Target Catalog: tripmind_lakehouse (MinIO S3)
-- =============================================================================

CREATE NAMESPACE IF NOT EXISTS tripmind_lakehouse.bronze;
CREATE NAMESPACE IF NOT EXISTS tripmind_lakehouse.silver;
CREATE NAMESPACE IF NOT EXISTS tripmind_lakehouse.quarantine;
CREATE NAMESPACE IF NOT EXISTS tripmind_lakehouse.gold;

-- 1. BRONZE LAYER (Immutable Raw + Event Streams)
CREATE TABLE IF NOT EXISTS tripmind_lakehouse.bronze.raw_poi_events (
    ingestion_id        STRING NOT NULL,
    pipeline_run_id     STRING NOT NULL,
    source_name         STRING NOT NULL,
    source_record_id    STRING NOT NULL,
    province_code       STRING NOT NULL,
    raw_name            STRING,
    latitude            DOUBLE,
    longitude           DOUBLE,
    raw_payload_json    STRING NOT NULL,
    source_updated_at   TIMESTAMP,
    collected_at        TIMESTAMP NOT NULL,
    payload_checksum    STRING NOT NULL
)
USING iceberg
PARTITIONED BY (source_name, province_code, days(collected_at))
TBLPROPERTIES (
    'format-version' = '2',
    'write.upsert.enabled' = 'true',
    'write.parquet.compression-codec' = 'zstd'
);

CREATE TABLE IF NOT EXISTS tripmind_lakehouse.bronze.raw_admin_units_vn (
    unit_code           STRING NOT NULL,
    name                STRING NOT NULL,
    level_type          STRING NOT NULL,
    sub_type            STRING NOT NULL,
    parent_code         STRING,
    geometry_geojson    STRING,
    effective_from      DATE NOT NULL,
    legacy_aliases      ARRAY<STRING>,
    version             STRING NOT NULL,
    collected_at        TIMESTAMP NOT NULL
)
USING iceberg
PARTITIONED BY (version, level_type)
TBLPROPERTIES ('format-version' = '2');

CREATE TABLE IF NOT EXISTS tripmind_lakehouse.bronze.stream_poi_feedback (
    event_id            STRING NOT NULL,
    event_time          TIMESTAMP NOT NULL,
    schema_version      STRING NOT NULL,
    destination_id      STRING NOT NULL,
    issue_type          STRING NOT NULL,
    suggested_fields    STRING,
    note_redacted       STRING,
    ingested_at         TIMESTAMP NOT NULL
)
USING iceberg
PARTITIONED BY (days(event_time))
TBLPROPERTIES ('format-version' = '2');

CREATE TABLE IF NOT EXISTS tripmind_lakehouse.bronze.stream_search_telemetry (
    event_id            STRING NOT NULL,
    event_time          TIMESTAMP NOT NULL,
    schema_version      STRING NOT NULL,
    query_normalized    STRING,
    admin_unit_id       STRING,
    category            STRING,
    result_count        INT NOT NULL,
    zero_result         BOOLEAN NOT NULL,
    ingested_at         TIMESTAMP NOT NULL
)
USING iceberg
PARTITIONED BY (days(event_time))
TBLPROPERTIES ('format-version' = '2');

-- 2. SILVER LAYER (Normalized, Spatial Joined, Multi-Source Deduped)
CREATE TABLE IF NOT EXISTS tripmind_lakehouse.silver.destinations (
    destination_id              STRING NOT NULL,
    canonical_name              STRING NOT NULL,
    normalized_name             STRING NOT NULL,
    category                    STRING NOT NULL,
    latitude                    DOUBLE NOT NULL,
    longitude                   DOUBLE NOT NULL,
    province_code               STRING NOT NULL,
    admin_unit_id               STRING NOT NULL,
    opening_hours_json          STRING,
    estimated_ticket_price_vnd  BIGINT,
    verification_status         STRING NOT NULL,
    data_quality_score          INT NOT NULL,
    primary_source              STRING NOT NULL,
    primary_source_record_id    STRING NOT NULL,
    pipeline_run_id             STRING NOT NULL,
    updated_at                  TIMESTAMP NOT NULL
)
USING iceberg
PARTITIONED BY (province_code)
TBLPROPERTIES ('format-version' = '2', 'write.upsert.enabled' = 'true');

CREATE TABLE IF NOT EXISTS tripmind_lakehouse.silver.destination_aliases (
    alias_id            STRING NOT NULL,
    destination_id      STRING NOT NULL,
    province_code       STRING NOT NULL,
    alias_name          STRING NOT NULL,
    normalized_alias    STRING NOT NULL,
    source_name         STRING NOT NULL
)
USING iceberg
PARTITIONED BY (province_code)
TBLPROPERTIES ('format-version' = '2');

CREATE TABLE IF NOT EXISTS tripmind_lakehouse.silver.destination_source_mappings (
    mapping_id          STRING NOT NULL,
    destination_id      STRING NOT NULL,
    source_name         STRING NOT NULL,
    source_record_id    STRING NOT NULL,
    license_type        STRING NOT NULL,
    bronze_object_uri   STRING NOT NULL,
    collected_at        TIMESTAMP NOT NULL,
    pipeline_run_id     STRING NOT NULL
)
USING iceberg
PARTITIONED BY (source_name)
TBLPROPERTIES ('format-version' = '2');

-- 3. QUARANTINE LAYER (DQ / Schema Gate Failures)
CREATE TABLE IF NOT EXISTS tripmind_lakehouse.quarantine.poi_quarantine (
    quarantine_id       STRING NOT NULL,
    pipeline_run_id     STRING NOT NULL,
    source_name         STRING NOT NULL,
    source_record_id    STRING,
    failure_stage       STRING NOT NULL,
    failure_reason      STRING NOT NULL,
    raw_payload_json    STRING NOT NULL,
    resolution_status   STRING NOT NULL,
    failed_at           TIMESTAMP NOT NULL
)
USING iceberg
PARTITIONED BY (source_name, days(failed_at))
TBLPROPERTIES ('format-version' = '2');
