# Phase 2 completion evidence — 2026-12-12

Scope: T009–T023, following D04 approved in this chat. Changes remain local;
no commit, push, production migration, deployment, external document edit or
automatic nationwide crawl. User-owned `.gitignore` edits and `docs/` preserved.

## Implemented and checked

- T009/T020/T021/T022: immutable, snapshot-bound tested manifests; actual GE,
  schema, dbt and volume evidence; all ten Gold marts/history; approved publication,
  atomic pointer/serving rollback, lineage, cache retry and scheduled freshness.
  See [Gold evidence](gold-phase2-evidence.md) and [review fixes](review-admin-pin-fixes.md).
- T010: newest source version precedes dedup; canonical IDs survive rename/move;
  descriptions, aliases and mapping history remain; deleted optional attributes
  are not resurrected. Actual local Iceberg regression and parser tests pass.
- T011–T014: Bronze-before-serving SCD2, committed version checksum and safe
  replay/concurrency; approved HDX/NSO asset with exact polygon joins; bounded
  Wikidata connector; manual-only portal rejection; historical source selection
  retained through Silver/evidence/DAG metadata. See [source review fixes](review-source-fixes.md).
- T015/T016: actual Great Expectations 1.3.14 and full schema/batch gate; durable
  steward decisions, corrected replay exactly once through DQ/Gold, truthful UI
  queue state. See [DQ evidence](dq-phase2-evidence.md).
- T017/T018/T019: guarded Kafka format/storage conversion; deterministic DLQ
  record IDs and all-replica ACK; offset commit after durable writes/actions;
  bounded continuous four-topic drain, deterministic Airflow actions and metrics
  refresh; feedback ACK only after publish confirmation, retry identity and
  bounded background search telemetry. Browser and real broker faults checked.
- T023: six bounded DAGs, snapshot/date/filter/run propagation, unique followup
  IDs, per-run dbt workspace, persisted attempt history and failure alerts.
  Actual Airflow TaskInstance fails on broker outage, retries successfully and
  preserves both PostgreSQL attempt records; scoped historical runs do not
  trigger nationwide publication. DAG schedules remain paused.

## Final verification

Logs are in `check-logs/` beneath this feature directory.

| Command / runtime check | Observed result |
|---|---|
| `timeout 100s make PYTHON=.venv/bin/python verify test` | Ruff pass; **275 unit passed**; contract/OpenAPI/Kafka/SQL validation pass; full discovery **275 passed / 55 skipped**. |
| Dedicated `PHASE2_*` endpoints + `pytest -q -s tests/integration/test_phase2_control.py tests/integration/test_phase2_events.py tests/integration/test_phase2_sources.py tests/integration/test_phase2_admin_geometry.py` | **10 passed**: actual PostgreSQL/Kafka, local durable Iceberg, native predicates over the real national asset, source faults/concurrency, retired POI visibility. |
| `DUCKDB_EXTENSION_DIRECTORY=... GOLD_PHASE2_DATABASE_URL=... PHASE2_DQ_DSN=... timeout 180s .venv/bin/python -m pytest -q tests/integration/test_gold_release_phase2.py tests/integration/test_phase2_quarantine_replay.py` | **9 passed**, 177.52s: actual GE/dbt/PostgreSQL/Iceberg, A/B/admin pins, query and restore CLI, failure rollback, volume boundaries, corrected replay, two-tier/missing geometry, poisoned heads. |
| `RUN_INTEGRATION_TESTS=1 MIGRATIONS_TEST_DATABASE_URL=... pytest -q tests/integration/test_migrations_e2e.py` | **12 passed**: new head 0005, guarded fixture-only round trip, adoption and preservation. No user database removed. |
| Image Airflow: `python -m pip check`, `airflow db migrate`, `pytest -q tests/airflow` | **5 passed**, 11.90s; real metastore, PostgreSQL/Kafka and Iceberg REST/MinIO fixture. |
| `npm run build`, `npm run test:e2e` in `apps/web` | Build pass; **9 Chromium tests passed**, including feedback retry and quarantine correction. |
| Airflow/API Docker builds; API image `pip check` + actual factory/helper import | Both builds pass; **No broken requirements found**, API imports pass. |
| `python -m scripts.sync_admin_units` | Version `2026.09.20-hdx01-nso5.2`: **34 provinces / 3,321 communes / 4 missing geometries**, exact checksum emitted. No publication requested. |
| `git diff --check`, protected SQL checksum tests | Pass; baseline SQL03–07 unchanged. |

Small defined Kafka fixture (10 feedback + search + affiliate + trigger + two
poison messages, one producer/consumer, induced crash/restart) reached Bronze in
0.478s in the first measured run. This is evidence for that workload, not a
large-load or nationwide SLO claim. Default full discovery's 55 skips are explicit
opt-in checks; the targeted live cases above were enabled separately. Legacy live
API/Valhalla suites and hosted GitHub CI were not all run.

## Review corrections and constraints

Independent review reproduced four defects: downstream backfill selection,
same-version retry after Bronze commit/SQL failure, live admin reads despite
pins, and partial multi-table physical restore. All have fail-first regressions
and fixes. Its followup found removed administrative codes being resurrected;
`test_pinned_admin_history.py` failed on that behavior, then passed after currentness
and intervals were derived from full dataset version membership. This last
small fix was reviewed by root and included in the final suites above.

Restore now switches one approved release pointer and serving transaction;
Gold contents are read through the pinned historical manifest. Mutable table
heads are not rewound individually. Builds merge history from a complete approved
manifest, so partial/unapproved heads cannot contaminate another release.

Scoped backfills are historical/query-only and cannot replace nationwide serving.
A national-volume gate can still reject a small historical Gold candidate;
selected Bronze/Silver contents remain queryable. Four current communes lack
approved geometry: Nà Bủng, Na Mèo, Hoàng Sa and Trường Sa. They remain explicit
gaps/quarantine; no rectangle, fuzzy code or invented polygon fills them. D01's
freshness/retention policy remains configurable, not an official production policy.

The requested live Wikidata call used `WIKIDATA_USER_AGENT` from environment with
the project's public repository contact. Wikimedia returned HTTP200 `maxlag`
(observed lag 18.57s, Retry-After5); the connector obeyed bounded retries and
rejected the incomplete batch. No live ingestion success is claimed. Offline
HTTP/rate/ToS/revision/replay tests pass; `.env.example` has only a rejected
placeholder, and source code contains no real contact.

Existing legacy Bronze admin snapshots cannot prove legal/provenance metadata
never stored in them; stored canonical fields are checked and all new versions
persist a full dataset checksum before publication.

The root filesystem had only about609MB available during final checks. MinIO
correctly refused disk writes (507); the final REST fixture used a separate
1GiB-capacity tmpfs in RAM and passed. No disk data/images/cache were deleted.
Only task-owned verification containers are stopped after checks; their persistent
data is retained, except the explicitly temporary RAM fixture.
