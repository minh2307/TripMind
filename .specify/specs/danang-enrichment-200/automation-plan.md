# Destination research automation Implementation Plan

**Goal:** conservatively automate the unresolved 145-source research and publish only grounded descriptions.
**Architecture:** a bounded research collector and deterministic evaluator feed the existing reviewed preparation and publication pipeline. Evidence and review files are checksummed and tied to the prior published manifest.
**Tech Stack:** Python 3.12, installed httpx, standard-library HTML/XML/robots parsing, existing Iceberg/dbt/PostGIS/cache/RAG and Next.js UI.
**Spec:** automation-spec.md

## Global constraints

Preserve all existing identities and non-description fields. Do not add dependencies. Keep the 15 prior conflicts held. Never accept a Wikidata match or source-count increase through editorial evidence. Use the existing feature branch and continue its local pilot without creating an unrelated checkout.

## Review focus

Wrong branch of a chain; footer or list-page facts attributed to the subject; copied publishers counted independently; changed/failed cache used as evidence; source drift or replay changes an already reviewed destination.

### Task 1: Collect and evaluate evidence

Files: create `pipelines/tripmind_de/destination_research.py`, `scripts/research_destinations.py`, `tests/unit/test_destination_research.py`; extend `scripts/enrich_destinations.py` only if required for verified handoff.
- [x] Write and run failing behavioral tests for identity, two-publisher grounding, exact operator evidence, fail-closed conflicts, copied text, unsafe URLs, blocked/failed fetches and frozen scope/cache binding.
- [x] Implement bounded search/fetch/extraction, conservative factual templates, evidence decisions and resumable verified artifacts.
- [x] Run focused tests and lint; inspect diff; commit the working automation and its specification.

### Task 2: Run all 145 and publish eligible descriptions

Files: evidence summaries and immutable proof under the existing spec directory; runtime cache under `.data/danang-enrichment/automated-research/`.
- [x] Execute the real research CLI for all 145, examine every accepted description and conflict outcome; run a cached replay.
- [x] Commit compact decisions and research evidence; prepare and publish through the existing drift/DQ/publication gates only if there are eligible changes.

### Task 3: Verify the result and record handoff

Files: automation usage documentation and final verification artifacts under the existing spec directory.
- [x] Run `RUN_INTEGRATION_TESTS=0 make PYTHON=.venv/bin/python verify` and `RUN_INTEGRATION_TESTS=0 make PYTHON=.venv/bin/python test`.
- [x] Verify API/list/serving/lakehouse agreement, unchanged out-of-scope fields, RAG/cache and retry idempotency when publication occurs.
- [x] Inspect live Chromium cards for changed and held records; record screenshot and exact results.
- [x] Obtain a fresh code review, fix Important findings with regression proof, inspect all diffs and commit final validation.
