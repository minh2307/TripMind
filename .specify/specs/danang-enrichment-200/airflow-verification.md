# Daily Python/Airflow research — verification

Implemented the requested agent-independent workflow and deployed `dag_destination_research` into the local Airflow service. Schedule: **03:00 daily, Asia/Ho_Chi_Minh**, selected by the user. The service is healthy and the DAG is **paused until the user configures its API key**.

## Delivered behavior

- Direct Brave Web Search API calls, fresh per-run evidence and existing conservative publication gates. No connected search export, agent or LLM is needed at runtime.
- Missing/failed API credentials or unsuccessful searches stop the run before publication. Failed search caches are retried; successful responses are reused only inside the same run.
- Durable state, atomic checksummed files and the existing PostgreSQL province-publication lock prevent overlapping updates or old retries rewinding newer state.
- All **22 existing review holds** are seeded. Each new conflict is journaled before the next query. An older frozen positive run checks the current journal again before preparing/publishing.
- Pending publication ownership is recorded before external data effects. Subsequent scheduled runs resume that exact publication through serving/cache/RAG before any fresh research.
- Accepted/preserved records do not reenter research after successful publication. Zero eligible changes skip publication entirely.
- Existing audit attempt/failure handling, persistent research bind mount and Airflow log volume; the image's isolated dbt executable is used. API keys stay out of persisted job artifacts and XCom.

## Tests actually executed

- `.venv/bin/python -m pytest tests/unit/test_scheduled_research.py tests/unit/test_destination_research.py tests/unit/test_destination_enrichment.py -q`: **78 passed**, 1 dependency warning.
- `RUN_INTEGRATION_TESTS=0 make PYTHON=.venv/bin/python verify`: Ruff pass, **378 passed**, 28 existing dependency warnings; 6 contracts, 16 OpenAPI paths, 5 Kafka schemas and 8 Star Schema tables validated.
- `RUN_INTEGRATION_TESTS=0 make PYTHON=.venv/bin/python test`: **378 passed, 55 skipped**, 28 existing warnings. Disposable live integration tests were not enabled.
- In the existing `tripmind-phase2-airflow:verify` image, with repository/tests mounted read-only and network disabled: `python -m pytest tests/airflow/test_dags.py tests/unit/test_scheduled_research.py tests/unit/test_destination_research.py -q -o cache_dir=/tmp/pytest_cache`: **66 passed**. All 7 DAGs import, are acyclic and have bounded concurrency/retries/timeouts; the new DAG's schedule, timezone and paused credential setup are verified.
- The new DagBag checks against the original 6-DAG baseline failed **2 tests**, with the other 3 passing; the current wiring passes all 5. An initial temporary-directory mount exposed an empty folder to Docker and was corrected to a workspace-local baseline mount. A direct pytest invocation in the deployed container had no test mount; the read-only test-mounted image command above is the actual passing verification.
- Fail-first regressions cover missing keys, failed-search cache recovery, persistent holds, successful/no-op publication flow, stable replay, corrupted/stale state, cross-day unfinished publication recovery, conflict-before-later-search-error recovery and final journal checks against older frozen positive evidence.
- Independent code review reproduced the three cross-run recovery defects and confirmed their fixes. Final review found no further Important issues.

## Actual deployment checks

Deployed only the Airflow service using the existing image:

```bash
TRIPMIND_AIRFLOW_IMAGE=tripmind-phase2-airflow:verify \
  docker compose --env-file .env.airflow.local --profile orchestration up -d --no-deps --no-build airflow
```

- `tripmind-airflow` healthy; `/health` reports healthy metadatabase and scheduler; login page HTTP 200.
- Actual container DagBag imports 7 DAGs and sees the new cron/timezone. All 7 DAGs remain paused; unrelated schedules/states were not enabled.
- Seed preparation readable, **145 pending identities and 22 held records** verified; research directory writable as the configured host UID; isolated dbt executable exists.
- `docker exec -w /opt/tripmind tripmind-airflow airflow tasks test dag_destination_research research_validate_publish 2026-12-15T03:00:00+07:00`: expected failure due to missing `tripmind_brave_search` credential. The actual task attempt is recorded `FAILED / ValueError`; no research or destination publication occurs.
- The current national destination count remains **24,242** and the release remains `7b51476c6328228dfb300a234a341c67f92b76199d75c976f12125a86a084c1c`.
- Existing Airflow metastore emits a collation-version mismatch warning (2.31 vs 2.41); scheduler/metadatabase health checks pass. No collation repair or application schema changes were attempted.

## User setup still required

[Configuration guide](../../../docs/operations/destination-research.md): create a Brave **Web Search** key, save it in the password of Airflow Connection `tripmind_brave_search`, then unpause/trigger only this DAG. The guide also documents standalone Python via an environment variable and safe retries. No key/account was created, no secret was requested in chat, and no live credentialed Brave search or full live publication was run. Positive publication/recovery paths use controlled transport/infrastructure fixtures.

No external deployment or GitHub push. The local Airflow service is running, ready for credential setup.

## Commits

- `914757c`: standalone Python job, collector support, durable state/recovery and regression tests.
- `727863b`: daily Airflow DAG, persistent runtime mounts and API-key operation guide.
- Final evidence commit: deployment/health proofs and this verification report.
