# Đà Nẵng enrichment implementation plan

Goal: enrich and compare exactly 200 existing Đà Nẵng destinations, publish them locally, and commit milestones.
Architecture: a bounded CLI gathers and freezes evidence; pure selection/matching/profile helpers produce reviewed derived payloads; existing Silver/Gold/serving handles publication.
Tech stack: existing Python 3.12/httpx/psycopg/Iceberg/dbt and Next.js/Playwright. No dependencies or schema migration.
Spec: .specify/specs/danang-enrichment-200/spec.md
Constraints: retain immutable source evidence and IDs; use approved sources; preserve uncertain operational fields and unrelated records; no technical source labels on traveler UI.
Review focus: explicit Q-ID can identify a person; nearby similarly named records can be different; discovery truncation must fail; stale frozen inputs must not publish; rerun must not duplicate ingestion/publication.

### Task 1: Bounded evidence and profile preparation
Files: pipelines/tripmind_de/destination_enrichment.py; scripts/enrich_destinations.py; tests/unit/test_destination_enrichment.py.
Interface: select_targets(destinations, source_rows, count); reconcile(target, source, entities); build_enriched_record(target, source, comparison); prepare(conn, settings, root, count).
- [x] Write fail-first tests for deterministic balanced selection, mismatch/ambiguity, no invented facts and envelope validation.
- [x] Implement helpers and a rate-limited cached Wikidata discovery/entity collector using approved registry and contact User-Agent. Freeze baseline IDs/fields, checksum inputs and persist a complete report.
- [x] Run focused tests and real --prepare-only entrypoint, inspect evidence; commit.

### Task 2: Safe publication and traveler presentation
Files: Silver transform; CLI publish; destination API; explore page; unit and Playwright regression tests.
Interface: validated_enrichment_description(payload, source_identity); publish(conn, settings, root); existing destination description API field.
- [x] Fail-first Silver tests prove only valid derived envelopes supply descriptions, prior descriptions win and prices/hours/identity remain intact.
- [x] Add preflight frozen-input checks, guarded Bronze ingestion and ordinary pinned Silver/Gold/serving publication with checkpointed retries. Block unexpected IDs/non-target changes before serving.
- [x] Return description in list API; display description and safe Vietnamese hours labels. Test malformed/unknown hours and no internal metadata rendering.
- [x] Run make verify and web checks/browser tests; inspect diff; commit.

### Task 3: Live publication and proof
- [x] Inspect all 200 selection/report rows, accepted matches and review reasons; publish frozen plan via CLI.
- [x] Verify all target API details, national ID preservation, non-target fields, release gates and live UI. Record exact field coverage and limitations in results.csv and verification.md.
- [x] Commit final evidence; report commits and observed outcomes. No push/PR requested for this work.

### Live-verification follow-up: retrieval content changes
- [x] Reproduce unchanged-source-revision stale retrieval chunks with a failing regression.
- [x] Compare stored text and embedding version as well as source time; keep source timestamps unchanged.
- [x] Run make verify (314 passed), refresh Đà Nẵng retrieval chunks, prove all 200 descriptions and a zero-update retry, then commit separately.

## Source reader/reasons follow-up

Use `tasks.md` in this same feature directory for current progress. Reuse `destination_research.py`, `DirectCollector`, the scheduled job and publication pipeline. Add targeted parser/grounding regressions first, then small reader and diagnostic changes. Freeze reason JSON alongside decisions; render a Vietnamese CSV from that frozen report for review. Keep reason metadata outside traveler text and serving schemas.

Reader changes must preserve the approved-host/DNS/robots/size/redirect budgets. No dependencies, migrations or UI redesign. Policy 4 governs new research; sealed policy-3 research remains readable for replay/recovery. Compare cached old evidence offline to expose proposed changes, inspect their cited clauses and counterexamples, then run a fresh keyless 145-record collection and ordinary publication gates. Check the actual UI and schedule after completion.

## PDF and extra-source implementation

Follow tasks P01–P08 in the existing tasks.md. Pin pypdf 7.4.0 (required to fulfill PDF reading; no installed PDF reader exists in the Airflow image). Reuse Collector's network controls with an optional raw-byte return; add a small isolated PDF worker, page-scoped evaluation and binary checksum validation. Keep unsupported/OCR/encryption/limit failures visible. Build the existing Airflow Dockerfile with the new package and preserve its dbt isolation and deployment mounts.

Expand DirectCollector using verified public search forms from approved publisher homepages and same-host HTML search-result links. Seed two independent publisher groups even when a destination's saved catalog has no approved hosts. Cache bounded per-site queries, keep index/query budgets finite and do not call third-party search engines or paid APIs. Freeze/report discovery diagnostics. No schema or frontend feature changes.

Commit PDF support/tests/runtime pins first, discovery/tests/docs second, then deploy/run and commit actual source outcomes/reasons and verification evidence. Preserve prior frozen policies and durable conflict/publication recovery.
