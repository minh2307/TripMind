# Platform foundations: CROSS-09, CROSS-07, DE-1-05, DE-3-01, DE-5-01

Authorized by the user on 2026-12-11, including commits. Preserve the existing
working tree and protected SQL history. Build on CROSS-05 tooling.

## Design and scope

Use GitHub Actions for Python 3.12 verification and dbt compile. Introduce
Alembic over the existing PostgreSQL SQL baseline, with an explicit safe adoption
path for populated databases. Keep raw DDL immutable. Use the existing httpx,
watermark manager and PyIceberg writer for a bounded Overpass connector.
Use DuckDB's pinned spatial/httpfs/iceberg extensions for spatial processing and
native Iceberg reads; keep Iceberg writes on the existing PyIceberg path.
Repair the current Airflow Docker/import/configuration boundaries and exercise
the six existing DAGs on a disposable local test stack.

## Acceptance criteria

1. CROSS-09: workflow runs on push and pull_request with read-only permissions,
   concurrency cancellation, pinned Python and dependencies; Ruff, pytest,
   contract validation and dbt parse/compile failures fail CI. No live external
   API call or production database dependency in ordinary CI.
2. CROSS-07: Alembic upgrade/head and downgrade/base work on a new disposable
   PostGIS/pgvector database. A documented adoption operation preserves existing
   tables/data; destructive downgrade requires an explicit opt-in. URL comes
   from environment, and credentials never appear in logs or committed config.
3. DE-1-05: Overpass fetch is bounded by validated bbox and province code, honors
   registry ToS/rate limit before network, retries transient errors with backoff,
   preserves raw node/way/relation metadata and timestamps, and feeds the existing
   idempotent Bronze writer. Failed/partial responses do not advance watermark.
   CLI and Airflow can select live OSM; seed ingestion remains an explicit mode.
4. DE-3-01: DuckDB loads spatial/httpfs/iceberg, reads a real Iceberg metadata
   snapshot from MinIO, and runs actual geometry predicates correctly, including
   axis order/boundary cases. PyIceberg remains responsible for table commits.
   No unverified administrative geometry is fabricated.
5. DE-5-01: Docker Airflow runs LocalExecutor with bounded resource settings;
   metadata DB, application DB, MinIO/Iceberg and Kafka connections are verified;
   all six DAGs import without errors, UI health succeeds, and representative
   DAG tasks run against the disposable stack. DAG schedules remain paused until
   explicitly enabled; no automatic nationwide OSM harvest on startup.
6. New behavior gets regression tests observed failing before implementation.
   Run make verify, full pytest and focused live checks; record exact outcomes.
7. Commit focused, reviewed changes, including CROSS-05 and SDD records; leave
   the user's pre-existing .gitignore edits unstaged. No push or deployment.

## Out of scope

Wikidata/tourism connectors, full national harvest, complete commune geometry
dataset, GE suite implementation, API/UI changes and load/performance claims.
