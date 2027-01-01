# TripMind AI

Tourism data lakehouse with a FastAPI backend (`services/api`), Python data
pipelines (`pipelines`), dbt Gold models (`dbt`), Next.js web app (`apps/web`) and
Expo mobile app (`apps/mobile`).

## Python development

Use Python **3.12**, matching the API and test Docker images.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
make verify
```

`requirements-dev.txt` reuses the runtime pins from
`services/api/requirements.txt` and adds Ruff, dbt and Alembic. dbt Core and its DuckDB
adapter use matching 1.9.1 pins to avoid an implicit major-version upgrade.
With uv, the equivalent install is `uv pip install -r requirements-dev.txt`.

| Command | Checks |
| --- | --- |
| `make lint` | Ruff: backend, pipelines, DAGs, migrations, scripts and tests |
| `make test-unit` | Offline unit tests |
| `make validate-s1` | Data contracts, OpenAPI, Kafka schemas and baseline SQL |
| `make verify` | All three checks above |
| `make test` | All pytest suites; live integration tests skip by default |

Without activating `.venv`, use `make PYTHON=.venv/bin/python verify`.
Plain `pytest` also works from the repository root: `pyproject.toml` configures
test discovery and API/pipeline import paths. Airflow DAGs are linted locally;
their execution requires the orchestration Docker image.

## Live services and integration tests

```bash
make up
make duckdb-extensions
make bootstrap
RUN_INTEGRATION_TESTS=1 make test
```

Use disposable local services: bootstrap and integration tests write seed data,
database records, Iceberg tables and Kafka events. Configure service URLs and
credentials using `.env.example` and environment variables before running.
`make up-full` also starts the Airflow profile; `make logs` shows service logs.
Start the routing profile when testing real Valhalla routes:
`docker compose --profile routing up -d --build`.

To look around with trips, guide routes and inquiries already in place, run
`make sample-data`. Its places come from the nationwide province crawl described
below, so bootstrap alone is not enough; without them it stops and adds nothing.
It adds rows titled "(mẫu)" to the demo and guide accounts, can be run again
safely and refuses production.
`make sample-data-remove` deletes those rows, including edits made to them.

Sprint 1 validation allows later SQL migrations and Kafka schemas while requiring
the original deliverables. Its SQL check runs the Gold star schema in SQLite;
it is not a PostgreSQL/PostGIS/Iceberg migration or live E2E check.

## CI (CROSS-09)

`.github/workflows/ci.yml` runs on pushes and pull requests using Python 3.12,
read-only repository permissions and SHA-pinned actions. It runs `make verify`,
full pytest discovery and dbt parse/compile against a temporary DuckDB file.
The `frontend` job lints, builds and browser-tests `apps/web`. The `mobile` job type-checks
and unit-tests `apps/mobile`, checks its store configuration and that the embedded map
library is current, and bundles the app for Android and iOS; it makes no native build.
Live database/API tests remain opt-in. Superseded runs are cancelled.

## PostgreSQL migrations (CROSS-07)

Set `DATABASE_URL` through the environment before using Alembic. On a new empty
PostgreSQL database with PostGIS/pgvector available:

```bash
make migrate
make migration-status
```

The existing Docker init/bootstrap path installs raw SQL before Alembic. After
`make bootstrap`, explicitly adopt that complete schema instead:

```bash
python -m alembic -x adopt_existing=1 upgrade head
```

If adoption is refused only because revision 0004's columns (`serving_active`,
`release_id` and the `data_lineage_records` source columns) were added by hand, back
up the database first, then run `python -m alembic stamp 0001_operational_baseline`
and `make migrate`. Revision 0007 deletes old 384-dimension RAG chunks;
rebuild them afterwards with `POST /api/v1/ai/knowledge-sync` as an admin.

Adoption compares the populated schema to a temporary reference and preserves
rows. Partial or incompatible schemas are refused. Protected SQL 03–07 is
checksum-verified. Downgrade requires an explicit destructive opt-in and belongs
only on disposable databases; see [migrations/README.md](migrations/README.md).
Migration tests require `MIGRATIONS_TEST_DATABASE_URL` for a disposable server
whose role can create test databases; each fixture owns its random database.

## OSM ingestion (DE-1-05)

After registry/bootstrap setup, choose a current province and a bounded bbox:

```bash
make ingest-osm PROVINCE_CODE=48 BBOX=16.060,108.220,16.062,108.225
```

The CLI uses `python -m scripts.ingest_osm`. Coordinates are
`south,west,north,east`, inside Vietnam bounds, at most one degree per axis.
`OSM_OVERPASS_URL` can select an Overpass endpoint. The registry ToS/active gate
and current province check run before requests. A PostgreSQL advisory lock and
request audit enforce source pacing across batches/workers; retries respect
`Retry-After`. Errors, partial responses and oversized batches cannot advance
the watermark. Each bbox has its own watermark; raw node/way/relation identity,
timestamps and tags remain in Bronze, and replay keeps checksum deduplication.

This connector implements bounded Overpass queries, not a Geofabrik PBF parser or
an automatic national harvest. Province is an explicit ingestion assignment;
full administrative polygon mapping remains a separate task.

### Sequential province publication

The local nationwide run uses `scripts.crawl_provinces`, a separate reader for a
dated, checksum-verified public Geofabrik extract. Its optional operational reader
is pinned in `requirements-crawl.txt` and installed in an isolated target:

```bash
uv pip install --python .venv/bin/python --target .data/province-crawl/tools --no-deps -r requirements-crawl.txt
PYTHONPATH=.data/province-crawl/tools:. .venv/bin/python -m scripts.crawl_provinces
```

This continues the prepared queue in `.specify/specs/province-crawl-schedule/queue.json`.
The dated extract, checksum manifest, prepared records, per-province checkpoints
and logs stay under `.data/province-crawl/`. Run with `--prepare-only` to validate
the source without publication, or `--limit 1` for one pilot province. Omitting
the limit continues until every pending province is published and verified.
Only supported named POIs with complete referenced geometry are selected; exact
approved polygons determine assignment. Existing source approval, Bronze checksum
dedup, Silver quality checks, dbt tests and the default volume gate remain in force.
A failed stage retains its province/checkpoint and never advances the queue.
The completed Đà Nẵng baseline is retained. No denied Overpass endpoint is used.

## DuckDB Spatial (DE-3-01)

`make duckdb-extensions` installs the official signed `httpfs`, `spatial` and
`iceberg` binaries for DuckDB 1.1.3. Set `DUCKDB_EXTENSION_DIRECTORY` if a shared
cache is needed; use the same path at installation and runtime. Runtime does not
download extensions. Airflow preloads them during its image build.

Silver reads Bronze using native `iceberg_scan` against the catalog's exact
committed metadata URI. Geometry helpers use WGS84 longitude/latitude and can
include boundaries with `ST_Covers`. PyIceberg owns writes and commits because
this pinned DuckDB reader does not write Iceberg tables. No administrative
geometry is invented from bounding boxes.

## Silver hours and prices (DE-3-03)

Silver parses actual OSM `tags.opening_hours` and `tags.charge`, plus existing
portal `opening_hours_raw`, `{daily: ...}` / `{raw: ...}` envelopes and VND fields.
Hours JSON contains original `raw`, `timezone: Asia/Ho_Chi_Minh` and ordered
`rules` with weekday codes, open/closed state and clock intervals. Overnight
intervals have `ends_next_day: true`. Rules retain overrides in source order;
they are not an evaluated weekly calendar or an open-now API.

Supported hours include explicit `24/7`, daily clocks, weekday lists/ranges,
split intervals and `off`/`closed`. Unknown holidays, seasons, solar times,
comments or additional envelope keys make the entire hours value NULL.
This conservative subset follows the [OSM hours syntax](https://wiki.openstreetmap.org/wiki/Key:opening_hours).
Prices are exact nonnegative BIGINT VND, with consistent thousands grouping
and optional VND/đ/₫ notation. OSM [charge](https://wiki.openstreetmap.org/wiki/Key:charge)
requires explicit currency; foreign currencies, fractions, ranges, per-unit and
conditional fees remain NULL. Only explicit free labels or uncontradicted
OSM `fee=no` produce zero. Invalid typed normalized prices go to quarantine.
Missing/unparseable attributes stay NULL and prevent VERIFIED, even when a
source has `verified=true`; existing STALE precedence remains unchanged.

## Airflow (DE-5-01)

Phase 2 requires Alembic head `0005_pipeline_attempts` before starting the updated
API/DAGs (`make migrate`, or the explicit adoption command above for a legacy
baseline). Quarantine review, approved releases, cache retries and every task
attempt have durable PostgreSQL state.

Set `AIRFLOW_ADMIN_USER` and a nonempty `AIRFLOW_ADMIN_PASSWORD` in the Compose
environment, then run:

```bash
make up-full
make bootstrap
make airflow-connections
```

All published ports are bound to this machine (`127.0.0.1`). To let other devices reach the API, set
`API_BIND_ADDRESS=0.0.0.0` in `.env` together with a strong `JWT_SECRET_KEY`.

The UI is at `http://localhost:8080`. Six DAGs use LocalExecutor with parallelism
2 and one active run per DAG. New DAGs start paused. Bronze defaults to live OSM
and needs explicit `province_code` and `bbox` params; choose `mode=seed` for the
checked-in fixture and `source_name=ALL` to ingest each fixture source correctly.
Only successful Silver/dbt tasks trigger downstream publishing.

