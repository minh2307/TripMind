# Daily destination research implementation plan

Goal: implement the selected daily03:00Vietnam schedule through existing Python jobs and Airflow.
Spec: airflow-spec.md. Continue the existing feature branch/local runtime.

1. Collector regression cycle: test and implement persistent hold input, exclusion of preserved reviews, strict API-success mode and retriable failed-search cache. Files: destination_research.py and its unit tests. Commit with the durable job because the recovery tests exercise both interfaces.
2. Durable job regression cycle: add scheduled_research.py and standalone run_destination_research.py; reuse existing publication locks, stages and attempt audit; test no-op, success/retry, failure, hold carry, state integrity and stale-run rejection. Respect TRIPMIND_DBT_EXECUTABLE in enrichment_job.py. Commit job/tests.
3. DAG/configuration: add dag_destination_research.py using one bounded Python job, Connection credential lookup and existing attempt audit. Extend DagBag checks and Compose mounts/runtime image configuration; document key setup and initial activation. Commit orchestration/config/docs.
4. Verify focused/full checks and actual Airflow DAG import/timezone/credential preflight. Deploy the paused DAG with persistent state; verify sources/hold input and no destination publication. Record exact outcomes and remaining API-key setup. Commit final evidence.

Review focus: old completed runs overwriting newer state; forgotten holds after a no-op or successful publish; accepted records reentering research; failed search cached as complete; dbt path inaccessible inside Airflow; secret leakage through task return/error data.
