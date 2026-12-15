# Follow-up execution plan

Spec: followup-spec.md. Continue on the existing pilot branch and live services.

1. Commit three reviewed identity decisions with cited original paraphrases; keep all original Wikidata decisions visible.
2. Search every one of the 183 unmatched IDs; retain raw responses locally and commit candidate links, per-ID decisions, and identity-supported summaries. Inspect primary pages for descriptions being published. Flag conflicting addresses, closures and OSM mirrors as unresolved.
3. Extend `enrichment_job.py` with `prepare_reviewed(conn, settings, root, previous_root, reviews)` and add a CLI preparation mode in `scripts/enrich_destinations.py`. Freeze a fresh current baseline and source state. Require exact pending-ID coverage and preserve each existing payload/profile except reviewed descriptions and their field evidence.
4. First add focused tests in `tests/unit/test_destination_enrichment.py` for scope, original facts, unsupported citations and digest validation, observe failure, implement, then run `make verify` and the real preparation CLI.
5. Publish through the existing guarded CLI. Run the independent API/Silver/Gold verifier against the fresh root, verify RAG chunks and unchanged source timestamps, test a no-op retry, and inspect the live explore page. Existing UI already renders descriptions; no UI code or rebuild is required for a data-only update.
6. Inspect every diff hunk and commit code, compact research decisions and final publication evidence in separate milestones. Do not push or deploy externally.