Airflow and dbt have separate Python environments because their protobuf pins
conflict. dbt logs/targets go to container `/tmp`; the project is mounted read-only.
Connections are registered idempotently and verified against PostGIS, Redis,
MinIO, Iceberg and Kafka. Kafka logs use the named data volume.

Kafka uses a bounded continuous drain with one active run and explicit offset
commit after Bronze, DLQ and idempotent Airflow action dispatch. Its DAG remains
paused until enabled explicitly. The hourly serving DAG also sweeps freshness
and retries cache invalidations without requiring new POI ingestion. Approved
corrections schedule an ordinary Silver/DQ replay through the same consumer.

## Approved sources and tested releases (Phase 2)

The default administrative asset is `pipelines/data/admin_units_vn_2026.json.gz`:
HDX COD-AB v01 geometry with the MIT v5.2.0 inventory/crosswalk. Attribution:
Cục Đo đạc, Bản đồ và Thông tin địa lý Việt Nam / FAO / OCHA HDX, CC BY-IGO 3.0;
no endorsement is implied. The inventory has 34 provinces and 3,321 communes;
four missing approved commune polygons are listed in
`pipelines/data/admin_geometry_report.json` and never synthesized from rectangles.
Validate the asset without publishing with `python -m scripts.sync_admin_units`.

