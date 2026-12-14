# Phase 2 execution — 2026-12-12

User authorized continuing Phase 2 (T009–T023). Baseline 5a1923b on
feat/srs221-safety; preserve pre-existing .gitignore edits and untracked docs/.
Continue in the existing feature checkout to retain local ignored SDD artifacts.
No commit, push, deployment, national crawl or destructive operation requested.

## Scope and sequence

Implement dependency-ready T009, T010, T011, T017, T018 and T019. Follow the
existing spec/plan/AC04,06,07,10. Regression tests first, then focused checks,
real entrypoints/integration where available, full verify/test and diff review.
T012/T013 require the user's D04 approved geometry/source decision, requested
asynchronously. T014–T016 and T020–T023 retain their explicit dependencies;
never substitute invented geometry or mark dependent work complete.

- T009: immutable source/Silver/Gold snapshot manifest and complete gate evidence;
  A/B isolation contract. Runtime serving switch belongs to T021.
- T010: latest source identity before dedup, persistent canonical mapping,
  descriptions and alias/source history; preserve attribute parser behavior.
- T011: immutable admin version content, ordered SCD2 history and alias carryover;
  source gate and Bronze commit before publishing serving metadata.
- T017: guarded UUID/date conversion, deterministic Kafka record DLQ identity,
  durable producer ACK and safe restart/offset order.
- T018: bounded continuous drain, four topics, durable idempotent trigger action,
  lag and explicitly measured workload. Do not claim SLA without measurement.
- T019: feedback returns 202 only after durable Kafka ACK; bounded background
  telemetry queue, PII-safe payloads and retryable feedback failure.

## Evidence

Each task stays open until its full acceptance is verified.

Ruling: user approved D04 in this chat on 2026-12-12; implement T012–T014 with
the exact HDX/NSO/version/license and manual-only portal boundaries recorded in
spec.md. Parallel domain ownership is now source/admin (T011–T014), Gold release
(T009/T020–T022), DQ/quarantine (T015/T016), and root Kafka/API/DAG integration.
Migration chain: 0003 quarantine, 0004 release, 0005 attempt history. No merged
SQL history is edited. GE is necessary for T015 and pinned in runtime requirements.

- Baseline `timeout 90s make PYTHON=.venv/bin/python verify test` (outside
  sandbox for TestClient): 215 unit pass, 215 full pass/35 skip after T017
  regressions/fix, lint and contracts pass; 2 upstream warnings.
- T017 regression: 6 fail/1 pass before fix, then 10 Kafka/PII pass using
  actual local PyIceberg SqlCatalog snapshots, deterministic DLQ identity,
  interrupted offset commit and failed-DLQ no-commit boundaries.
- T019 API regression: initial six failures; corrected cache fixture reproduced
  real broker-wait failure. After fix: 19 API/PII pass. Browser baseline failed
  on missing Idempotency-Key; build/retry suite verification in progress.
- T010 baseline2 fail/1 pass; fixed Silver/parser77 pass with real local Iceberg.

## Completed

T009–T023 completed under the approved D04 boundaries. Final commands, outcomes,
review fixes, opt-in skips and source/storage limits are recorded in
[phase2-evidence.md](phase2-evidence.md). No commit/push/deployment.
