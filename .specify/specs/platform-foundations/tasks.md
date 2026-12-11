# Platform foundations execution ledger

- [x] User authorized all five tasks, SDD and commits.
- [x] CROSS-09: CI implemented and commands verified.
- [x] CROSS-07: migration round-trip and adoption verified.
- [x] DE-1-05: live connector and failure/idempotency behavior verified.
- [x] DE-3-01: actual DuckDB spatial and Iceberg checks verified.
- [x] DE-5-01: Airflow UI, imports, connections and task execution verified.
- [x] Final review, full verification and focused commits.

Ruling: independent file ownership allows parallel CI/migration/spatial work.
Root agent owns shared requirements/Makefile/README, OSM and Airflow integration.

## Observed verification

- `make PYTHON=.venv/bin/python verify test`: Ruff clean, 68 unit tests pass,
  Sprint 1 validation passes (6 contracts, 16 paths, 5 Kafka schemas, 8 Gold
  tables); ordinary full discovery reports 68 passed / 24 skipped.
- CI workflow's exact dbt block ran locally: parse and compile succeed for
  10 models, 48 dbt tests and 9 sources without live services. GitHub-hosted
  execution awaits a push; no push or PR creation was authorized.
- Migration tests: 16 unit and 11 live PostgreSQL cases pass, including CLI
  current/head/base, guarded downgrade, populated adoption, incompatible-schema
  refusal and external-dependency rollback. Original SQL checksums unchanged.
- Native spatial tests: 12 unit and 2 live cases pass with real signed DuckDB
  1.1.3 extensions. MinIO append/overwrite followed by native Iceberg scan reads
  the current snapshot and excludes obsolete Parquet rows.
- OSM CLI `python -m scripts.ingest_osm --province-code 48
  --bbox 16.060,108.220,16.062,108.225` fetched and committed 22 real POIs.
  A later real request received 502 after bounded retries; no success was claimed
  for that attempt. Deterministic HTTP responses against real PostGIS/Iceberg
  prove replay inserts zero duplicates, failed fetch preserves watermark, and
  persisted timing enforces the registry RPM across separate connector objects.
- Full live suite used the private disposable endpoints in
  `/tmp/tripmind-live.env`, with RUN_INTEGRATION_TESTS=1 and a migration admin URL.
  First run: 89 passed, 2 failed because the shell PATH lacked the dbt executable,
  1 skipped (host has no Airflow). After activating `.venv` and assigning writable
  DBT_LOG_PATH/DBT_TARGET_PATH, the two affected tests pass (136.05 seconds).
  Across the runs, all 68 unit and 23 integration cases pass.
- Airflow image builds; its `python -m pip check` reports no broken requirements.
  dbt uses an isolated venv to avoid the Airflow OpenTelemetry/protobuf conflict;
  fsspec/s3fs pins preserve the base image's GCS-provider compatibility.
- `python -m scripts.configure_airflow_connections` inside Airflow verifies real
  PostGIS, Redis, MinIO, Iceberg and Kafka clients plus Connection lookup.
- HTTP `/health`: 200, metadatabase healthy, scheduler healthy.
- Inside Airflow: `python -m pytest -q tests/airflow/test_dags.py
  -o cache_dir=/tmp/pytest-cache`: 3 passed; all six DAGs import without errors.
- Actual `airflow tasks test <dag> <processing-task> 2026-12-11T00:00:00+00:00`
  succeeds for admin sync, explicit seed ingestion (ALL sources), Kafka microbatch,
  Silver/native Iceberg read, dbt Gold and PostGIS serving sync. dbt task passes
  all 48 data tests; final serving sync publishes 30 destinations.
- A manually triggered admin DAG also completes through the real scheduler and
  LocalExecutor. Only this schedule-free DAG was temporarily unpaused for the
  check, and it was paused again in a finally block.
- Final independent review found no remaining P1/P2 issues. Reviewer also ran
  43 focused unit tests and Ruff successfully. `git diff --check` is clean.

## Preservation and remaining scope

All live checks use the separate `tripmind-verify` Compose project and loopback
ports; no pre-existing user service/database was repurposed. The user's changing
`.gitignore` and pre-existing `docs/` files stay outside these commits. No original
SQL file was edited. No Google Doc/Sheet write, push or deployment occurred.
Upstream deprecation warnings remain. Full national harvest, Geofabrik parsing,
commune polygon datasets and administrative spatial mapping remain outside this
five-task slice. DAG schedules remain paused until explicitly run.

## Commits

- `60d5a79`: Python tooling, CI, safe Alembic baseline and CROSS-05 SDD records.
- `1e88dd7`: OSM connector, scoped watermark/rate audit and native DuckDB reads.
- Final Airflow commit also includes this spec/plan/evidence record.