Set `WIKIDATA_USER_AGENT` locally to `TripMindAI/0.1.0` plus a real contact URL or
`mailto:` address. `.env.example` deliberately contains a rejected placeholder.
Wikidata uses explicit Q IDs, at most 50 per request, CC0 structured metadata and
bounded retries including HTTP-200 `maxlag` responses. The two manual-only portals
remain blocked for automated ingestion; bootstrap skips their unapproved seeds.

```bash
python -m scripts.ingest_sources --mode wikidata --source-name WIKIDATA_WIKIPEDIA --province-code 48 --entity-ids Q132529
python -m scripts.ingest_sources --mode backfill --source-name OSM_OVERPASS_GEOFABRIK --province-code 48 --start-date 2026-12-01 --end-date 2026-12-02 --source-snapshot-id "$BRONZE_SNAPSHOT_ID"
python -m scripts.gold_release query --table gold.dim_destination --release-id "$RELEASE_ID"
python -m scripts.gold_release restore --release-id "$RELEASE_ID"
```

Backfills select retained Bronze versions in `[start_date,end_date)` and retain
their exact selection in DQ/release evidence. Scoped historical outputs are
query-only; they cannot replace nationwide serving. Gold builds require pinned
source/Silver snapshots and actual DQ/schema/dbt/volume evidence. Publication and
restore switch the approved release pointer and serving rows atomically; Gold
readers use the manifest's immutable snapshots, without rewinding mutable table
heads. Restore and ingestion commands write to the configured services.

