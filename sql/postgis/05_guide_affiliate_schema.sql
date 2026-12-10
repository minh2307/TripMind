-- =============================================================================
-- TripMind Data Platform - APP-3 Tour Guide Hub & Affiliate Revenue Share (OQ-024)
-- Idempotent PostgreSQL DDL matching SRS v2.2.0-draft (FR-API-005, FR-API-006)
-- =============================================================================

-- Ensure users.system_role supports both Sprint 2 roles and SRS v2.2.0 3-role RBAC
ALTER TABLE users DROP CONSTRAINT IF EXISTS users_system_role_check;
ALTER TABLE users ADD CONSTRAINT users_system_role_check
    CHECK (system_role IN ('DATA_ADMIN', 'B2B_ANALYST', 'DEMO_USER', 'TRAVELER', 'TOUR_GUIDE', 'ADMIN'));

CREATE TABLE IF NOT EXISTS guide_profiles (
    user_id                     UUID PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    display_name                VARCHAR(120) NOT NULL,
    bio                         TEXT,
    verified_contributions_count INTEGER NOT NULL DEFAULT 0 CHECK (verified_contributions_count >= 0),
    is_verified_local_guide     BOOLEAN NOT NULL DEFAULT FALSE,
    commission_tier             VARCHAR(30) NOT NULL DEFAULT 'STANDARD_35' CHECK (commission_tier IN ('STANDARD_35', 'VERIFIED_45')),
    badge_awarded_at            TIMESTAMPTZ,
    created_at                  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at                  TIMESTAMPTZ NOT NULL DEFAULT NOW()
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
