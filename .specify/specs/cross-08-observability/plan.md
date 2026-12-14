# CROSS-08 implementation plan

**Goal:** safe correlated JSON lifecycle logs for existing processing jobs.
**Architecture:** one standard-library helper and minimal entrypoint decorators.
**Spec:** [spec.md](spec.md)

- [x] Read task sheet, caller paths, job results and current baseline.
- [x] Add failing behavior tests in tests/unit/test_pipeline_logging.py for JSON,
  numeric metrics, secrecy, nesting, context reset, threading and duplicate setup.
- [x] Implement pipelines/tripmind_de/observability.py; wrap existing job
  entrypoints and reuse context IDs in Bronze, Silver and serving metadata.
- [x] Add tests/integration/test_pipeline_logging_e2e.py to verify real persisted
  IDs and failed-run logging on the disposable PostGIS/MinIO stack.
- [x] Run make verify/test and a real CLI or Airflow job. Review every diff hunk.
- [x] Document event shape/limits and prepare the reviewed commit.

After saving this evidence: commit/push and follow hosted CI to completion;
the final chat reports the resulting SHA and workflow run.
