-- =============================================================================
-- TripMind Data Platform - APP-4 (M6 Trip Budget VND & M8 Group Expense Zero-Sum)
-- Idempotent PostgreSQL DDL matching SRS v2.2.0-draft (FR-FIN-001, FR-FIN-002)
-- =============================================================================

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
