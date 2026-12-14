# Phase 2 source review fixes — 2026-12-12

## Scope and acceptance

Reviewer findings T011/T014: bind a historical source selection to its retained
Bronze snapshot, and prevent a changed administrative version from publishing
after Bronze committed but the SQL publication failed. Preserve idempotency,
existing serving/audit rows, immutable source identity and the approved source
boundaries. No external publication, shared task/spec edits, dependencies,
destructive commands or production service writes.

## Historical selection

`run_bronze_job(mode="backfill")` now returns `source_filter` containing
`source_name`, `province_code` (`ALL` allowed), `start_date` inclusive,
`end_date` exclusive, `source_snapshot_id` and sorted actual selected
`ingestion_ids`. Its `source_snapshots` still points to that retained snapshot;
downstream consumers must apply the selection before latest-per-source logic
and retain the filter in release evidence. Silver/Gold integration belongs to
the separate admin-pins owner; the root owner handles DAG/control transport and
serving scope preservation.

RED: `.venv/bin/python -m pytest tests/unit/test_ingestion_backfill.py -q`
failed with missing `source_filter`. GREEN: source/date/province exclusion,
inclusive/exclusive bounds and explicit empty selection pass. The live test
pins a snapshot with January, February and April source versions, selects the
100 January ingestion IDs and leaves exactly 110 Bronze rows after replay.

## Administrative version immutability

An optional `dataset_checksum` field (Iceberg field 12 and source contract)
persists the full dataset fingerprint, including legal reference/provenance,
with the first Bronze commit. Existing tables add the nullable column before
append. Under the existing source advisory lock, a retry compares committed
rows for that version against both the fingerprint and all canonical persisted
unit fields before any serving mutation. Legacy checksum-free rows retain full
canonical unit comparison. Geometry JSON object key order is normalized during
comparison; collection timestamps are excluded. Existing publication audit
fingerprints remain unchanged and repeated retries create no second audit.

RED: real PostgreSQL plus local Iceberg reproduced both renamed-commune and
changed-legal-reference retries being accepted after an injected SQL trigger
failure following the Bronze commit. The same focused command subsequently
passed both cases after the fix. An additional RED/GREEN regression caught an
equivalent legacy geometry JSON object being rejected after key reordering.

## Verification evidence

- `.venv/bin/python -m pytest tests/unit/test_ingestion_backfill.py tests/unit/test_ingestion_job.py tests/unit/test_admin_source_safety.py -q`
  — **14 passed**.
- `PHASE2_SOURCE_TEST_DSN='host=127.0.0.1 port=35433 user=phase2 dbname=phase2' .venv/bin/python -m pytest tests/integration/test_phase2_sources.py -q`
  — **5 passed**, real private disposable PostgreSQL/PostGIS and local PyIceberg
  SqlCatalog/Parquet. Each test creates a fresh `phase2_sources_*` schema; none
  drops schemas or touches user data. Covers Bronze failure preserving serving,
  100+5 incremental/replay/concurrent idempotency, actual post-Bronze SQL
  failure, same-version mismatch before serving, unchanged retry and audit
  immutability, additive legacy schema evolution and canonical legacy rows.
- `.venv/bin/ruff check pipelines/tripmind_de/admin_units_sync.py pipelines/tripmind_de/ingestion_job.py tests/unit/test_ingestion_backfill.py tests/integration/test_phase2_sources.py`
  — **All checks passed**.
- `git diff --check -- pipelines/tripmind_de/admin_units_sync.py pipelines/tripmind_de/ingestion_job.py pipelines/tripmind_de/lakehouse.py contracts/sources/admin_units_vn.contract.yaml`
  — exit 0; relevant hunks inspected. Baseline uncommitted Phase 2 changes were
  preserved. Each pytest invocation reports an upstream Pyparsing deprecation
  warning from PyIceberg.

The sandbox denied local TCP connections; the live test command succeeded with
the approved isolated-service escalation. Full-project verification is owned
by the root agent. Legacy Bronze without a dataset checksum or publication
audit cannot establish original legal/provenance fields that were never stored;
the persisted unit content is still enforced, and new commits bind all fields.
