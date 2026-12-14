-- Keep referenced POIs as inactive tombstones while publishing an exact release atomically.
ALTER TABLE destinations ADD COLUMN IF NOT EXISTS serving_active BOOLEAN NOT NULL DEFAULT TRUE;
ALTER TABLE destinations ADD COLUMN IF NOT EXISTS release_id TEXT;
ALTER TABLE data_lineage_records ADD COLUMN IF NOT EXISTS release_id TEXT;
ALTER TABLE data_lineage_records ADD COLUMN IF NOT EXISTS bronze_snapshot_id BIGINT;
ALTER TABLE data_lineage_records ADD COLUMN IF NOT EXISTS bronze_ingestion_id TEXT;
ALTER TABLE data_lineage_records ADD COLUMN IF NOT EXISTS source_name TEXT;
ALTER TABLE data_lineage_records ADD COLUMN IF NOT EXISTS source_record_id TEXT;
CREATE TABLE IF NOT EXISTS gold_publication (
    singleton BOOLEAN PRIMARY KEY DEFAULT TRUE CHECK (singleton),
    release_id TEXT NOT NULL,
    pipeline_run_id UUID NOT NULL REFERENCES pipeline_runs(id),
    published_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE TABLE IF NOT EXISTS gold_cache_invalidations (
    release_id TEXT PRIMARY KEY,
    pipeline_run_id UUID NOT NULL REFERENCES pipeline_runs(id),
    status TEXT NOT NULL CHECK (status IN ('PENDING','SUCCESS')),
    attempts INTEGER NOT NULL DEFAULT 0,
    last_error_type TEXT,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
