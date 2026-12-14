# T015/T016 DQ and stewardship evidence — 2026-12-12

## Implemented behavior

- Real Great Expectations 1.3.14 executes the Silver contract rules. Python 3.12 package resolution preserved existing Pydantic/jsonschema/PyArrow pins. Runtime and Airflow image requirements include GE; ephemeral contexts disable analytics before initialization.
- Every Bronze field is checked before parsing/collapse, including UUIDs, timestamps, JSON object shape, numeric finiteness and rejecting bool coordinates. Silver validates all contract columns, types, nullability, enums, ranges and uniqueness, plus actual persisted Iceberg field types/required flags.
- Failure ratio uses newest source identities and the contract's existing 0.30 threshold. A 9/10 failing batch writes quarantine/failure evidence and retains all three previous Silver data snapshots. Exactly 3/10 is allowed. DQ `passed` follows the executed gates.
- Source snapshot input rejects missing IDs/`latest` and reads the exact committed Bronze snapshot. Each Silver output snapshot is captured from its own commit handle; an injected concurrent B commit cannot substitute B for A in returned evidence. DQ/schema evidence binds exact source and Silver snapshots.
- Stable quarantine UUIDs derive from source/record/checksum. New additive SQL08 and Alembic0003 persist decision, reviewed actor/time, correction, replay identity and completion. Admin authorization and existence checks precede mutation; unknown UUID returns404, incompatible retries409, malformed correction400, storage failure503. Approval and audit are transactional/idempotent.
- APPROVED_REPLAY is an honest durable queue state. Reviewed correction preserves source identity, enters Bronze once, and traverses ordinary schema/geometry/GE/DQ gates before REPLAYED. Bad approved correction stays pending after failed DQ and cannot reach Silver/Gold. Discarded/replayed records stay out of the open queue.
- Ingested feedback joins the same queue by stable event ID. Its correction resolves the exact primary-source ingestion mapping. `schedule_approved_replays` lazily dispatches deterministic unpinned Silver actions without needing another POI batch; root owns continuous-drain integration.
- Data Portal has a per-record correction editor and reports queued replay truthfully. API Docker copies the pipeline package needed by its pure correction helper. Coverage excludes retired serving destinations.

## Fail-first evidence

1. `.venv/bin/python -m pytest tests/unit/test_silver_dq_gate.py -q` initially: **7 failed**, including 9/10 candidate erroneously replacing Silver, invalid Bronze scalar types accepted, and missing real GE/schema functions.
2. Executing the protected Git HEAD analytics resolver with a nonexistent UUID failed the regression assertion: baseline returned `RESOLVED` without existence/state checks. Current direct regression returns404.
3. `npm run test:e2e -- tests/quarantine.spec.ts` on the prior production build failed waiting for the absent correction editor. After scoped form implementation/build: **1 passed**.
4. Steward scheduler regression initially failed importing the absent helper, then passed with deterministic retry identities and propagated scheduler failure.

## Executed checks

- `.venv/bin/python -m pytest tests/unit/test_silver_dq_gate.py tests/unit/test_quarantine_review.py tests/unit/test_silver_current_state.py -q`: **17 passed in3.86s**, including the scheduler regression. Existing T010 rename/move/alias/history assertions preserved.
- `DUCKDB_EXTENSION_DIRECTORY=/tmp/tripmind-phase2-duckdb PHASE2_DQ_DSN=postgresql://phase2@127.0.0.1:35433/phase2 timeout 120 .venv/bin/python -m pytest tests/integration/test_phase2_quarantine_replay.py -q`: **4 passed in13.65s**. Real disposable PostgreSQL schemas, real local PyIceberg SqlCatalog and Parquet commits, actual installed DuckDB spatial predicates, real TestClient HTTP/RBAC, and actual dbt run/test into Gold. Test data uses an explicitly labeled small geometry fixture; this does not certify national polygons.
- `timeout 90 .venv/bin/python -m pytest tests/unit/test_pii_and_contracts.py tests/unit/test_rag_m9.py -q`: **6 passed in1.10s**; old fake-success quarantine assertion now correctly expects missing-record404.
- `.venv/bin/python -m pip check`: **No broken requirements found**.
- Scoped Ruff command covering changed Python modules/tests/migration: **All checks passed**.
- `npm --prefix apps/web run typecheck`: **passed**.
- `cd apps/web && timeout 180 npm run build`: **passed**; existing custom-font/image/workspace-root warnings remain.
- `cd apps/web && timeout 60 npm run test:e2e -- tests/quarantine.spec.ts`: **1 passed in1.6s**, actual Chromium rendering and reviewed JSON POST assertion.
- Reviewed changed hunks and source/replay interfaces. Root owns final combined verification, Airflow image build/DAG execution and scheduled-drain call wiring; this evidence does not claim those checks independently.

## Scope limits

No production writes, deployment, commits, destructive cleanup, national-data readiness or performance/SLO certification. Scratch schemas remain for inspection. Administrative geometry currently resolves the approved current DB geometry; historical administrative-version pinning belongs to coordinated source/release work. Full exports/Data Portal analytics outside the queue remain separate tasks under AC09.
