# Free direct-source verification — 2026-12-15

Implemented and deployed the authorized Python/Airflow mode. `direct` is the default; no Brave credential, search API, agent or LLM is used. Existing factual, identity, conflict, publication and recovery gates remain in force. No dependencies were added.

## Real 145-record run

Airflow run `direct-initial-20261215`, job `01bbdbca-77ae-5a96-a1b2-10010dffaff8`, completed successfully. Result: **0 descriptions updated, 123 candidate-only, 22 held for review**. All 22 initial conflict holds remain held; Wikidata matches were not promoted. No accepted descriptions required publication; serving data and its release remain unchanged.

Research recorded 197 successful page observations and 21 newly discovered candidate occurrences. Discovery read 28 of 32 RSS/sitemap documents successfully. The unique page cache contains 238 entries, including discovery homepages: 198 OK. Page observations and cache entries have different scopes, so these counts are not interchangeable. There are zero search-cache files and zero paid search API requests. Raw fetched content remains in the local run directory; committed decisions contain only outcomes and source metadata.

`direct-sources-manifest.json` freezes target IDs, input checksums and evidence file checksums. `direct-sources-decisions.json` records all 145 decisions, page metadata and skipped-candidate reason counts.

## Schedule and deployment check

Only `dag_destination_research` was unpaused. Its persisted next creation time is `2026-12-15T20:00:00Z`, corresponding to **03:00 on 2026-12-16, Asia/Ho_Chi_Minh**. Schedule remains `0 3 * * *`, catchup disabled, one active run. The other six DAGs remain paused. The real task and DagRun are successful; metadatabase and scheduler health are healthy; `/login/` returns HTTP 200. See `direct-sources-deployment.json`.

Deployment used the existing image, persistent state and log mounts:

```sh
TRIPMIND_AIRFLOW_IMAGE=tripmind-phase2-airflow:verify TRIPMIND_RESEARCH_PROVIDER=direct docker compose --env-file .env.airflow.local --profile orchestration up -d --no-deps --no-build airflow
docker exec -w /opt/tripmind tripmind-airflow airflow dags unpause dag_destination_research
docker exec -w /opt/tripmind tripmind-airflow airflow dags trigger --run-id direct-initial-20261215 dag_destination_research
docker exec -w /opt/tripmind tripmind-airflow python .data/destination-research/verify_direct_deployment.py
```

The host/Docker must remain running at the scheduled time and have Internet access. No API key setup is required. An existing Airflow PostgreSQL collation warning (2.31 vs 2.41) remains; no database/system changes were made for it.

## Data and replay checks

```sh
PYTHONPATH=. .venv/bin/python -u .data/destination-research/verify_direct_run.py
docker exec -w /opt/tripmind tripmind-airflow python .data/destination-research/replay_direct_run.py
```

Both passed. Compared all 24,242 active destination business rows with the pre-run baseline: unchanged. All 200 target descriptions and source timestamps still match retrieval chunks; zero pending cache invalidations. All recorded page/index request hosts are approved publishers or mapped operators. Release remains `7b51476c6328228dfb300a234a341c67f92b76199d75c976f12125a86a084c1c`. Replaying the sealed completed run with an HTTP transport that rejects every request returned the identical result, made zero HTTP requests, and left durable state unchanged. PostgreSQL is still used for the normal publication lock during replay. See `direct-sources-run-verification.json` and `direct-sources-replay.json`.

## UI check

```sh
node .data/destination-research/check_direct_ui.cjs
```

Passed against the running frontend/API. Real keyboard searches verified six rendered cards: Mỹ Khê, Roots, Phin, Khương Mỹ, Kazik and KURUMI. Descriptions match the current published report, including held identities; no internal research labels appear in traveler text. Map canvas and OpenStreetMap/MapLibre credits are present. Screenshot `.data/destination-research/direct-ui.png` was visually inspected. See `direct-sources-ui.json`.

## Automated checks

Fail-first checks reproduced missing free discovery, default credential lookup, provider isolation and off-host redirects before their fixes. Final commands and observed results:

```sh
.venv/bin/python -m pytest tests/unit/test_direct_source_discovery.py tests/unit/test_scheduled_research.py tests/unit/test_destination_research.py tests/unit/test_destination_enrichment.py -q
# 87 passed
RUN_INTEGRATION_TESTS=0 make PYTHON=.venv/bin/python verify
# Ruff passed; 387 passed; validation: 6 contracts, 16 OpenAPI paths, 5 Kafka schemas, 8 Star Schema tables
RUN_INTEGRATION_TESTS=0 make PYTHON=.venv/bin/python test
# 387 passed, 55 skipped
docker run --rm --pull=never --network none -v '/home/nguyen-son-minh/Downloads/TripMind AI:/opt/tripmind:ro' -e PYTHONPATH=/opt/tripmind -e AIRFLOW_HOME=/tmp/airflow -w /opt/tripmind --entrypoint python tripmind-phase2-airflow:verify -m pytest tests/airflow/test_dags.py tests/unit/test_direct_source_discovery.py tests/unit/test_scheduled_research.py tests/unit/test_destination_research.py -q -o cache_dir=/tmp/pytest_cache
# 76 passed in the real Airflow image
```

The 55 opt-in infrastructure tests were skipped; the real direct-source task, data/RAG assertions, replay and UI were exercised separately as described above. Existing dependency deprecation warnings remain. Independent review found an off-host redirect issue, fixed and regression-tested before deployment; follow-up review reported no remaining Important issues.

## Commit parts

1. `904f10e`: direct collector, integration, regression tests and scoped spec/plan.
2. `039673c`: default CLI/DAG/Compose mode, durable provider binding and operation guide.
3. This verification record and source outcomes. No remote push was requested.
