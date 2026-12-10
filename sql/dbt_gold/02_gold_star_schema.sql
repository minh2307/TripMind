-- =============================================================================
-- TripMind Data Platform - Sprint 1 Deliverable (CROSS-03)
-- Gold Analytical Warehouse Star Schema DDL (dbt-duckdb / Iceberg Gold)
-- =============================================================================

-- DIMENSIONS
CREATE TABLE IF NOT EXISTS gold_dim_administrative_unit (
    admin_unit_sk       VARCHAR PRIMARY KEY,
    admin_unit_id       VARCHAR NOT NULL,
    unit_code           VARCHAR NOT NULL,
    name                VARCHAR NOT NULL,
    normalized_name     VARCHAR NOT NULL,
    level_type          VARCHAR NOT NULL CHECK (level_type IN ('PROVINCE_CITY', 'COMMUNE_WARD_SPECIAL')),
    sub_type            VARCHAR NOT NULL,
    parent_code         VARCHAR,
    version             VARCHAR NOT NULL,
    legal_reference     VARCHAR NOT NULL,
    effective_from      DATE NOT NULL,
    effective_to        DATE,
    is_current          BOOLEAN NOT NULL
);

CREATE TABLE IF NOT EXISTS gold_dim_data_source (
    source_sk           VARCHAR PRIMARY KEY,
    source_name         VARCHAR NOT NULL UNIQUE,
    license_type        VARCHAR NOT NULL,
    tos_approved        BOOLEAN NOT NULL,
    is_active           BOOLEAN NOT NULL
);

CREATE TABLE IF NOT EXISTS gold_dim_date (
    date_key            INTEGER PRIMARY KEY, -- YYYYMMDD
    full_date           DATE NOT NULL UNIQUE,
    year                INTEGER NOT NULL,
    quarter             INTEGER NOT NULL,
    month               INTEGER NOT NULL,
    day_of_week         INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS gold_dim_destination (
    destination_sk              VARCHAR PRIMARY KEY,
    destination_id              VARCHAR NOT NULL UNIQUE,
    canonical_name              VARCHAR NOT NULL,
    normalized_name             VARCHAR NOT NULL,
    category                    VARCHAR NOT NULL CHECK (category IN ('BEACH', 'MOUNTAIN', 'CULTURE', 'FOOD', 'ENTERTAINMENT')),
    latitude                    DOUBLE NOT NULL,
    longitude                   DOUBLE NOT NULL,
    admin_unit_sk               VARCHAR NOT NULL REFERENCES gold_dim_administrative_unit(admin_unit_sk),
    province_code               VARCHAR NOT NULL,
    opening_hours_json          VARCHAR,
    estimated_ticket_price_vnd  BIGINT CHECK (estimated_ticket_price_vnd IS NULL OR estimated_ticket_price_vnd >= 0),
    verification_status         VARCHAR NOT NULL CHECK (verification_status IN ('VERIFIED', 'UNVERIFIED', 'STALE')),
    data_quality_score          INTEGER NOT NULL CHECK (data_quality_score BETWEEN 0 AND 100),
    primary_source              VARCHAR NOT NULL,
    is_stale                    BOOLEAN NOT NULL,
    updated_at                  TIMESTAMP NOT NULL
);

-- FACTS (Analytical Marts)
CREATE TABLE IF NOT EXISTS gold_fct_poi_snapshot_daily (
    date_key            INTEGER NOT NULL REFERENCES gold_dim_date(date_key),
    destination_sk      VARCHAR NOT NULL REFERENCES gold_dim_destination(destination_sk),
    admin_unit_sk       VARCHAR NOT NULL REFERENCES gold_dim_administrative_unit(admin_unit_sk),
    source_sk           VARCHAR NOT NULL REFERENCES gold_dim_data_source(source_sk),
    dq_score            INTEGER NOT NULL CHECK (dq_score BETWEEN 0 AND 100),
    has_opening_hours   BOOLEAN NOT NULL,
    has_ticket_price    BOOLEAN NOT NULL,
    is_stale            BOOLEAN NOT NULL,
    PRIMARY KEY (date_key, destination_sk)
);

CREATE TABLE IF NOT EXISTS gold_fct_provincial_coverage (
    date_key            INTEGER NOT NULL REFERENCES gold_dim_date(date_key),
    province_unit_sk    VARCHAR NOT NULL REFERENCES gold_dim_administrative_unit(admin_unit_sk),
    province_code       VARCHAR NOT NULL,
    province_name       VARCHAR NOT NULL,
    total_pois          INTEGER NOT NULL,
    pct_has_hours       DOUBLE NOT NULL,
    pct_has_price       DOUBLE NOT NULL,
    pct_stale           DOUBLE NOT NULL,
    avg_dq_score        DOUBLE NOT NULL,
    quarantine_count    INTEGER NOT NULL,
    PRIMARY KEY (date_key, province_unit_sk)
);

CREATE TABLE IF NOT EXISTS gold_fct_data_quality_run (
    run_id                  VARCHAR PRIMARY KEY,
    date_key                INTEGER NOT NULL REFERENCES gold_dim_date(date_key),
    layer                   VARCHAR NOT NULL CHECK (layer IN ('BRONZE', 'SILVER', 'GOLD')),
    records_in              INTEGER NOT NULL,
    records_passed          INTEGER NOT NULL,
    records_quarantined     INTEGER NOT NULL,
    schema_drift_detected   BOOLEAN NOT NULL,
    executed_at             TIMESTAMP NOT NULL
);

CREATE TABLE IF NOT EXISTS gold_fct_search_demand_daily (
    date_key            INTEGER NOT NULL REFERENCES gold_dim_date(date_key),
    admin_unit_sk       VARCHAR NOT NULL REFERENCES gold_dim_administrative_unit(admin_unit_sk),
    category            VARCHAR NOT NULL,
    search_count        INTEGER NOT NULL,
    zero_result_count   INTEGER NOT NULL,
    PRIMARY KEY (date_key, admin_unit_sk, category)
);
