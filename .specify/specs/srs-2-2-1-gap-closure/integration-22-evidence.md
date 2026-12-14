# Remaining 22 integration cases — live verification

Scope: the nine integration modules not covered by the earlier 31-case live
record (`phase2-evidence.md`, `gold-phase2-evidence.md`,
`dq-phase2-evidence.md`, `finance-evidence.md`).

## Environment

Disposable stack, existing images only, data on tmpfs:

- PostgreSQL/PostGIS/pgvector `127.0.0.1:25432`, fresh `tripmind_e2e` database
  migrated with Alembic to `0005_pipeline_attempts`, then seeded by
  `python -m scripts.bootstrap_infra`.
- Redis `26379`, MinIO `29000`, Iceberg REST `28181`, Kafka `29092`.
- API served from the working tree with
  `uvicorn app.main:app --host 127.0.0.1 --port 28000`.

## Commands and results

Host venv (`.venv`, Python 3.12), 20 cases:

```bash
RUN_INTEGRATION_TESTS=1 FINANCE_TEST_DATABASE_URL="$DATABASE_URL" \
  .venv/bin/python -m pytest -q \
  tests/integration/test_attribute_parser_e2e.py \
  tests/integration/test_duckdb_spatial_e2e.py \
  tests/integration/test_osm_ingestion_e2e.py \
  tests/integration/test_pipeline_logging_e2e.py \
  tests/integration/test_sprint2_e2e.py \
  tests/integration/test_sprint3_finance_e2e.py \
  tests/integration/test_sprint5_rag_e2e.py \
  tests/integration/test_sprint6_trips_e2e.py \
  --deselect tests/integration/test_sprint2_e2e.py::test_tc_de_002_kafka_streaming_and_dlq_isolation
# 20 passed, 1 deselected in 32.12s
```

Airflow image (`tripmind-phase2-airflow:verify`, real Airflow 2.9.3 metadata DB
and DAG registration), 2 cases:

```bash
docker run --rm --network host -v "$PWD:/opt/tripmind:ro" -w /opt/tripmind \
  -e PYTHONPATH=/opt/tripmind \
  -e PATH=/opt/airflow/dbt-venv/bin:/home/airflow/.local/bin:/usr/local/bin:/usr/bin:/bin \
  -e AIRFLOW__CORE__DAGS_FOLDER=/opt/tripmind/pipelines/dags \
  -e AIRFLOW__CORE__LOAD_EXAMPLES=False \
  --env-file /tmp/opencode/tripmind-e2e/docker.env \
  --entrypoint /bin/bash tripmind-phase2-airflow:verify -c '
    airflow db migrate && airflow dags reserialize &&
    python -m pytest -q \
      tests/integration/test_sprint2_e2e.py::test_tc_de_002_kafka_streaming_and_dlq_isolation \
      tests/integration/test_sprint4_guide_affiliate_e2e.py'
# 2 passed in 19.82s
```

Combined: **22 of 22 cases passed**, 9 modules.

## Corrections required to get there

1. `pipelines/tripmind_de/kafka_microbatch.py`: the new schema-coercion block
   treated `click_id` as a UUID. The Kafka contract defines it as an opaque
   string (`clk_...`), so every affiliate click went to the DLQ. Removed
   `click_id` from the UUID-coercion tuple; UUID-typed fields stay coerced.
2. `tests/integration/test_attribute_parser_e2e.py`: the test expected two new
   Iceberg quarantine rows on every replay. Quarantine identity is now
   deterministic, so the second gate pass correctly re-detects two rejects but
   must not duplicate steward records. The test now asserts two rows on the
   first pass and zero new rows plus identical persisted IDs on replay.
3. `tests/integration/test_sprint5_rag_e2e.py`: resolving a random UUID used to
   return fabricated `RESOLVED`. The endpoint now requires a real record and
   returns the durable decision. The test seeds one real OPEN quarantine row,
   asserts `404 QUARANTINE_NOT_FOUND` for an unknown ID, resolves the real
   record (`DISCARDED`) and checks that replaying the same decision is
   byte-for-byte idempotent.

`make PYTHON=.venv/bin/python test-unit` after the fixes: **275 passed**.
Ruff on the touched files: clean.

## Not rerun here

The earlier 31 live integration cases and the 5 `tests/airflow` cases recorded
in `phase2-evidence.md` were not rerun in this environment and remain as
previously verified.
