# TripMind AI

## Architecture

- `services/api/app/`: one FastAPI backend, created by `create_app()` in `main.py`.
- `pipelines/tripmind_de/`: Bronze/Silver/Gold processing and serving sync.
- `pipelines/dags/`: Airflow orchestration; Airflow is installed in its Docker image.
- `dbt/`: DuckDB Gold models; `contracts/` and `specs/`: YAML, OpenAPI and Kafka contracts.
- `apps/web/`: existing Next.js frontend. Extend it; do not create `services/web/`.
- `apps/mobile/`: Expo app for iOS and Android; read `apps/mobile/AGENTS.md` and
  `apps/mobile/README.md` first. `apps/web/src/lib/legal.ts` is a copy of the mobile file.
- `sql/`: database DDL; read `sql/AGENTS.md` before making database changes.
- `tests/unit/`: offline tests; `tests/integration/`: opt-in live infrastructure tests.
- SRS: `docs/SRS.md`; scoped SDD artifacts: `.specify/specs/` (currently gitignored).

## Verification

Use Python 3.12, matching the Docker images. Create `.venv` and install
`requirements-dev.txt`; see `README.md` for setup.

- `make lint`: Ruff across backend, pipelines, DAGs, scripts and tests.
- `make test-unit`: offline unit tests.
- `make validate-s1`: validate contracts, OpenAPI, Kafka schemas and baseline SQL.
- `make verify`: lint, unit tests and contract/SQL validation.
- `make test`: full pytest discovery; live tests skip unless explicitly enabled.
- `RUN_INTEGRATION_TESTS=1 make test`: live tests; requires prepared disposable
  PostGIS/MinIO/Iceberg/Kafka/Redis services. These tests write to those services.
- `make PYTHON=.venv/bin/python verify`: run without activating the virtualenv.

After a scoped change, run its relevant checks and inspect `git diff` hunk by
hunk. State exact commands, observed results and any skipped live checks.

## Conventions and safety

Inspect implementations and callers before editing; prefer existing helpers and
small changes. Preserve unrelated working-tree changes. Do not run destructive
Git, filesystem or database commands without explicit approval.

Use environment variables for credentials; never add or print secrets. Preserve
API/contract compatibility, PII redaction, RBAC, watermark commit order and
idempotency. Business logic changes need a regression test that fails first.
Avoid broad reformatting and new dependencies unrelated to the task.

Keep runtime pins in `services/api/requirements.txt`; development requirements
include that file. Keep the Docker test image on `requirements-dev.txt`.

## Development workflow: Spec-Kit first

Use Spec-Kit as the primary workflow for non-trivial work. Record scope,
acceptance criteria and verification in `.specify/specs/<task>/`; reuse the
feature's `spec.md`, `plan.md` and `tasks.md`. Use `speckit-implement` to execute
the tasks and track progress in that same `tasks.md`.

Superpowers only supports diagnosis (`systematic-debugging`), business-logic
TDD (`test-driven-development`) and completion evidence
(`verification-before-completion`). Apply these within the Spec-Kit workflow;
perform shared TDD and verification steps once.

For bug reports, failing tests, regressions or unexpected behavior, prioritize
Superpowers: use `systematic-debugging` before proposing or applying a fix,
reproduce the failure and establish its cause, write a failing regression test
before changing business logic, then apply the smallest fix and verify the
original entrypoint with `verification-before-completion`. Record non-trivial
fixes in the existing Spec-Kit artifacts without starting a second workflow.

Do not automatically invoke other Superpowers skills, including
`using-superpowers`, `brainstorming`, `writing-plans`, `executing-plans`,
worktree/branch workflows or agent orchestration, unless the user explicitly
requests them. These project rules override conflicting skill defaults and
cross-skill invocation requirements.

Do not create parallel `docs/superpowers/` or `docs/specs/` artifacts, a second
task tracker, or repeat planning and approvals for unchanged, approved work.
Preserve applicable Spec-Kit review gates; ask again for missing decisions,
material scope changes or actions requiring explicit approval. Do not infer
approval to publish or edit external documents.