For isolated checks, use the additional Compose file (Compose 2.24.4+):

```bash
docker compose -p tripmind-verify --env-file .env \
  -f docker-compose.yml -f docker/compose.verify.yml \
  --profile orchestration up -d --build
```

It uses separate named volumes/container names and loopback ports 15432, 16379,
19000, 18181, 19092, 18000 and 18080. Host CLI tests must use those host endpoints;
container jobs use Compose service DNS. Provide real local credentials in the
untracked env file; do not commit it. DAG integrity tests run inside Airflow:

```bash
docker exec -w /opt/tripmind tripmind-verify-airflow \
  python -m pytest -q tests/airflow/test_dags.py -o cache_dir=/tmp/pytest-cache
```

## Pipeline logging and metrics (CROSS-08)

Processing jobs emit JSON lifecycle events to **stderr**, preserving CLI result
JSON on stdout. Each event has a UTC timestamp, level, job, `pipeline_run_id` and
`trace_id`. Completion/failure adds `duration_ms`; successful results contribute
only explicitly allowed numeric counters. JSON failure events contain the error class,
never exception text, traceback, source payloads or credentials.

Nested processing calls share a trace and have separate run IDs. Bronze, Silver
and serving reuse their existing database run IDs. Other jobs receive logging
IDs without creating extra database audit rows. Context resets after each call
and stays separate across threads. The helper uses the standard library and
leaves root/Airflow logger handlers intact.

For example, a Bronze completion contains these fields (IDs omitted here):

```json
{"event":"pipeline_completed","job":"dag_bronze_ingestion_incremental","duration_ms":12.5,"metrics":{"records_in":3,"records_inserted_iceberg":2}}
```

This is lifecycle/count telemetry, not a Prometheus service or distributed
tracing between separate DAG runs. Airflow and third-party logs retain their
native formatting. Run focused tests with
`python -m pytest -q tests/unit/test_pipeline_logging.py`; live checks are in
`tests/integration/test_pipeline_logging_e2e.py`.

## API sessions and safety checks (SRS 2.2.1)

Login and signup register a Redis session before returning a usable JWT. Every
Bearer resolver checks the active session and the user's current status/role.
Existing tokens issued without a registered session require a new login.
`POST /api/v1/auth/logout` revokes the current session; the web client retains its
token for retry when revocation fails. Redis security-check failures return 503.

Rate limits use 60-second windows. Configure `LOGIN_RATE_LIMIT_RPM` (10),
`SIGNUP_RATE_LIMIT_RPM` (5), `FEEDBACK_RATE_LIMIT_RPM` (30),
`PUBLIC_RATE_LIMIT_RPM` (120), and `BEARER_RATE_LIMIT_RPM` (180). Peer keys are
HMAC hashes, and Bearer limits apply per user across sessions. Configure trusted
proxies at Uvicorn; the application does not trust arbitrary forwarded headers.
The API Docker command disables access logs to avoid logging IPs/share tokens.
Production requires explicit non-development credentials from runtime environment
variables or secret files; validation errors suppress their values.

