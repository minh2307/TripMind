-- Durable steward decisions. Reversible by dropping this new table only after export.
CREATE TABLE IF NOT EXISTS quarantine_reviews (
    quarantine_id UUID PRIMARY KEY,
    resolution VARCHAR(30) NOT NULL CHECK (resolution IN ('APPROVED_REPLAY', 'DISCARDED', 'REPLAYED')),
    corrected_bronze_json JSONB,
    correction_json JSONB,
    replay_ingestion_id UUID UNIQUE,
    reviewed_by UUID NOT NULL,
    note TEXT,
    reviewed_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    replayed_at TIMESTAMPTZ,
    replay_pipeline_run_id UUID,
    CHECK (resolution = 'DISCARDED' OR (corrected_bronze_json IS NOT NULL AND replay_ingestion_id IS NOT NULL))
);
