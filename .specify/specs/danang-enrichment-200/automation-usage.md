# Destination research automation

The collector reads the exact unresolved identities from a previous published batch. It does not write to serving. All 15 prior conflicts are held even if a new page looks plausible; new ambiguities also enter `decisions.json` as `IDENTITY_OR_OPERATION_REVIEW`.

```bash
# Supply connected-search results (one destination_id/name/query/retrieved_at/candidates entry per unresolved record).
.venv/bin/python -u -m scripts.research_destinations \
  --previous-root .data/danang-enrichment/reviewed \
  --root .data/danang-enrichment/automated-final-v3 \
  --discovery-results .data/danang-enrichment/automation-discovery.json

# Or omit --discovery-results and export BRAVE_SEARCH_API_KEY for unattended web discovery.
# Without that key, public RSS is attempted; robots/API/fetch failures remain non-evidence.

# Verify all research artifacts and freeze a fresh continuation against current serving and Bronze state.
.venv/bin/python -m scripts.enrich_destinations \
  --previous-root .data/danang-enrichment/reviewed \
  --root .data/danang-enrichment/automated-publication \
  --prepare-researched .data/danang-enrichment/automated-final-v3

# Publish only after inspecting the decisions; existing DQ, source drift, serving/cache/RAG gates apply.
.venv/bin/python -u -m scripts.enrich_destinations \
  --root .data/danang-enrichment/automated-publication --publish
```

Same inputs/root replay a sealed result and do not refetch or generate duplicate versions. Use a fresh root for fresh evidence. Do not edit checksummed files; changed artifacts fail the handoff. Candidate URLs do not become ingested sources or verification-score votes. The original Wikidata statuses stay unchanged.

Only a new supported feature from the deterministic fact vocabulary can be appended. Each fact needs two independently grouped publishers and subject/type/locality identity, or an exact mapped branch on its operator page. The collector rejects mixed branches, historical/negative assertions, copied/attributed sentences and itinerary/comparison context. This conservative vocabulary intentionally leaves many valid pages for manual review rather than drafting speculative prose.

Page collection is sequential, rate limited, size bounded, respects robots, and rejects private-network/credential-bearing URLs and redirects. API keys are read from the environment and are never stored in artifacts. No recurring schedule is installed.
