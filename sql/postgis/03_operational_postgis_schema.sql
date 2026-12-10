-- =============================================================================
-- TripMind Data Platform - Sprint 1 Deliverable (CROSS-03)
-- Operational Gold Serving, Metadata & Thin Consumer Schema (PostgreSQL 16 + PostGIS)
-- =============================================================================

CREATE EXTENSION IF NOT EXISTS postgis;
CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- 1. DATA GOVERNANCE & PIPELINE METADATA
CREATE TABLE IF NOT EXISTS data_sources (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    source_name     VARCHAR(100) NOT NULL UNIQUE,
    license_type    VARCHAR(100) NOT NULL,
    terms_url       TEXT,
    tos_approved    BOOLEAN NOT NULL DEFAULT FALSE,
    is_active       BOOLEAN NOT NULL DEFAULT FALSE,
    rate_limit_rpm  INTEGER NOT NULL DEFAULT 30 CHECK (rate_limit_rpm > 0),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS ingestion_watermarks (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    source_id           UUID NOT NULL REFERENCES data_sources(id),
    province_code       VARCHAR(20) NOT NULL DEFAULT 'ALL',
    last_watermark      TIMESTAMPTZ NOT NULL,
    last_run_id         UUID,
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (source_id, province_code)
);

CREATE TABLE IF NOT EXISTS pipeline_runs (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    dag_id              VARCHAR(150) NOT NULL,
    layer               VARCHAR(30) NOT NULL CHECK (layer IN ('INGEST', 'STREAMING', 'SILVER', 'GOLD', 'SERVING_SYNC')),
    source_id           UUID REFERENCES data_sources(id),
    status              VARCHAR(30) NOT NULL CHECK (status IN ('RUNNING', 'SUCCESS', 'PARTIAL', 'FAILED', 'BLOCKED_ANOMALY')),
    records_in          INTEGER NOT NULL DEFAULT 0,
    records_out         INTEGER NOT NULL DEFAULT 0,
    records_quarantined INTEGER NOT NULL DEFAULT 0,
    started_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    finished_at         TIMESTAMPTZ,
    error_message       TEXT
);

CREATE TABLE IF NOT EXISTS data_quality_runs (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    pipeline_run_id         UUID NOT NULL REFERENCES pipeline_runs(id),
    suite_name              VARCHAR(150) NOT NULL,
    passed                  BOOLEAN NOT NULL,
    schema_drift_detected   BOOLEAN NOT NULL DEFAULT FALSE,
    evaluated_count         INTEGER NOT NULL DEFAULT 0,
    failed_count            INTEGER NOT NULL DEFAULT 0,
    report_uri              TEXT,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 2. VIETNAM 2-TIER ADMINISTRATIVE BOUNDARIES (SCD Type 2, Resolution 202/2025/QH15)
CREATE TABLE IF NOT EXISTS administrative_units (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    unit_code       VARCHAR(30) NOT NULL,
    name            VARCHAR(200) NOT NULL,
    normalized_name VARCHAR(200) NOT NULL,
    level_type      VARCHAR(30) NOT NULL CHECK (level_type IN ('PROVINCE_CITY', 'COMMUNE_WARD_SPECIAL')),
    sub_type        VARCHAR(30) NOT NULL CHECK (sub_type IN ('MUNICIPALITY', 'PROVINCE', 'COMMUNE', 'WARD', 'SPECIAL_ZONE')),
    parent_id       UUID REFERENCES administrative_units(id),
    boundary_geom   GEOGRAPHY(MultiPolygon, 4326),
    version         VARCHAR(30) NOT NULL,
    legal_reference VARCHAR(120) NOT NULL DEFAULT '202/2025/QH15',
    effective_from  DATE NOT NULL,
    effective_to    DATE,
    is_current      BOOLEAN NOT NULL DEFAULT TRUE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (unit_code, version)
);

CREATE INDEX IF NOT EXISTS idx_admin_units_geom ON administrative_units USING GIST (boundary_geom);
CREATE INDEX IF NOT EXISTS idx_admin_units_norm_trgm ON administrative_units USING GIN (normalized_name gin_trgm_ops);
CREATE UNIQUE INDEX IF NOT EXISTS idx_admin_units_current_code ON administrative_units (unit_code) WHERE is_current = TRUE;

CREATE TABLE IF NOT EXISTS administrative_unit_aliases (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    administrative_unit_id  UUID NOT NULL REFERENCES administrative_units(id) ON DELETE CASCADE,
    alias_name              VARCHAR(200) NOT NULL,
    normalized_alias        VARCHAR(200) NOT NULL,
    alias_type              VARCHAR(40) NOT NULL CHECK (alias_type IN ('LEGACY_PROVINCE', 'LEGACY_DISTRICT', 'LEGACY_COMMUNE', 'COLLOQUIAL')),
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (administrative_unit_id, normalized_alias)
);

CREATE INDEX IF NOT EXISTS idx_admin_alias_trgm ON administrative_unit_aliases USING GIN (normalized_alias gin_trgm_ops);

-- 3. GOLD OPERATIONAL DESTINATIONS & MULTI-SOURCE LINEAGE
CREATE TABLE IF NOT EXISTS destinations (
    id                          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    canonical_name              VARCHAR(255) NOT NULL,
    normalized_name             VARCHAR(255) NOT NULL,
    category                    VARCHAR(30) NOT NULL CHECK (category IN ('BEACH', 'MOUNTAIN', 'CULTURE', 'FOOD', 'ENTERTAINMENT')),
    location                    GEOGRAPHY(Point, 4326) NOT NULL,
    administrative_unit_id      UUID NOT NULL REFERENCES administrative_units(id),
    province_code               VARCHAR(30) NOT NULL,
    description                 TEXT,
    opening_hours_json          JSONB,
    estimated_ticket_price_vnd  BIGINT CHECK (estimated_ticket_price_vnd IS NULL OR estimated_ticket_price_vnd >= 0),
    verification_status         VARCHAR(20) NOT NULL CHECK (verification_status IN ('VERIFIED', 'UNVERIFIED', 'STALE')),
    data_quality_score          INTEGER NOT NULL CHECK (data_quality_score BETWEEN 0 AND 100),
    primary_source              VARCHAR(100) NOT NULL,
    primary_source_record_id    VARCHAR(255) NOT NULL,
    is_stale                    BOOLEAN NOT NULL DEFAULT FALSE,
    pipeline_run_id             UUID NOT NULL REFERENCES pipeline_runs(id),
    collected_at                TIMESTAMPTZ NOT NULL,
    updated_at                  TIMESTAMPTZ NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_destinations_location ON destinations USING GIST (location);
CREATE INDEX IF NOT EXISTS idx_destinations_norm_trgm ON destinations USING GIN (normalized_name gin_trgm_ops);
CREATE INDEX IF NOT EXISTS idx_destinations_province_cat ON destinations (province_code, category);

CREATE TABLE IF NOT EXISTS destination_aliases (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    destination_id  UUID NOT NULL REFERENCES destinations(id) ON DELETE CASCADE,
    alias_name      VARCHAR(255) NOT NULL,
    normalized_alias VARCHAR(255) NOT NULL,
    source_name     VARCHAR(100) NOT NULL,
    UNIQUE (destination_id, normalized_alias)
);

CREATE INDEX IF NOT EXISTS idx_dest_alias_trgm ON destination_aliases USING GIN (normalized_alias gin_trgm_ops);

CREATE TABLE IF NOT EXISTS destination_source_mappings (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    destination_id      UUID NOT NULL REFERENCES destinations(id) ON DELETE CASCADE,
    source_id           UUID NOT NULL REFERENCES data_sources(id),
    source_record_id    VARCHAR(255) NOT NULL,
    license_type        VARCHAR(100) NOT NULL,
    bronze_object_uri   TEXT NOT NULL,
    collected_at        TIMESTAMPTZ NOT NULL,
    pipeline_run_id     UUID NOT NULL REFERENCES pipeline_runs(id),
    UNIQUE (destination_id, source_id, source_record_id)
);

CREATE TABLE IF NOT EXISTS data_lineage_records (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    destination_id      UUID NOT NULL REFERENCES destinations(id) ON DELETE CASCADE,
    pipeline_run_id     UUID NOT NULL REFERENCES pipeline_runs(id),
    bronze_object_uri   TEXT NOT NULL,
    silver_record_id    VARCHAR(255) NOT NULL,
    gold_snapshot_id    VARCHAR(100) NOT NULL,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 4. B2B API CLIENTS, AUTH & THIN CONSUMER ENTITIES
CREATE TABLE IF NOT EXISTS users (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email           VARCHAR(255) UNIQUE,
    password_hash   VARCHAR(255),
    display_name    VARCHAR(120) NOT NULL,
    system_role     VARCHAR(30) NOT NULL DEFAULT 'DEMO_USER' CHECK (system_role IN ('DATA_ADMIN', 'B2B_ANALYST', 'DEMO_USER', 'TRAVELER', 'TOUR_GUIDE', 'ADMIN')),
    status          VARCHAR(20) NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE', 'LOCKED', 'DELETED')),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS api_clients (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    client_name     VARCHAR(150) NOT NULL,
    key_hash        VARCHAR(128) NOT NULL UNIQUE,
    tier            VARCHAR(30) NOT NULL DEFAULT 'STANDARD' CHECK (tier IN ('FREE_DEMO', 'STANDARD', 'ENTERPRISE')),
    rate_limit_rpm  INTEGER NOT NULL DEFAULT 60 CHECK (rate_limit_rpm > 0),
    is_active       BOOLEAN NOT NULL DEFAULT TRUE,
    created_by      UUID REFERENCES users(id),
    revoked_at      TIMESTAMPTZ,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS demo_trips (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_user_id   UUID NOT NULL REFERENCES users(id),
    title           VARCHAR(200) NOT NULL,
    start_date      DATE NOT NULL,
    end_date        DATE NOT NULL,
    transport_mode  VARCHAR(20) NOT NULL DEFAULT 'CAR' CHECK (transport_mode IN ('CAR', 'MOTORCYCLE', 'WALKING')),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CHECK (end_date >= start_date)
);

CREATE TABLE IF NOT EXISTS demo_itinerary_drafts (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    trip_id         UUID NOT NULL REFERENCES demo_trips(id) ON DELETE CASCADE,
    status          VARCHAR(20) NOT NULL CHECK (status IN ('DRAFT', 'PROPOSED')),
    itinerary_json  JSONB NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS demo_share_links (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    trip_id         UUID NOT NULL REFERENCES demo_trips(id) ON DELETE CASCADE,
    draft_id        UUID NOT NULL REFERENCES demo_itinerary_drafts(id) ON DELETE CASCADE,
    token_hash      VARCHAR(128) NOT NULL UNIQUE,
    expires_at      TIMESTAMPTZ,
    revoked_at      TIMESTAMPTZ,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS llm_usage_metrics (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id         UUID REFERENCES users(id),
    provider        VARCHAR(50) NOT NULL,
    model_name      VARCHAR(80) NOT NULL,
    prompt_tokens   INTEGER NOT NULL DEFAULT 0,
    completion_tokens INTEGER NOT NULL DEFAULT 0,
    latency_ms      INTEGER NOT NULL DEFAULT 0,
    estimated_cost_usd NUMERIC(10, 6) NOT NULL DEFAULT 0,
    status          VARCHAR(20) NOT NULL CHECK (status IN ('SUCCESS', 'TIMEOUT', 'ERROR', 'CAP_BLOCKED')),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS agent_conversations (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    trip_id         UUID REFERENCES demo_trips(id) ON DELETE CASCADE,
    user_id         UUID NOT NULL REFERENCES users(id),
    prompt_redacted TEXT NOT NULL,
    response_json   JSONB NOT NULL,
    tool_loops_used INTEGER NOT NULL DEFAULT 0 CHECK (tool_loops_used >= 0),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS system_alerts (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    pipeline_run_id UUID REFERENCES pipeline_runs(id),
    severity        VARCHAR(20) NOT NULL CHECK (severity IN ('INFO', 'WARNING', 'CRITICAL')),
    alert_code      VARCHAR(60) NOT NULL,
    province_code   VARCHAR(20),
    message         TEXT NOT NULL,
    metadata_json   JSONB,
    resolved        BOOLEAN NOT NULL DEFAULT FALSE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS audit_logs (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    actor_id        UUID,
    action          VARCHAR(100) NOT NULL,
    resource_type   VARCHAR(80) NOT NULL,
    resource_id     VARCHAR(120),
    metadata_json   JSONB,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 5. APP-4 TRIP FINANCE (M6 BUDGET VND & M8 GROUP EXPENSE ZERO-SUM SETTLEMENT)
CREATE TABLE IF NOT EXISTS trip_budgets (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    trip_id         UUID NOT NULL REFERENCES demo_trips(id) ON DELETE CASCADE,
    category        VARCHAR(30) NOT NULL CHECK (category IN ('ACCOMMODATION', 'FOOD', 'ACTIVITY', 'TRANSPORT')),
    limit_vnd       BIGINT NOT NULL CHECK (limit_vnd >= 0),
    spent_vnd       BIGINT NOT NULL DEFAULT 0 CHECK (spent_vnd >= 0),
    alert_status    VARCHAR(30) NOT NULL DEFAULT 'OK' CHECK (alert_status IN ('OK', 'WARNING_80_PERCENT', 'BUDGET_EXCEEDED')),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (trip_id, category)
);

CREATE TABLE IF NOT EXISTS budget_items (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    trip_id         UUID NOT NULL REFERENCES demo_trips(id) ON DELETE CASCADE,
    user_id         UUID NOT NULL REFERENCES users(id),
    category        VARCHAR(30) NOT NULL CHECK (category IN ('ACCOMMODATION', 'FOOD', 'ACTIVITY', 'TRANSPORT')),
    title           VARCHAR(200) NOT NULL,
    amount_vnd      BIGINT NOT NULL CHECK (amount_vnd > 0),
    destination_id  UUID REFERENCES destinations(id) ON DELETE SET NULL,
    note            TEXT,
    spent_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_budget_items_trip_cat ON budget_items (trip_id, category, spent_at DESC);

CREATE TABLE IF NOT EXISTS trip_group_members (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    trip_id         UUID NOT NULL REFERENCES demo_trips(id) ON DELETE CASCADE,
    user_id         UUID REFERENCES users(id) ON DELETE SET NULL,
    display_name    VARCHAR(120) NOT NULL,
    is_active       BOOLEAN NOT NULL DEFAULT TRUE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_group_members_trip ON trip_group_members (trip_id);

CREATE TABLE IF NOT EXISTS trip_group_expenses (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    trip_id         UUID NOT NULL REFERENCES demo_trips(id) ON DELETE CASCADE,
    payer_member_id UUID NOT NULL REFERENCES trip_group_members(id) ON DELETE RESTRICT,
    title           VARCHAR(200) NOT NULL,
    amount_vnd      BIGINT NOT NULL CHECK (amount_vnd > 0),
    split_mode      VARCHAR(20) NOT NULL CHECK (split_mode IN ('EQUAL', 'CUSTOM')),
    created_by      UUID NOT NULL REFERENCES users(id),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_group_expenses_trip ON trip_group_expenses (trip_id, created_at DESC);

CREATE TABLE IF NOT EXISTS trip_expense_splits (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    expense_id      UUID NOT NULL REFERENCES trip_group_expenses(id) ON DELETE CASCADE,
    member_id       UUID NOT NULL REFERENCES trip_group_members(id) ON DELETE RESTRICT,
    amount_vnd      BIGINT NOT NULL CHECK (amount_vnd >= 0),
    UNIQUE (expense_id, member_id)
);

CREATE TABLE IF NOT EXISTS trip_settlements (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    trip_id             UUID NOT NULL REFERENCES demo_trips(id) ON DELETE CASCADE,
    debtor_member_id    UUID NOT NULL REFERENCES trip_group_members(id) ON DELETE CASCADE,
    creditor_member_id  UUID NOT NULL REFERENCES trip_group_members(id) ON DELETE CASCADE,
    amount_vnd          BIGINT NOT NULL CHECK (amount_vnd > 0),
    is_settled          BOOLEAN NOT NULL DEFAULT FALSE,
    settled_at          TIMESTAMPTZ,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CHECK (debtor_member_id <> creditor_member_id)
);

CREATE INDEX IF NOT EXISTS idx_trip_settlements_trip ON trip_settlements (trip_id);

-- 6. APP-3 TOUR GUIDE HUB & AFFILIATE REVENUE SHARE (OQ-024)
CREATE TABLE IF NOT EXISTS guide_profiles (
    user_id                      UUID PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    display_name                 VARCHAR(120) NOT NULL,
    bio                          TEXT,
    verified_contributions_count INTEGER NOT NULL DEFAULT 0 CHECK (verified_contributions_count >= 0),
    is_verified_local_guide      BOOLEAN NOT NULL DEFAULT FALSE,
    commission_tier              VARCHAR(30) NOT NULL DEFAULT 'STANDARD_35' CHECK (commission_tier IN ('STANDARD_35', 'VERIFIED_45')),
    badge_awarded_at             TIMESTAMPTZ,
    created_at                   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at                   TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS guide_itinerary_templates (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    creator_guide_id    UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    province_code       VARCHAR(30) NOT NULL,
    title               VARCHAR(200) NOT NULL,
    description         TEXT,
    stops_json          JSONB NOT NULL,
    is_published        BOOLEAN NOT NULL DEFAULT TRUE,
    clone_count         INTEGER NOT NULL DEFAULT 0 CHECK (clone_count >= 0),
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_guide_templates_province ON guide_itinerary_templates (province_code, is_published);

CREATE TABLE IF NOT EXISTS itinerary_clones_and_live (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    template_id         UUID REFERENCES guide_itinerary_templates(id) ON DELETE SET NULL,
    creator_guide_id    UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    owner_user_id       UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title               VARCHAR(200) NOT NULL,
    version             INTEGER NOT NULL DEFAULT 1 CHECK (version >= 1),
    is_live             BOOLEAN NOT NULL DEFAULT FALSE,
    active_stops_json   JSONB NOT NULL,
    plan_b_history_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    pickup_pin_lat      DOUBLE PRECISION,
    pickup_pin_lng      DOUBLE PRECISION,
    pickup_pin_label    VARCHAR(200),
    meeting_time_text   VARCHAR(100),
    checklist_json      JSONB NOT NULL DEFAULT '[]'::jsonb,
    share_token_hash    VARCHAR(128) UNIQUE,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_live_itineraries_owner ON itinerary_clones_and_live (owner_user_id, creator_guide_id);

CREATE TABLE IF NOT EXISTS micro_tour_inquiries (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    guide_user_id       UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    traveler_user_id    UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    province_code       VARCHAR(30) NOT NULL,
    preferred_date      DATE NOT NULL,
    group_size          INTEGER NOT NULL DEFAULT 2 CHECK (group_size BETWEEN 1 AND 50),
    message             TEXT NOT NULL,
    status              VARCHAR(20) NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING', 'ACCEPTED', 'DECLINED')),
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS affiliate_partners (
    id                          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    partner_name                VARCHAR(120) NOT NULL UNIQUE,
    service_group               VARCHAR(20) NOT NULL CHECK (service_group IN ('HOTEL', 'FOOD', 'ACTIVITY', 'TRANSPORT')),
    base_url                    TEXT NOT NULL,
    tracking_param_name         VARCHAR(50) NOT NULL DEFAULT 'sub_id',
    default_net_commission_vnd  BIGINT NOT NULL DEFAULT 20000 CHECK (default_net_commission_vnd >= 0),
    is_active                   BOOLEAN NOT NULL DEFAULT TRUE,
    created_at                  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS affiliate_links (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    partner_id          UUID NOT NULL REFERENCES affiliate_partners(id) ON DELETE CASCADE,
    destination_id      UUID REFERENCES destinations(id) ON DELETE SET NULL,
    service_group       VARCHAR(20) NOT NULL CHECK (service_group IN ('HOTEL', 'FOOD', 'ACTIVITY', 'TRANSPORT')),
    target_url          TEXT NOT NULL,
    label               VARCHAR(160) NOT NULL,
    is_active           BOOLEAN NOT NULL DEFAULT TRUE,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS affiliate_click_logs (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    click_id                VARCHAR(120) NOT NULL UNIQUE,
    sub_id                  VARCHAR(160) NOT NULL,
    partner_id              UUID NOT NULL REFERENCES affiliate_partners(id) ON DELETE CASCADE,
    service_group           VARCHAR(20) NOT NULL CHECK (service_group IN ('HOTEL', 'FOOD', 'ACTIVITY', 'TRANSPORT')),
    destination_id          UUID REFERENCES destinations(id) ON DELETE SET NULL,
    admin_unit_id           UUID REFERENCES administrative_units(id) ON DELETE SET NULL,
    itinerary_id            UUID REFERENCES itinerary_clones_and_live(id) ON DELETE SET NULL,
    creator_guide_id        UUID REFERENCES users(id) ON DELETE SET NULL,
    actor_user_id           UUID REFERENCES users(id) ON DELETE SET NULL,
    session_hash            VARCHAR(128),
    attribution_type        VARCHAR(20) NOT NULL CHECK (attribution_type IN ('PLATFORM_DIRECT', 'GUIDE_SHARED')),
    is_self_click           BOOLEAN NOT NULL DEFAULT FALSE,
    last_click_expires_at   TIMESTAMPTZ NOT NULL,
    settlement_due_at       TIMESTAMPTZ NOT NULL,
    net_commission_vnd      BIGINT NOT NULL DEFAULT 0 CHECK (net_commission_vnd >= 0),
    guide_share_pct         INTEGER NOT NULL DEFAULT 0 CHECK (guide_share_pct IN (0, 35, 45)),
    guide_share_vnd         BIGINT NOT NULL DEFAULT 0 CHECK (guide_share_vnd >= 0),
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_affiliate_clicks_guide ON affiliate_click_logs (creator_guide_id, is_self_click, created_at DESC);

-- 7. APP-5 AI TRAVEL KNOWLEDGE ASSISTANT — RAG (M9 pgvector HNSW)
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS knowledge_rag_chunks (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    destination_id      UUID NOT NULL REFERENCES destinations(id) ON DELETE CASCADE,
    province_code       VARCHAR(30) NOT NULL,
    chunk_index         INTEGER NOT NULL DEFAULT 0 CHECK (chunk_index >= 0),
    content             TEXT NOT NULL,
    source_name         VARCHAR(100) NOT NULL,
    source_updated_at   TIMESTAMPTZ NOT NULL,
    embedding_version   VARCHAR(40) NOT NULL DEFAULT 'hash-embed-384-v1',
    embedding           VECTOR(384) NOT NULL,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (destination_id, chunk_index)
);

CREATE INDEX IF NOT EXISTS idx_rag_chunks_embedding_hnsw
    ON knowledge_rag_chunks USING hnsw (embedding vector_cosine_ops);

CREATE INDEX IF NOT EXISTS idx_rag_chunks_province
    ON knowledge_rag_chunks (province_code);
