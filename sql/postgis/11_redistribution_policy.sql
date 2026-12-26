-- Track redistribution_policy for Gold sources and operational destinations (FR-API-002 / BRL-API-002).
ALTER TABLE data_sources
    ADD COLUMN IF NOT EXISTS redistribution_policy VARCHAR(30) NOT NULL DEFAULT 'PUBLIC_OK'
    CHECK (redistribution_policy IN ('PUBLIC_OK', 'ATTRIBUTION_REQUIRED', 'INTERNAL_ONLY'));

ALTER TABLE destinations
    ADD COLUMN IF NOT EXISTS redistribution_policy VARCHAR(30) NOT NULL DEFAULT 'PUBLIC_OK'
    CHECK (redistribution_policy IN ('PUBLIC_OK', 'ATTRIBUTION_REQUIRED', 'INTERNAL_ONLY'));
