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
