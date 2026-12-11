# Platform Foundations Implementation Plan

**Goal:** Complete five foundation tasks with executable verification.
**Architecture:** Reuse existing DDL, Bronze ingestion, PyIceberg and six DAGs.
**Stack:** Python 3.12, GitHub Actions, Alembic, PostgreSQL/PostGIS/pgvector,
httpx/Overpass, DuckDB 1.1.3 extensions, Airflow 2.9.3 LocalExecutor.
**Spec:** [spec.md](spec.md)

## Global constraints

No existing SQL edits or user-change overwrite. No production DB or nationwide
crawl. Credentials only through environment. Preserve CROSS-05. Commit by scope.

## Tasks

- [x] Capture baseline and isolated test infrastructure availability.
- [x] CROSS-09: `.github/workflows/ci.yml` plus any minimal dbt compilation helper;
  run each workflow command locally, including dbt compile against disposable data.
- [x] CROSS-07: `alembic.ini`, `migrations/`, unit and disposable database tests;
  fail first, implement upgrade/downgrade/adoption guards, verify preserved rows.
- [x] DE-3-01: `pipelines/tripmind_de/duckdb_spatial.py`, unit/integration tests;
  load pinned extensions and verify real spatial/Iceberg reads. Keep writer reuse.
- [x] DE-1-05: OSM connector + CLI + tests; verify gate, bbox, retries, pagination
  limitations, timestamps, raw payload and unchanged watermark after failed fetch.
- [x] DE-5-01: wire imports/mounts/dependencies/Connections, bounded LocalExecutor,
  DAG integrity tests and disposable Docker stack; verify UI and representative
  task execution. Integrate live OSM as an explicit parameterized run mode.
- [x] Document commands and limitations; review all diffs, run full verification,
  commit CROSS-05 and each reviewed foundation group separately.

## Review focus

Existing populated databases must not be stamped on partial/incompatible schemas.
Overpass partial results must never be committed as a successful complete batch.
Watermark scope must not skip unsampled areas when bbox changes.
DuckDB must read one consistent Iceberg snapshot, not a stale Parquet glob.
Airflow must import the same package layout as CLI and run with DB/API deps intact.
