-- =============================================================================
-- TripMind Data Platform - Phase 4 Guide & Affiliate Hardening (T031-T036)
-- Additive, idempotent PostgreSQL DDL. Does not modify baseline SQL 01-12.
-- =============================================================================

-- T031: Click integrity flags (spam/replay dedup & signed context verification)
ALTER TABLE affiliate_click_logs
    ADD COLUMN IF NOT EXISTS is_spam BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE affiliate_click_logs
    ADD COLUMN IF NOT EXISTS excluded_reason VARCHAR(64);
ALTER TABLE affiliate_click_logs
    ADD COLUMN IF NOT EXISTS context_verified BOOLEAN NOT NULL DEFAULT FALSE;

-- T032: Confirmed partner conversion & net-commission settlement ledger
CREATE TABLE IF NOT EXISTS affiliate_conversions (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    external_conversion_id  VARCHAR(160) NOT NULL UNIQUE,
    partner_id              UUID NOT NULL REFERENCES affiliate_partners(id) ON DELETE CASCADE,
    click_id                VARCHAR(120) REFERENCES affiliate_click_logs(click_id) ON DELETE SET NULL,
    sub_id                  VARCHAR(160),
    service_group           VARCHAR(20) NOT NULL CHECK (service_group IN ('HOTEL', 'FOOD', 'ACTIVITY', 'TRANSPORT')),
    creator_guide_id        UUID REFERENCES users(id) ON DELETE SET NULL,
    attribution_type        VARCHAR(20) NOT NULL CHECK (attribution_type IN ('PLATFORM_DIRECT', 'GUIDE_SHARED')),
    converted_at            TIMESTAMPTZ NOT NULL,
    gross_booking_vnd       BIGINT NOT NULL DEFAULT 0 CHECK (gross_booking_vnd >= 0),
    net_commission_vnd      BIGINT NOT NULL CHECK (net_commission_vnd >= 0),
    guide_share_pct         INTEGER NOT NULL DEFAULT 0 CHECK (guide_share_pct IN (0, 35, 45)),
    guide_share_vnd         BIGINT NOT NULL DEFAULT 0 CHECK (guide_share_vnd >= 0),
    platform_share_vnd      BIGINT NOT NULL DEFAULT 0 CHECK (platform_share_vnd >= 0),
    status                  VARCHAR(24) NOT NULL DEFAULT 'PENDING_MATURITY'
                            CHECK (status IN ('PENDING_MATURITY', 'MATURE_UNPAID', 'PAID', 'REVERSED')),
    maturity_at             TIMESTAMPTZ NOT NULL,
    payout_scheduled_date   DATE NOT NULL,
    payout_batch_id         UUID,
    reconciliation_source   VARCHAR(120) NOT NULL DEFAULT 'partner_fixture',
    audit_metadata_json     JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_affiliate_conversions_guide_status
    ON affiliate_conversions (creator_guide_id, status, maturity_at);

-- T032: Guide payout batches (idempotent per guide + payout_month, ledger only)
CREATE TABLE IF NOT EXISTS guide_payout_batches (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    guide_user_id           UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    payout_month            VARCHAR(7) NOT NULL,
    scheduled_payout_date   DATE NOT NULL,
    total_payout_vnd        BIGINT NOT NULL CHECK (total_payout_vnd >= 200000),
    conversion_count        INTEGER NOT NULL CHECK (conversion_count >= 1),
    status                  VARCHAR(24) NOT NULL DEFAULT 'SCHEDULED'
                            CHECK (status IN ('SCHEDULED', 'PAID', 'CANCELLED')),
    created_by              UUID REFERENCES users(id) ON DELETE SET NULL,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (guide_user_id, payout_month)
);

-- T034: Unique approved contributions ledger with revoke & audit
CREATE TABLE IF NOT EXISTS guide_verified_contributions (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    guide_user_id       UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    contribution_id     VARCHAR(160) NOT NULL UNIQUE,
    source_type         VARCHAR(40) NOT NULL DEFAULT 'QUARANTINE_REPLAY',
    status              VARCHAR(20) NOT NULL DEFAULT 'APPROVED'
                        CHECK (status IN ('APPROVED', 'REVOKED')),
    approved_by         UUID REFERENCES users(id) ON DELETE SET NULL,
    approved_at         TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    revoked_by          UUID REFERENCES users(id) ON DELETE SET NULL,
    revoked_at          TIMESTAMPTZ,
    revoke_reason       TEXT
);

CREATE INDEX IF NOT EXISTS idx_guide_contributions_guide_status
    ON guide_verified_contributions (guide_user_id, status);

-- T033: Micro-tour inquiry contact status & response note
ALTER TABLE micro_tour_inquiries
    ADD COLUMN IF NOT EXISTS guide_response_note TEXT;
ALTER TABLE micro_tour_inquiries
    DROP CONSTRAINT IF EXISTS micro_tour_inquiries_status_check;
ALTER TABLE micro_tour_inquiries
    ADD CONSTRAINT micro_tour_inquiries_status_check
    CHECK (status IN ('PENDING', 'CONTACTED', 'ACCEPTED', 'DECLINED'));

-- T036: Live itinerary meeting reminder fields
ALTER TABLE itinerary_clones_and_live
    ADD COLUMN IF NOT EXISTS meeting_reminder_text TEXT;
ALTER TABLE itinerary_clones_and_live
    ADD COLUMN IF NOT EXISTS meeting_reminder_at TIMESTAMPTZ;
