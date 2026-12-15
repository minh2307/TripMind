# Đà Nẵng: enrich and reconcile 200 existing destinations

User authorization: implement the 200-destination pilot proposed in this chat, publish locally through Bronze/Silver/Gold, and commit meaningful milestones. Reuse the approved OSM and Wikidata sources; no new external publication, source-policy bypass, paid provider or system change.

## Design and acceptance criteria
- Select exactly 200 existing active Đà Nẵng destinations deterministically, prioritizing clearly named attractions, museums, beaches, mountains, activities and useful food venues. Exclude unnamed placeholders, test names, generic single-letter ruins and duplicate source identities. Freeze IDs, source checksums and baseline fields before collecting evidence.
- Reuse retained reference-complete OSM records and bounded, rate-limited Wikidata CC0 access with a contact User-Agent. Retain full returned entity revisions, snapshot times and checksums locally. No Wikipedia article text or unlicensed image copying. Compare all 200 against spatial candidates, distinguish no match, ambiguity, identity/category disagreement and accepted matches. Never represent a missing match as independent verification.
- Matching requires compatible place type, name/alias agreement and close coordinates; an explicit OSM Q-ID alone is insufficient (it can point to a person or a parent complex). Never change destination identity or merge records based on discovery alone.
- Add factual Vietnamese summaries using documented place type, approved current locality and known structured attributes; include Wikidata facts only after matching. No invented history, superlatives, operating hours, ticket fees, visit durations or photo rights. Record evidence and decisions per field. Preserve existing populated descriptions and nullable uncertain operational fields.
- Keep enrichment as an explicitly labelled derived envelope around retained source payloads in append-only Bronze; never rewrite the original source revision, timestamp or tags. Silver validates the envelope digest/identity before reading its description. Evidence from Wikidata does not pretend to be a separately ingested contributor or increase source-count verification scores.
- Publish through ordinary Silver DQ, pinned dbt Gold release and serving/cache/RAG sync, preserving every pre-existing destination ID nationally and all non-target business fields. No volume-gate exception. The web destination list exposes the new descriptions and human-readable hours without provenance or internal processing jargon; preserve required map credits.
- All 200 must have nonempty useful descriptions after publication. Report actual accepted comparisons, conflicts and no-match coverage, rather than promising complete price/hours/photo coverage that sources cannot support.

## Approaches
1. Chosen: targeted enrichment attached to existing source identities, with field evidence and normal release gates. Small compatible change, preserves the current serving schema and existing source controls.
2. Ingest all discovered Wikidata items as POIs: rejected for this pilot because it can create unrelated administrative/hotel records and split/merge existing identities.
3. Build a separate crawler and review platform: rejected because current Bronze, source registry and publication gates already exist.

The live run exposed an additional acceptance condition: retrieval chunks must refresh when enriched content changes at the same source revision, while an unchanged retry must skip. Preserve original source edit timestamps.

## Verification
Fail-first offline tests for selection, person/hotel/administrative mismatches, ambiguity, stale/conditional fields, digest tampering and scope changes. API/UI regression checks for descriptions/hours and absent internal jargon. Run make verify, web lint/typecheck/build and focused browser tests. Execute real prepare/publish CLI and verify 200 API details, unchanged national IDs and no non-target business-field changes. Commit code, UI and final evidence separately.

## Source reader and reasons follow-up (2026-12-15)

Authorization: improve the free deterministic reader/extractor, explain every unresolved record, rerun all 145 pending destinations and commit in parts. Continue the existing daily 03:00 Vietnam DAG without agents, LLMs or paid search. Preserve all conflict holds, including Wikidata disagreements.

Acceptance:
- Prefer article content and actual article headings over generic portal titles; support a single explicit JSON-LD Article body when rendered article text is absent. Exclude navigation, related content and unrelated structured entities. Do not infer subject ownership from keyword co-occurrence.
- Recognize bounded natural factual clauses with explicit place subjects, while rejecting negation, uncertainty, comparisons, itineraries, historical/discontinued claims and another venue's attributes. Retain exact branch identity and either a mapped operator or two independent publishers for the same fact. No generated free-form descriptions.
- Every one of the 145 decisions has a primary reason, all applicable reason codes and per-page diagnostics. Distinguish unreadable/blocked/unsupported sources, unapproved publishers, identity/locality failures, unsupported fact categories, ungrounded sentences, copied sources, insufficient independent evidence, accepted facts and preserved conflicts. Provide a Vietnamese review report.
- HTML improvements use existing standard-library helpers. PDF sources remain explicitly classified as unsupported when no PDF reader exists in the deployed image; do not silently install optional dependencies or report PDFs as verified.
- Freeze the new policy and reports, preserve sealed policy-3 results and their recovery, reject changed unfinished input bindings, and leave old evidence untouched.
- Run a fresh 145-record Airflow job; inspect every proposed description and its evidence before publication. Verify serving/RAG, all national IDs/non-description fields, original timestamps, no pending cache invalidations, held identities and real UI cards. Keep the daily schedule enabled. Commit reader, reporting integration and operational evidence separately.

## PDF and additional free sources follow-up

Authorization: add actual PDF reading and additional free corroborating discovery for all 145 pending destinations, keep conflict holds and evidence-gated publication, retain daily03:00Vietnam scheduling and commit in parts. This supersedes the previous PDF-unavailable limitation, without changing identity/publication thresholds.

- Add the required lightweight `pypdf` dependency, pinned in runtime requirements and the Airflow image. No OCR, paid APIs or agent/LLM runtime. A PDF that has no extractable text is reported as requiring OCR; encrypted/invalid/oversized/resource-limited files remain unusable evidence.
- Fetch bounded raw bytes through the existing approved-host/HTTPS/DNS/robots/redirect controls. Extract PDF text in an isolated worker with a memory, CPU, wall-time, page and text budget. Preserve raw PDF bytes/checksum locally. Freeze and validate binary checksums alongside JSON evidence; reject tampering.
- Evaluate PDF pages as individually scoped text, with cited page numbers. A title/locality on one page must not lend identity or a factual predicate to another. Multiple pages from one publisher never become independent corroboration. Existing conflicts always win.
- Extend deterministic discovery with bounded public on-site search on approved publisher sites, including records with no approved saved URLs. Use publisher-provided search forms/endpoints verified from site markup; follow only same-host public URLs. Search result titles/snippets are URL discovery only, never factual evidence. Record queries, responses and newly discovered candidate/source counts separately from paid search, which stays unused.
- Preserve sealed policy-3/4 replay/recovery; policy 5 binds new evidence. Re-run all 145 with fresh sources and produce Vietnamese reasons, including PDF/read/discovery failures. Inspect accepted clauses and independently verify live data/API/RAG/UI and schedule. Leave unrelated user changes intact.
