# Execution ledger — T001–T008

Authorized 2026-12-11: implement T001–T008, required dependencies, regression-first,
then update task status only after verification. No commit/push/deployment requested.
Baseline HEAD 9bbbcdf; pre-existing .gitignore modifications/docs untracked preserved.

Ruling: use dedicated feat/srs221-safety branch in this checkout, preserving the
user's local ignored SRS/spec artifacts and installed toolchains; no worktree copy
or automatic dependency bootstrap. No destructive Git operations.
Ruling: independent file ownership permits parallel PII/auth/finance work; root
owns cross-suite fixtures, frontend harness and integration, T004 and task ledger.
Ruling: T049 is a necessary prerequisite for T005/T008 browser regressions; implement
the harness/gates as needed and only mark T049 complete if all its checks pass.

## Progress

- T001: complete — 13 focused PII/Kafka tests; retained feedback/telemetry covered.
- T002: complete — active Redis sessions/current DB role, logout/retry, production config.
- T003: complete — peer/user/B2B rate limits and error/CORS guards.
- T004: complete — trip ownership, common draft quota lock, token expiry/revocation.
- T005: complete — literal text popup; malicious-name browser regression.
- T006: complete — paid history, residual debt, idempotent replay/reopening contract.
- T007: complete — trip-serialized mutations, actual concurrent PostgreSQL checks/rollback.
- T008: complete — backend enum and progress at 79.99/80/85/100/125 percent.
- T049 dependency: complete — noninteractive lint/type/build/browser harness and CI job.

## Final evidence — 2026-12-12

| Command / gate | Observed result |
|---|---|
| `timeout 90s make PYTHON=.venv/bin/python verify test` | Ruff pass; 208 unit pass; contract validation pass (6 contracts,16 paths,5 Kafka schemas,8 star DDL); full 208 pass /35 skip; 2 upstream deprecation warnings. |
| `RUN_INTEGRATION_TESTS=1 MIGRATIONS_TEST_DATABASE_URL=<disposable-admin-url> timeout 100s .venv/bin/python -m pytest -q tests/integration/test_migrations_e2e.py --tb=short` | 12 pass on fresh fixture-owned databases. Upgrade/adoption/guarded downgrade preserve data; actual three-Planner quota race gives200/200/409, mixed ShareLink+Planner never exceeds2, live UUID/privacy/token expiry/revoke checked on real SQL. |
| Finance unit/integration commands in [finance-evidence.md](finance-evidence.md) | 8 unit +8 integration pass against dedicated PostgreSQL16/Redis and actual Uvicorn endpoint; paid/new expense, reopened merged amount, retries, concurrent totals, duplicate open debt and rollback verified. |
| `npm run lint`, `npm run typecheck`, `npm run build` from apps/web | All exit0; lint retains6 inherited image/font warnings. |
| `CI=true npm run test:e2e` from apps/web | 7 Chromium tests pass against fresh production build, no retries. Includes logout failure/retry and preserved token. |
| `git diff --check`, package-lock parity, baseline SQL check | Pass; protected sql/ history unchanged. User-owned root .gitignore edits retained. |

Evidence by scope: [PII](pii-evidence.md), [auth/rate](auth-evidence.md),
[Finance](finance-evidence.md), [frontend](frontend-evidence.md),
[independent review](review-evidence.md).

## Regression and review ledger

- T001 initial producer/DLQ regressions failed before fix. Review round1 expanded
  credential/JWT/IPv6 and retained feedback cases: 10 RED then12 GREEN. Retained
  telemetry query case RED then13 GREEN. Actual shared helper import in a minimal
  Airflow-layout package passes; Dockerfile copies the same helper, no duplicate.
- T002/T003 middleware regressions: 5 RED /21 prior pass, then29 auth tests pass.
  Production .env source-selection regression failed before correction, then passes.
  CORS on middleware401/429/503:3 RED then3 GREEN; all combined auth/quota/CORS38 pass
  before the final share-helper test was added. Docker Uvicorn access logs disabled
  to avoid recording raw IPs/share URLs.
- T004: original regressions5 RED /1 pass; first implementation6 GREEN. Review
  round1 found ShareLink as another draft creator: targeted lock regression RED,
  common trip-row transaction fix then7 GREEN. Real DB mixed-creator concurrency
  added to the12-case migration suite and passes.
- T005/T008: literal-markup and missing progress/color regressions failed against
  original production build; final browser cases pass. Thresholds above100 retain
  the real accessible percentage while capping visual width.
- T006/T007: baseline finance implementation reproduced4 failures in disposable
  DB: paid debt returned, lost concurrent totals, unique-category race and duplicate
  open debt. Fixed version passed. Review round1 found reopening could return a
  deleted row;2 regression cases RED then fixes preserve the reopened ID where a
  matching directed transfer remains, or explicitly return superseded_settlement_id.
  open_transfer_count is separate from the historical transfer_count.
- Independent final scoped review: T001–T008/T049 spec compliance and code quality
  pass; no remaining blocking findings. Test runs are recorded separately; reviewer
  did not repeat the implementation suites.

## Rulings and limits

- Ruling: live shares use an additive Alembic revision0002, seven-day expiry for
  new shares and seven days from migration for existing rows; this retains links
  temporarily while giving expiry semantics. Existing links no longer live forever.
  Apply `make PYTHON=.venv/bin/python migrate` before starting updated API code.
  Only disposable databases were migrated in this task, no production deployment.
- Ruling: all issued pre-session JWTs must log in again; no legacy token bypass.
  Redis security-check outages fail closed503, and frontend retains tokens for retry.
- Ruling: when reopened payment has no matching residual directed transfer, PATCH
  returns explicit superseded_settlement_id; client refreshes GET rather than using
  a fictitious persisted record. Same-pair reopening preserves ID and is replay-safe.
- Ruling: use existing Airflow/Kafka/API code and one stdlib PII implementation;
  malformed DLQ stores exact-byte SHA256 only. Replay requires authorized original
  source bytes; no existing Bronze data was rewritten or backfilled here.
- T049's hosted GitHub job is configured but unrun (no push authorized). Browser
  tests use API fixtures; actual backend data checks are separate PostgreSQL/Redis
  integration cases. Live Kafka/Iceberg and full Airflow image build were not run.
- Baseline and updated npm audits have the same3 runtime findings (MapLibre4.7.1,
  Next15.5.29/bundledPostCSS). No unrelated forced/major upgrades were performed.
  These advisories still need a separate dependency remediation/review.
- No commit/push/merge or external-document change. SRS and old completed feature
  ledgers stay unchanged; .specify artifacts remain locally ignored by Git.
- Stopped only the two containers created for this run after verification:
  tripmind-srs221-finance-redis and tripmind-srs221-finance-pg. No container/data
  deletion and no change to the pre-existing verification/application stack.

## Local commit authorization — 2026-12-12

User requested a local code commit after verification. Include this feature's
spec/task/evidence records, as with earlier scoped SDD commits; exclude the
pre-existing root .gitignore changes and docs/ tree. No push requested.
