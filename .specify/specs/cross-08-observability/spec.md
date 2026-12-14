# CROSS-08: structured pipeline logging and metrics

## Goal and design

Every processing job emits JSON lifecycle events with pipeline_run_id, trace_id,
duration and safe numeric counters. Use Python's standard logging/contextvars;
reuse current job results and existing persisted run IDs. A small synchronous
decorator observes existing entrypoints without changing their signatures,
return values, exceptions, transactions, Kafka offsets or Iceberg writes.
An external logging backend or new metrics dependency is unnecessary.

## Acceptance criteria

- Lifecycle JSON includes UTC timestamp, level, event, job, pipeline_run_id and
  trace_id; completion adds nonnegative duration_ms and numeric counters.
- Failures emit error class only and re-raise the same error. Inputs, raw source
  payloads, credentials, exception messages and tracebacks are never serialized.
- Nested jobs share a trace but receive distinct run IDs. Context resets after
  both success/failure and remains isolated across concurrent invocations.
- Bronze/Silver/serving logs use the same run ID as their existing DB rows and
  returned result. Jobs without persisted PipelineRun rows get logging IDs;
  this change does not invent database audit rows for those jobs.
- Admin sync, Bronze ingestion, Kafka polling/processing, Silver, dbt Gold,
  serving sync, embedding sync and the OSM/seed entrypoint use the helper.
- Logger configuration is idempotent and does not replace root/Airflow handlers.
- Events use stderr so existing CLI result JSON on stdout remains unchanged.
- Existing unit/full suites and focused live lakehouse checks pass. Run a real
  CLI/Airflow entrypoint and parse its structured events before claiming done.
- Commit, push to the current feature branch and verify hosted CI, continuing
  the workflow already authorized in this chat.

## Scope boundaries

No SQL/migration changes, Prometheus deployment, HTTP tracing or automatic trace
propagation between separate Airflow DAG runs. This task adds pipeline event
payloads; Airflow and third-party libraries retain their native log output.
The task sheet stays read-only; its stale statuses do not request implementation
of already-completed work. User .gitignore/docs changes remain untouched.
