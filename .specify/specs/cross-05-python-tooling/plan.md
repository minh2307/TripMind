# CROSS-05 Python Tooling Implementation Plan

**Goal:** A reproducible lint/test workflow for the existing Python monorepo.
**Architecture:** Reuse runtime requirements, pytest suites and validation CLI.
**Tech stack:** Python 3.12, Ruff, pytest, Make, existing Docker test image.
**Spec:** [spec.md](spec.md)

## Constraints

Preserve existing SQL files and user changes. Keep the frontend at `apps/web`.
Work on `chore/cross-05-python-tooling`; no commit, push or deployment required.

## Tasks

- [x] Record baseline: unit tests, full pytest collection and validation CLI.
- [x] Add `requirements-dev.txt` and `pyproject.toml` for Ruff and pytest paths.
      Update `Makefile` and `docker/test/Dockerfile` to consume shared tooling.
- [x] Regression tests in `tests/unit/test_validate_sprint1.py`: additive SQL
      and Kafka schemas pass; missing baseline files and invalid schemas fail.
      Observe failures before updating `scripts/validate_sprint1.py`.
- [x] Fix only concrete lint errors, retaining application behavior.
- [x] Add `README.md`, root `AGENTS.md` and protected SQL rules.
- [x] Run `make verify`, `make test`, `python -m pip check`, and CLI entrypoints.
      Review every diff hunk; record Docker integration limitations explicitly.

## Review focus

Fresh environments use Python 3.12; dependencies are pinned as in existing Docker.
Both API and pipeline imports resolve during pytest collection from repo root.
Default verification does not require running or modifying live databases.
Validation must not replace exact file requirements with a loose count check.
Ruff fixes must not change endpoint, database or pipeline behavior.
