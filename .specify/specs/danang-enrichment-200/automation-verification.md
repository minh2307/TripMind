# Automated research — final verification

## Outcome

Implemented and executed automated research for all **145 unresolved destinations** from the published Đà Nẵng follow-up. **0 descriptions meet the automatic publication threshold**, **123 remain candidate-only**, and **22 are held for review**. All 15 prior conflicts remain held; 7 additional records have branch/address ambiguity that requires human review. These holds do not establish that a venue moved or closed.

Fresh connected searches returned 1448 candidate occurrences / 1307 distinct URLs. The collector considered 231 page references covering 224 unique requested URLs:192 OK, 2 robots-denied, 27 fetch failures, 6 HTTP errors and 4 unsupported-content references. These are discovery/access counts, not independent-source verification counts. Search snippets never enter descriptions.

The acceptance grammar deliberately handles only simple direct factual statements from a limited vocabulary. Missing precise identity, mixed branches, attribution/republication, historical/negative wording or unsupported syntax results in abstention. No claim is made that the 123 candidate-only places lack useful information on the wider web.

Final run: `.data/danang-enrichment/automated-final-v3/`, policy 3. Original policy 1 and interim policy 2 outputs are not publishable by the final policy and were never published.

## Preparation and publication decision

The guarded `--prepare-researched` handoff succeeded for all 200 frozen targets and 186 continuation reviews. The prepared **records and report checksums are exactly the previous published checksums**. All 200 source records are byte-equivalent as parsed JSON. Source payloads/timestamps, IDs, coordinates, hours, prices, scores, source counts and Wikidata comparisons remain unchanged.

**Publication skipped: no eligible changes.** No new Bronze version, Gold release, serving description or RAG update was requested. The existing release remains `7b51476c6328228dfb300a234a341c67f92b76199d75c976f12125a86a084c1c`, Bronze snapshot 1489018660393610588. Original comparison counts stay 14 MATCHED / 3 REVIEW_REQUIRED / 183 NO_MATCH.

Sealed replay through a transport that rejects every network request returned the identical manifest with 0 network requests. Existing preparation/source-drift/checksum gates remain in force.

## Code and regression checks

- `.venv/bin/python -m pytest tests/unit/test_destination_research.py tests/unit/test_destination_enrichment.py -q`: **66 passed** (49 research +17 existing enrichment tests), 1 dependency warning.
- `RUN_INTEGRATION_TESTS=0 make PYTHON=.venv/bin/python verify`: **366 passed**, Ruff pass; 6 contracts, 16 OpenAPI paths, 5 Kafka schemas, 8 Star Schema tables validated; 28 existing dependency warnings.
- `RUN_INTEGRATION_TESTS=0 make PYTHON=.venv/bin/python test`: **366 passed, 55 skipped**, 28 existing warnings. Opt-in disposable infrastructure tests were not enabled.
- `npm run lint && npm run typecheck` in `apps/web`: exit 0, 5 existing font/image warnings.
- Independent review reproduced and verified fixes for branch misattribution, indirect predicates, closure notices, historical menus, copied/attributed evidence, cache-key mismatch, wildcard cooking text and Vietnamese operation/direction ambiguity. Final acceptance-boundary and targeted operation reviews reported no remaining concrete Important findings.
- All application diffs and artifact scope/checksums were inspected before committing.

## Real CLI checks

```bash
.venv/bin/python -u -m scripts.research_destinations \
  --root .data/danang-enrichment/automated-final-v3 \
  --discovery-results .data/danang-enrichment/automation-discovery.json

.venv/bin/python -m scripts.enrich_destinations \
  --previous-root .data/danang-enrichment/reviewed \
  --root .data/danang-enrichment/automated-publication \
  --prepare-researched .data/danang-enrichment/automated-final-v3
```

Both completed successfully; the second reports 0 description changes. Publication was intentionally not invoked.

## API and data checks

`PYTHONPATH=. .venv/bin/python -u .data/danang-enrichment/verify_reviewed.py`: **PASS** on the current release. 200 detail responses and 30 Đà Nẵng list pages match frozen descriptions. Silver/Gold/PostGIS ID sets and target descriptions agree. National 24242 and Đà Nẵng 2996 active destinations remain unchanged; all non-target business fields are unchanged. National ID SHA-256 remains `1bf358a835f211898992ec0d0c0ea681e6b21fe0faf28c82c73ecf898521dff2`.

Independent read-only database checks: all 200 descriptions exist in retrieval chunks; all 200 original source timestamps equal serving and retrieval timestamps; pending cache invalidations 0; release pointer unchanged. No authenticated RAG answer-generation request was made.

## Live UI check

`node .data/danang-enrichment/check_automation_ui.cjs`: **PASS** on `http://localhost:3000/explore?admin_unit=48`. Six exact cards checked: Mỹ Khê, Roots, Phin Coffee, Tháp Khương Mỹ, Kazik and KURUMI. Their expected descriptions remain unchanged; internal research labels are absent. One map canvas and OpenStreetMap/MapLibre credits verified. Screenshot `.data/danang-enrichment/automated-publication/automation-ui.png` rendered and visually inspected.

Existing TripMind containers were stopped at the beginning of live checks. Restarted only the existing PostgreSQL/Redis/MinIO/Iceberg/Kafka/API containers with their existing data; started the existing frontend in development mode on localhost 3000. No image rebuild, schema migration, volume recreation or data bootstrap. The first UI harness attempt using `fill()` did not update controlled input state; real keyboard entry and search succeeded without changing app code.

## Operation and limits

[Usage](automation-usage.md) documents replay, fresh roots and the publication handoff. This run used connected search because Bing robots denies RSS search and no search API credential is configured. Unattended fresh discovery supports `BRAVE_SEARCH_API_KEY` from the environment, based on the [Brave Web Search documentation](https://api-dashboard.search.brave.com/documentation/services/web-search); that credentialed provider was tested with a controlled HTTP transport, not a live subscription. No key, paid account or recurring schedule was provisioned.

No GitHub push, external deployment, frontend production build or new data publication.

## Commits

- `ef6250a`: conservative research collector, evaluator, CLI handoff, tests and scoped design.
- `c090341`: correct operation notices versus visitor directions/Vietnamese homophones.
- `cb8ee5b`: fresh discovery and all 145 auditable outcomes, frozen preparation and offline replay proof.
- Final documentation commit: current API/UI/RAG evidence and this report.
