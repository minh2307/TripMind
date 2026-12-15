# Source reader and per-record reasons — 2026-12-15

Implemented the authorized reader/reporting follow-up in the existing Spec-Kit feature. Runtime remains deterministic Python/Airflow, free direct sources only, with no API key, paid search, agent or LLM dependency. No dependencies, serving schemas or traveler UI source files were changed.

## Reader and reporting changes

- Read actual article headings and semantic content containers instead of relying only on a generic portal title. A single explicit JSON-LD Article/NewsArticle body is a fallback when rendered body text is absent; arbitrary entity descriptions and multiple ambiguous articles are excluded.
- Recognize additional bounded explicit-subject sentence forms, including descriptive continuations. Output remains original factual templates. Negation, uncertain/historical claims, other attractions, hotel mismatches, branch addresses and coordinate conflicts remain regression-tested exclusions.
- Preserve article context outside a narrow content container for closure notices, branch addresses and source attribution. A fail-first test caught a possible loss of these safeguards during content selection; the final implementation keeps them.
- Every decision has a Vietnamese primary reason, additional reason codes, per-page diagnostics and independent-evidence counts. Frozen `reasons.json` is included in the manifest. The offline CSV export checks checksum and exact scope, and escapes spreadsheet-formula cells.
- New research uses policy 4. Sealed policy-3 results remain replayable without new HTTP calls; old frozen evidence is not rewritten. PDF remains explicitly unsupported in the deployed image, rather than being mistaken for verified content.

## Fresh 145-record run

Airflow `direct-reader-20261215T021651Z`, job `5692c124-70c0-59ec-a467-039404c95b63`, ran from 09:17:19 to 09:24:20 Vietnam time and finished **SUCCESS**. It read/reassessed all 145 records: **0 descriptions updated, 123 candidate-only, 22 prior conflict holds preserved**. Wikidata disagreements were not promoted.

Primary reasons are mutually exclusive and total 145:

| Primary reason | Records |
|---|---:|
| URL candidates are not approved sources | 51 |
| Name not confirmed by title/heading | 36 |
| Previous conflict retained for human review | 22 |
| Type/locality/branch not confirmed | 14 |
| No readable approved source | 10 |
| No supported fact found in readable text | 5 |
| Fact keywords present, subject sentence not grounded | 3 |
| Fact category not yet supported | 2 |
| Relevant fact found, insufficient independent sources | 1 |
| Article content not extracted | 1 |

`reader-reasons.csv` contains one review row per destination; `reader-reasons.json` includes all page diagnostics and evidence counts. The repository CSV uses LF line endings; all cells match the frozen export. These reasons describe the current reader/source coverage, not the absence of true information on the Internet.

Concrete checks: Mỹ Khê now yields a WHITE_SAND clause, but only one independent publisher is available; two are required, so no description is added. Khương Mỹ separately reports unsupported PDF, attributed-source and ungrounded-sentence constraints. Núi Eo and Đỉnh Quế explicitly report the unsupported fact-category limitation.

The research manifest records 197 successful page observations, 21 direct candidate occurrences and zero search candidates. The unique cache has 238 pages (198 successful, including discovery homepages) and 32 RSS/sitemap entries (28 successful). No search-cache files or paid-search API requests were produced. Raw content remains local; committed artifacts contain outcomes, source metadata and checksums.

## Automated verification

Fail-first checks: 5 initial reader/diagnostic failures; 2 additional context-safety/hold-diagnostic failures; 3 reporting integration/export failures; 1 independent-count failure. All were observed before their corresponding fixes.

Final commands and results:

```sh
.venv/bin/python -m pytest tests/unit/test_destination_research.py tests/unit/test_direct_source_discovery.py tests/unit/test_scheduled_research.py tests/unit/test_destination_enrichment.py -q
# Part 1: 100 passed
.venv/bin/python -m pytest tests/unit/test_destination_research.py tests/unit/test_scheduled_research.py tests/unit/test_direct_source_discovery.py -q
# Final focused checks: 86 passed
RUN_INTEGRATION_TESTS=0 make PYTHON=.venv/bin/python verify
# Ruff passed; 403 passed; 6 contracts, 16 OpenAPI paths, 5 Kafka schemas, 8 Star Schema tables validated
RUN_INTEGRATION_TESTS=0 make PYTHON=.venv/bin/python test
# 403 passed, 55 skipped
docker run --rm --pull=never --network none -v '/home/nguyen-son-minh/Downloads/TripMind AI:/opt/tripmind:ro' -e PYTHONPATH=/opt/tripmind -e AIRFLOW_HOME=/tmp/airflow -w /opt/tripmind --entrypoint python tripmind-phase2-airflow:verify -m pytest tests/airflow/test_dags.py tests/unit/test_direct_source_discovery.py tests/unit/test_scheduled_research.py tests/unit/test_destination_research.py -q -o cache_dir=/tmp/pytest_cache
# 92 passed
docker exec -w /opt/tripmind tripmind-airflow python -m scripts.run_destination_research --check-config
# READY, provider direct, credential_required false
```

