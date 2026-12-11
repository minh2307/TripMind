# CROSS-05: Python development tooling

Status: implementation authorized by the user on 2026-12-11.

## Goal and design

Provide one repeatable Python development workflow for the existing monorepo.
Keep FastAPI in `services/api`, pipelines in `pipelines`, and Next.js in
`apps/web`. Use Python 3.12, matching Docker, and Ruff plus the existing pytest
suite. Keep runtime requirements as the source of truth; development requirements
include them. A packaging migration or new directory scaffold is unnecessary.

## Contracts and acceptance criteria

- `python -m pip install -r requirements-dev.txt` installs the development tools.
- `make lint` checks application, pipeline, DAG, script and test Python files.
- `pytest` and `make test` discover the existing suites from the repository root.
- `make test-unit` runs offline unit tests without Docker services.
- `make validate-s1` validates the original deliverables and current Kafka schemas.
- `make verify` runs lint, unit tests and Sprint 1 validation, failing on any error.
- Sprint 1 validation permits additional SQL migrations while still requiring the
  original files and rejecting broken schemas or missing original deliverables.
- Root `AGENTS.md` documents architecture, verification and conventions;
  `sql/AGENTS.md` protects existing SQL migrations from unapproved edits.
- SQL files and pre-existing `.gitignore` edits remain unchanged.

## Edge cases and scope

Live integration tests retain their explicit `RUN_INTEGRATION_TESTS=1` gate.
Ruff catches undefined names and unused imports without a broad formatting pass.
Regression tests cover additive schema/SQL files and missing required files.
No CI, Alembic, connector, application feature, frontend change, deployment or
external document update is part of CROSS-05. SDD artifacts stay in `.specify`;
that directory is currently ignored by the user's `.gitignore`.
