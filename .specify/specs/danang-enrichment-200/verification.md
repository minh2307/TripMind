# Đà Nẵng enrichment pilot — verification, 2026-12-14

Publication status: **PASS — published locally on 2026-12-14 at 22:22 Asia/Ho_Chi_Minh.**

## Scope and evidence

Exactly 200 existing destinations selected from the 2,996 active Đà Nẵng destinations: 16 beaches, 19 mountains, 7 entertainment venues, 88 cultural places and 70 food venues. Existing unnamed placeholders, test names and one-letter ruin group labels are excluded. Selection is deterministic and source identities are frozen.

The bounded Wikidata box discovery returned 1,864 coordinate statements, below the 10,001 truncation sentinel; 618 nearby/explicit candidate entities were retained with revisions and collection timestamps. Matching all 200 targets produced 14 accepted comparisons, 3 requiring review and 183 without a confident counterpart in this discovery. No claim is made that these 183 places are absent from Wikidata or that every venue has independent verification.

The 3 held comparisons concern Kazimierz Kwiatkowski (the linked item describes a person and lacks place coordinates), Núi Ngok Linh (coordinate/name conflict), and Tháp Bằng An (no usable entity coordinates). Their Wikidata facts do not enter traveler descriptions. The normal OSM/admin-derived descriptions can still be used.

The 200 short Vietnamese summaries use documented place type, approved current locality and, where available, cuisine, vegetarian/vegan options, wheelchair access and outdoor seating. Wikidata wording is used only for accepted matches. This is structured factual enrichment, not 200 researched travel articles. Existing source timestamps and facts remain unchanged, and adding a summary does not imply a recently verified operating schedule.

Before this pilot the selected 200 had no descriptions; 77 already had normalized hours and 4 had a known ticket price. The pilot preserves those operational facts. No hours, ticket prices, suggested visit durations or photograph rights were invented. Photos were not imported because individual image licenses were not reviewed.

Full raw evidence, input hashes and checkpoints are local under `.data/danang-enrichment/pilot/`. The original source payload is retained inside append-only Bronze history; the derived envelope explicitly records its source checksum, destination identity, field decisions and accepted Wikidata entity. Supporting evidence is not represented as an additional ingested source mapping or used to inflate independent-source verification scores.

## Executed checks

- `RUN_INTEGRATION_TESTS=0 make PYTHON=.venv/bin/python verify`: exit 0, Ruff passed, **314 unit tests passed** (28 dependency warnings), final run after the retrieval fix; 6 contracts / 16 OpenAPI paths / 5 Kafka schemas / 8 Star Schema tables validated.
- `npm run lint && npm run typecheck` in `apps/web`: exit 0; 5 existing Next font/image warnings, no errors.
- `NEXT_TELEMETRY_DISABLED=1 npm run build` in isolated `/tmp/tripmind-enrichment-web-jlnrq18s`: exit 0. Existing live `.next` was preserved until validation finished.
- `npm run test:e2e` in that isolated copy: **26 Chromium tests passed**. API fixtures are mocked in this suite; live API proof is separate below.
- The two new browser tests were first run against the previous production UI and both failed for missing descriptions/human-readable hours. The list API regression likewise failed before the new description column was selected. The Silver profile regression failed before integration.
- Three Important review findings were fixed with observed RED→GREEN regressions: embedded evidence after Wikidata approval revocation; museum/temple and unknown place-type mismatches; publication before acquiring the shared serving lock.
- Two real PostgreSQL connections proved that a competing publication cannot acquire lock 731991 during preflight and can acquire it after a failed preflight exits. No application rows were written by this check.
- `git diff --check` and staged checks passed before code commits.

## Execution and release

