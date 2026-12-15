# Source reader and per-destination reasons

Existing pilot milestones are complete in `plan.md`; these tasks track the authorized follow-up only.

- [x] R01 Inspect previous 145 outcomes, parser/evaluator callers, safety tests, deployed dependencies and schedule; establish concrete reader/grounding/reporting failures.
- [x] R02 Add failing regressions for semantic article content/headings, structured Article fallback, natural explicit-subject clauses, detailed reasons and rejection counterexamples. Observed 5 initial failures, then 2 additional fail-first safety/hold-diagnostic cases.
- [x] R03 Implement the smallest reader/grounding/diagnostic fixes; preserve source independence, branch checks, conflicts and sealed legacy evidence. Focused reader/direct/scheduled checks: 83 passed; Ruff passed. Preserve outer article notices/attribution when selecting a narrower article body.
- [x] R04 Freeze per-destination Vietnamese reason reports and reason counts in collection/job output; expose report export without changing traveler text. Observed 3 fail-first report integration/export failures, plus 1 fail-first evidence-count case; focused final checks: 86 passed.
- [x] R05 Run full host and deployed Airflow-image checks; inspect staged changes and commit part 2. Host verify: 403 passed plus Ruff/contracts; full discovery: 403 passed, 55 skipped; real Airflow image: 92 passed. Initial sandbox attempts stalled in an existing TestClient login test; reproduced with a faulthandler timeout, proved it passes outside sandbox and reran full commands successfully there. No application/auth changes.
- [x] R06 Evaluate proposed descriptions against cached evidence offline and inspect all accepted source clauses; verify 22 initial holds before the live rerun. All 145 cached decisions evaluated; zero proposed descriptions, 22 holds retained. Cached parsed pages were not represented as reparsed HTML; the fresh run exercises reader changes.
- [x] R07 Run a fresh keyless Airflow job over all 145 records, using existing publication gates; follow retries/recovery to completion. `direct-reader-20261215T021651Z`: SUCCESS; 0 updated, 123 candidate-only, 22 held. All 145 have frozen primary reasons and page diagnostics.
- [x] R08 Verify all 200 target API/RAG descriptions and source timestamps, national IDs/non-target fields, cache completion, real UI and the enabled daily03:00schedule. All checks passed; 24,242 business rows unchanged, 200 API details and 30 list pages checked, six UI cards/map/credits inspected, policy-4 and historical policy-3 replay made 0 HTTP calls without state rewind. Next scheduled creation: 2026-12-16 03:00 Vietnam.
- [x] R09 Save the 145 outcomes/reasons, manifests and exact verification evidence; inspect final diff, commit part 3 and report actual changes/remaining reasons. See `reader-verification.md`, `reader-reasons.csv` and the matching JSON/proof files. Preserve user changes in AGENTS.md.

## PDF and more free corroboration

- [x] P01 Inspect reader/network/discovery/dependencies and prior 145 reasons/PDF URLs; verify the lightweight PDF dependency and publisher search facilities. Continue the existing spec/plan/tasks and approvals.
- [x] P02 Add fail-first real-PDF, resource/error/page-scope, raw-checksum and legacy-replay regressions; implement PDF support with required runtime/image pins, verify and commit part 1. Observed 7 initial failures; final host focused checks: 94 passed. Read the real 9-page Hội An heritage PDF and 6-page DSVH article successfully, with raw checksums. Image build/pip-check passed; image regression results recorded in the verification evidence.
- [ ] P03 Verify public publisher search forms; add fail-first source discovery, no-seed coverage, same-host/budget and discovery-only evidence regressions; implement bounded free on-site discovery and diagnostics.
- [ ] P04 Run focused/full host and new Airflow-image checks, update operator guide and inspect diff; commit part 2.
- [ ] P05 Start/upgrade only needed local services using persistent state; verify image/DAG/config and freeze the immediate serving baseline.
- [ ] P06 Run a fresh free 145-record Airflow batch; inspect all accepted descriptions and PDF-page/source evidence; preserve all initial holds and ordinary publication gates.
- [ ] P07 Verify all target API/RAG content/timestamps, national identities/non-target fields, cache completion, offline replay, real UI and enabled daily03:00schedule.
- [ ] P08 Save the 145 outcomes, PDF/discovery counts and reason reports; inspect final evidence diff, commit the final part and report actual changes and limitations.
