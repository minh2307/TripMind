-- Append-only task attempts and safe run metadata; original baseline stays immutable.
CREATE TABLE IF NOT EXISTS pipeline_attempts (
    id UUID PRIMARY KEY,
    run_id UUID NOT NULL,
    dag_id TEXT NOT NULL,
    airflow_run_id TEXT NOT NULL,
    task_id TEXT NOT NULL,
    attempt INTEGER NOT NULL CHECK (attempt > 0),
    status TEXT NOT NULL CHECK (status IN ('RUNNING', 'SUCCESS', 'FAILED')),
    processing_date DATE NOT NULL,
    metadata_json JSONB NOT NULL,
    started_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    finished_at TIMESTAMPTZ,
    error_type TEXT,
    UNIQUE (dag_id, airflow_run_id, task_id, attempt)
);
CREATE INDEX IF NOT EXISTS idx_pipeline_attempts_run ON pipeline_attempts(run_id, started_at);