- Preparation: `WIKIDATA_USER_AGENT='TripMindAI/0.1.0 (https://github.com/minh2307/TripMind)' .venv/bin/python -u -m scripts.enrich_destinations --prepare-only`.
- Publication: `.venv/bin/python -u -m scripts.enrich_destinations --publish`.
- API update: `docker compose up -d --build --no-deps api`; existing volumes and other infrastructure preserved.
- Web update: installed the verified isolated `.next` build, preserving the previous build under `.data/danang-enrichment/web-before.next`, and restarted the existing server on port 3000.
- Read-only independent verifier: `PYTHONPATH=. .venv/bin/python -u .data/danang-enrichment/verify_live.py` checks the release pointer, exact PostGIS/Silver/Gold identity sets, all 200 detail responses, all 30 Đà Nẵng list pages, list/detail descriptions, and unchanged non-target business fields. Outcome: PASS, all 200 detail responses and all 30 province pages checked; exact ID-set SHA-256 remains `1bf358a835f211898992ec0d0c0ea681e6b21fe0faf28c82c73ecf898521dff2`.

## Limits and source terms

This local pilot does not crawl blocked public Overpass or tourism portals, scrape Google Maps, collect Wikipedia article text, merge discovered records into new destinations, or publish to an external site. OSM base data remains under ODbL, Wikidata structured evidence under CC0, and locality names/geometries use the existing approved administrative snapshot and its recorded licenses. Required map attribution remains on the map.

Primary policy references: [Wikidata data access](https://www.wikidata.org/wiki/Wikidata:Data_access), [OpenStreetMap copyright](https://www.openstreetmap.org/copyright). The CSV is derived data and retains OSM source identities and Wikidata IDs; it does not change underlying data licenses.

Disposable live-fixture integration tests were not run against the user's populated services. No dependency, system DNS, schema migration, external deployment or GitHub push is part of this pilot.

## Final live results

- Release: `f6afcb11326384b40bfa6c091f2724f620af9a6ba7e6dbfe8107e6df33cc4a02`.
- Bronze appended exactly 200 derived-profile versions; original payloads, revisions and timestamps retained. Bronze snapshot: `8038501572058957094`.
- Silver: 24,242 destinations, 0 current quarantined records, DQ/schema PASS. All national destination IDs preserved. Silver destinations snapshot: `4553394142026180112`.
- Gold: 10 models and 52 tests passed; all 34 provinces retained. PostGIS/Silver/Gold ID sets match exactly; target descriptions match in every layer and in list/detail API responses.
- All 200 target descriptions were added; 77 existing normalized opening schedules and 4 ticket prices preserved. Accepted independent matches: 14; held for review: 3; no confident counterpart: 183.
- Non-target serving business fields remain identical to the frozen national baseline. Destination count: Đà Nẵng 2,996; national 24,242. No volume-gate exception used.
- Live Chromium on `http://localhost:3000/explore`: Đà Nẵng filter shows 2,996 results, 30 cards and a visible OSM basemap; first cards display the new summaries and Vietnamese hours. No provenance enums or processing labels in traveler text. OpenStreetMap/MapLibre credits remain visible. Screenshot inspected: `.playwright-mcp/tripmind-danang-enriched-200.png` (runtime artifact, not committed).
- Cache outbox drained successfully with no pending invalidations.
- Re-running `.venv/bin/python -m scripts.enrich_destinations --publish` returned the same release and 200 targets without changing the Bronze snapshot or the publication pointer (verified against actual catalog/DB state).

## Retrieval correction discovered during live verification

The first serving pass returned 0 retrieval upserts because the old incremental condition used only `source_updated_at`. Enrichment deliberately preserved that source timestamp. The regression test reproduced the stale index at the same revision; synchronization now also compares chunk content and embedding version.

Targeted Đà Nẵng synchronization refreshed 207 cached chunks, including all 200 pilot destinations and 7 other previously different cached representations. Serving facts were unchanged. A subsequent synchronization updated 0 and skipped 2,997 existing Đà Nẵng chunks (this index also contains one inactive destination, which the query API filters out). Database verification proved all 200 new descriptions are present in retrieval chunks and each original source timestamp still equals its destination timestamp. The durable cache outbox was retried after this repair and completed successfully.

The protected knowledge-query endpoint was covered by existing API unit tests; no user account was created or impersonated for a manual authenticated query.

## Commits

1. `09e582e` — bounded selection, evidence collection and reconciliation.
2. `ae04298` — guarded publication and traveler descriptions/hours.
3. `dcaf264` — retrieval refresh when content changes at the same source revision.
4. Final evidence commit contains this report, the 200-row CSV and the frozen manifest/result/verification metadata; raw downloaded entities and runtime state remain local.
