# Đà Nẵng follow-up — research and local publication

## Research coverage

The same 200 existing destination IDs remain frozen. All 183 previous NO_MATCH destinations received an individual name-and-area web search. Fourteen additional locality-qualified searches for peripheral/rural destinations are recorded in `followup-locality-candidates.json`; they remain discovery-only in this release. Full search responses and inspected page evidence are retained locally in `.data/danang-enrichment/followup-search-*.json` and `followup-page-evidence.json`. `research-183.json` retains up to five returned candidate links per destination, retrieval times, original queries, identity decisions and accepted citations. Returned search results include irrelevant pages; candidate links are not accepted-source or independent-verification counts.

Of these 183, **38** now have a published identity-supported factual paraphrase, **15** have identity/address/operation conflicts, and **130** remain discovery-only. Thirteen of the 38 concise summaries use indexed metadata from the cited primary or news page; the access level is explicitly recorded. The other 25 use inspected page text. These are original factual paraphrases, not copied travel articles. Full article bodies and images are not committed or imported into traveler descriptions.

The three previously held destinations have documented editorial decisions in `review-three.json`: the Kazik person link is rejected in favor of describing the memorial; Ngọc Linh receives regional forest/ginseng context without accepting the conflicting Wikidata coordinate; Bằng An receives documented brick/octagonal architectural context while the Wikidata item still lacks usable place coordinates/type. All three have revised summaries, but **none is promoted to an accepted Wikidata match**. The original 14 MATCHED / 3 REVIEW_REQUIRED / 183 NO_MATCH machine-comparison counts remain unchanged.

Thus **41 descriptions change**, and **159 existing descriptions stay identical**. The 145 unresolved entries among the original 183 remain explicitly unresolved; no closures, relocations, category corrections or merges are inferred from search results alone. No opening hours, prices, visit durations, images, source-count scores or verification statuses are changed.

## Implementation and checks

- `build_reviewed_records` requires exact pending-ID coverage, current serving/profile agreement, explicit publishable decisions and factual citations. It preserves source payloads, timestamps and comparison decisions. Supporting citations are editorial evidence and do not become ingested source mappings.
- `prepare_reviewed` freezes a fresh current national baseline and Bronze source state and rejects target-source payload or timestamp drift. Existing publication locks, checksum validation, Silver DQ, pinned Gold and serving/cache/RAG gates remain in use.
- Fail-first regressions reproduced absent follow-up support, unresolved-review publication, and timestamp-only drift; the final focused run passed **17 tests**.
- `RUN_INTEGRATION_TESTS=0 make PYTHON=.venv/bin/python verify`: **317 passed**, Ruff passed; 6 contracts, 16 OpenAPI paths, 5 Kafka schemas and 8 Star Schema tables validated. There were 28 existing dependency warnings. TestClient hangs inside this sandbox; the successful full command was executed outside the sandbox. No application code was changed for that environment issue.
- `npm run lint && npm run typecheck` in `apps/web`: exit 0; 5 existing font/image warnings. The existing UI renders the API descriptions directly, so no web code or build change is required.
- Independent code review identified and verified the decision and timestamp guards. Re-review found no remaining Important findings in those fixes.
- Frozen preparation self-check: 41 changed descriptions, identical underlying payloads and source timestamps for all 200, projected national business-field scope valid.
- Real preparation: `.venv/bin/python -m scripts.enrich_destinations --root .data/danang-enrichment/reviewed --prepare-reviewed .data/danang-enrichment/followup-reviews-compact.json`.
- Real publication: `.venv/bin/python -u -m scripts.enrich_destinations --root .data/danang-enrichment/reviewed --publish`.

## Live publication evidence

- Publication returned SUCCESS at 23:26 Asia/Ho_Chi_Minh on 2026-12-14. Release: `7b51476c6328228dfb300a234a341c67f92b76199d75c976f12125a86a084c1c`.
- Bronze appended exactly **41** changed profile versions; **159** identical target profiles were deduplicated. Snapshot: `1489018660393610588`.
- Silver DQ/schema PASS; **0** quarantined rows. Gold retained **24,242** destinations and **34** provinces; **52** tests passed. Silver destinations snapshot: `1147912739219958133`.
- Serving synchronization returned SUCCESS and preserved all national destination IDs/non-target business fields. All 200 summaries remain nonempty; the 77 known schedules and 4 known ticket prices are unchanged.
- Retrieval synchronization refreshed 48 chunks, including all 41 changed target descriptions. Independent read-only DB checks verified that every one of the 200 target descriptions is present in its retrieval chunk and every original source timestamp equals both serving and retrieval timestamps. Pending cache invalidations: **0**.
- Re-running the publication CLI kept the release pointer and Bronze snapshot identical: no duplicate enrichment versions.
- `node .data/danang-enrichment/check_reviewed_ui.cjs`: PASS on live Chromium at `http://localhost:3000/explore?admin_unit=48`. Five exact cards checked: Kazik memorial, Núi Ngok Linh, Tháp Bằng An, KURUMI Đà Nẵng and Bảo tàng Mỹ thuật. No internal evidence labels in traveler text. One visible map canvas and OpenStreetMap/MapLibre credits verified. Screenshot `.data/danang-enrichment/reviewed/kazik-ui.png` inspected: new memorial description is visible, marker is in Hội An, map tiles and attribution are present. Browser connectors could not start; an isolated headless Chromium using the installed Playwright dependency completed the check.
- `PYTHONPATH=. .venv/bin/python -u .data/danang-enrichment/verify_reviewed.py`: **PASS**. All **200** detail responses and **30** Đà Nẵng list pages match the frozen descriptions. Exactly **2,996** active Đà Nẵng destinations and **24,242** national destinations remain. PostGIS/Silver/Gold ID sets are equal, all non-target business fields are unchanged, and national ID SHA-256 remains `1bf358a835f211898992ec0d0c0ea681e6b21fe0faf28c82c73ecf898521dff2`.

Disposable integration fixtures, an authenticated knowledge query, frontend rebuild, GitHub push and external deployment are not part of this data-only local update.

## Commits

- `a31f4ee`: three held comparisons and continuation scope.
- `f5deb3c`: all 183 searches, evidence decisions and execution plan.
- `23acee7`: guarded reviewed preparation/publication and regressions.
- Final evidence commit: this report and compact release verification artifacts.