Before starting the updated API against an existing database, apply migrations
with `make PYTHON=.venv/bin/python migrate`. Revision `0002_live_share_lifetime`
adds expiry (seven days from creation/migration) and revocation to live links.
The owner, creator or admin can revoke one with
`DELETE /api/v1/guide/live-itineraries/{id}/share`. UUID reads require access;
public token reads return 410 when expired or revoked. Baseline SQL is unchanged.

Feedback is sanitized through nested arrays and again at Kafka-to-Bronze ingest.
Rejected DLQ payloads contain a SHA-256 fingerprint instead of private raw data.
Replaying one requires authorized access to the original Kafka/source bytes and
matching that fingerprint; the fingerprint itself cannot reconstruct the data.

Frontend checks run from `apps/web` (Node 24.22.2 matches CI):

```bash
npm ci
npm run lint
npm run typecheck
npm run build
npx playwright install chromium
npm run test:e2e
```

Trip covers and place photos come from `apps/web/src/lib/placePhotos.ts`, a list checked by a person. The first
Unsplash result is often another place, so list candidates with `scripts/find_place_photos.py`
(`UNSPLASH_ACCESS_KEY` in `.env`), look at them, then add the right one.

Browser tests start a production server on port 3100. API fixtures cover public
entry, role routing, trip editing and sharing, offline reload, finance, guide,
affiliate, knowledge citations and Data Portal export/review.

The real-stack browser smoke is opt-in. Configure a disposable API on a loopback
HTTP origin, allow `http://127.0.0.1:3100` in its CORS origins, and publish an
approved fixture release with at least three Gold POIs and the 34-province
scorecard. Set `TRIPMIND_E2E_API_URL` and the seeded account variables
`TRIPMIND_E2E_<ROLE>_EMAIL` and `TRIPMIND_E2E_<ROLE>_PASSWORD` for `TRAVELER`,
`TOUR_GUIDE`, and `DATA_ADMIN`. The test creates a trip and a share link in the
disposable API.

```bash
NEXT_PUBLIC_API_URL="$TRIPMIND_E2E_API_URL" npm run build
TRIPMIND_E2E_DISPOSABLE=1 npm run test:e2e -- tests/disposable-stack.spec.ts
```

Live finance and migration/concurrency tests require the disposable services in
the verification section above. The default `make verify test` stays offline.

When the FastAPI surface changes, regenerate the checked-in OpenAPI contract
with `python scripts/validate_sprint1.py --refresh-openapi`, then run
`make validate-s1` to check it for runtime drift.

## Mobile app

`apps/mobile` is the iOS and Android app for travelers (Expo, one TypeScript codebase). Its checks
run from that folder: `npm run typecheck`, `npm test` and `npm run check:store`. See
`apps/mobile/README.md` to run it and `apps/mobile/STORE_SUBMISSION.md` for the store release steps.

Two API endpoints exist for the store rules: `DELETE /api/v1/auth/me` deletes the signed-in
account and its data after a password check, and `POST /api/v1/ai/answer-reports` records a report
about an AI answer in `audit_logs`. The web app serves `/privacy`, `/terms` and `/account/delete`.

## Scope and project rules

Read `AGENTS.md` and the scoped rules under `sql/` before changing code or DDL.
The SRS lives in `docs/SRS.md`. SDD records live in
`.specify/specs/cross-05-python-tooling/` and
`.specify/specs/platform-foundations/`, plus
`.specify/specs/cross-08-observability/`. `.specify/` is ignored by default;
these task-specific records are explicitly included in the implementation commits.

### Daily destination source research

`dag_destination_research` defaults to free direct public-source collection at **03:00 Asia/Ho_Chi_Minh daily**. It uses saved source URLs, RSS/Atom and same-host sitemaps without Brave credentials, an agent or an LLM. Only descriptions passing the existing evidence/data gates publish; conflict holds and interrupted publication checkpoints survive retries and restarts.

See [Free collection, Airflow activation, standalone Python and recovery](docs/operations/destination-research.md).