Initial sandbox full-suite attempts stalled in the existing TestClient login test. A bounded diagnostic captured its anyio/thread wait; the same test passed outside sandbox in 2.08s. The stalled owned test processes were stopped, and both full commands above then passed outside sandbox. No auth/application changes were made. The 55 opt-in infrastructure tests remained disabled; the real research job and live checks below were run separately. Existing dependency warnings remain.

## Live entrypoints, data and schedule

```sh
docker exec -w /opt/tripmind tripmind-airflow airflow dags trigger --run-id direct-reader-20261215T021651Z dag_destination_research
PYTHONPATH=. .venv/bin/python -u .data/destination-research/verify_reader_run.py
PYTHONPATH=. .venv/bin/python -u .data/destination-research/verify_reader_api.py
docker exec -w /opt/tripmind tripmind-airflow python .data/destination-research/verify_reader_airflow.py
docker exec -w /opt/tripmind tripmind-airflow python .data/destination-research/replay_reader_run.py
docker exec -w /opt/tripmind tripmind-airflow python .data/destination-research/replay_reader_legacy.py
.venv/bin/python -m scripts.run_destination_research --export-report .data/destination-research/runs/5692c124-70c0-59ec-a467-039404c95b63/research --output .data/destination-research/reader-reasons.csv
node .data/destination-research/check_reader_ui.cjs
```

All final checks passed. One initial API verification process ended with SIGTERM after 50 records; its replacement completed all 200 detail requests and all 30 listing pages. The first UI attempt could not find the search control: JS/CSS assets returned 404. A duplicate dev server had been started during verification and stopped; the stale port-3000 dev server was then restarted. HTTP assets, real keyboard search and the final six-card browser check succeeded. The final screenshot `.data/destination-research/reader-ui.png` was visually inspected; map canvas and OpenStreetMap/MapLibre credits are present, and traveler descriptions contain no research labels.

Compared all 24,242 active serving business rows with the immediate pre-run baseline: unchanged. All 200 target descriptions match API detail/list results and RAG chunks; source edit timestamps are preserved; pending cache invalidations are zero. National destination IDs retain checksum `1bf358a835f211898992ec0d0c0ea681e6b21fe0faf28c82c73ecf898521dff2`. The pre-run and post-run release is `4bfec88e24520935ef2b2254dab5ee116c598bd99a22d78e05b63f534dbe18c9`; no enrichment publication was needed.

New and historical sealed replays returned their identical recorded results, made zero HTTP requests and left the latest durable state unchanged. PostgreSQL remains used for the normal advisory lock. All 22 seeded holds and all 145 reason rows were independently checked.

The DAG is unpaused, scheduler/metadatabase healthy, task/DagRun successful. Schedule remains `0 3 * * *`, `Asia/Ho_Chi_Minh`; persisted next creation is `2026-12-15T20:00:00Z`, **03:00 on 2026-12-16 Vietnam time**. No unrelated DAG pause settings were changed. Airflow's existing PostgreSQL collation-version warning remains outside this scope. The computer, Docker and Internet must be available at the scheduled time.

## Delivery

- `1567eb3`: reader/grounding fixes, detailed diagnostics and regression tests; scoped spec/plan/tasks.
- `c2c7816`: frozen reports, offline CSV export, evidence counts, scheduled reason totals and guide.
- This final evidence/report commit. User changes in `AGENTS.md` remain untouched. No remote push was requested. No Spec-Kit extension hooks are registered.

Known limits: the fact catalog/grammar is finite; 51 records need approved candidate sources, 50 need stronger identity/type/locality evidence, and PDF reading is unavailable in the current image. No dependency was installed to hide these limitations or weaken the evidence gates.
