# Direct sources implementation plan

1. Add bounded direct-source discovery using existing HTTP safety/cache helpers and standard-library XML parsing. Add fail-first tests for RSS/Atom/sitemap candidates, forbidden endpoints, robots, off-host XML and budgets. Commit collector integration with its tests.
2. Make scheduled Python/CLI and the existing03:00DAG default to direct, isolate provider/run bindings and preserve legacy sealed publication recovery. Add job/DAG regression tests, update Compose and operation guide. Commit runtime wiring separately.
3. Run focused/full host checks and real Airflow-image checks; execute a real keyless145-record run, inspect all accepted changes/holds and guarded publication result; enable only the research DAG. Verify live data/UI and offline replay, obtain independent review, record exact results and commit verification.

Keep the existing feature checkout. No API account/key or dependency installation. Existing evidence rules and durable conflict/publication recovery are binding constraints.
