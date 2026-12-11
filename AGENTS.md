# TripMind AI

## Architecture

- `services/api/app/`: one FastAPI backend, created by `create_app()` in `main.py`.
- `pipelines/tripmind_de/`: Bronze/Silver/Gold processing and serving sync.
- `pipelines/dags/`: Airflow orchestration; Airflow is installed in its Docker image.
- `dbt/`: DuckDB Gold models; `contracts/` and `specs/`: YAML, OpenAPI and Kafka contracts.
- `apps/web/`: existing Next.js frontend. Extend it; do not create `services/web/`.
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

Apply SDD for non-trivial work: record scope, acceptance criteria and verification
in `.specify/specs/<task>/` before implementation. Do not generate a second spec
system or infer approval to publish or edit external documents.
