# Source reader and per-destination reasons

Existing pilot milestones are complete in `plan.md`; these tasks track the authorized follow-up only.

- [x] R01 Inspect previous 145 outcomes, parser/evaluator callers, safety tests, deployed dependencies and schedule; establish concrete reader/grounding/reporting failures.
- [x] R02 Add failing regressions for semantic article content/headings, structured Article fallback, natural explicit-subject clauses, detailed reasons and rejection counterexamples. Observed 5 initial failures, then 2 additional fail-first safety/hold-diagnostic cases.
- [x] R03 Implement the smallest reader/grounding/diagnostic fixes; preserve source independence, branch checks, conflicts and sealed legacy evidence. Focused reader/direct/scheduled checks: 83 passed; Ruff passed. Preserve outer article notices/attribution when selecting a narrower article body.
- [x] R04 Freeze per-destination Vietnamese reason reports and reason counts in collection/job output; expose report export without changing traveler text. Observed 3 fail-first report integration/export failures, plus 1 fail-first evidence-count case; focused final checks: 86 passed.
- [x] R05 Run full host and deployed Airflow-image checks; inspect staged changes and commit part 2. Host verify: 403 passed plus Ruff/contracts; full discovery: 403 passed, 55 skipped; real Airflow image: 92 passed. Initial sandbox attempts stalled in an existing TestClient login test; reproduced with a faulthandler timeout, proved it passes outside sandbox and reran full commands successfully there. No application/auth changes.
- [x] R06 Evaluate proposed descriptions against cached evidence offline and inspect all accepted source clauses; verify 22 initial holds before the live rerun. All 145 cached decisions evaluated; zero proposed descriptions, 22 holds retained. Cached parsed pages were not represented as reparsed HTML; the fresh run exercises reader changes.
- [ ] R07 Run a fresh keyless Airflow job over all 145 records, using existing publication gates; follow retries/recovery to completion.
- [ ] R08 Verify all 200 target API/RAG descriptions and source timestamps, national IDs/non-target fields, cache completion, real UI and the enabled daily03:00schedule.
- [ ] R09 Save the 145 outcomes/reasons, manifests and exact verification evidence; inspect final diff, commit part 3 and report actual changes/remaining reasons.
