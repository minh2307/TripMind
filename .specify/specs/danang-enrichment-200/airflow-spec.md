# Agent-independent daily destination research

Authorization: implement Python/Airflow operation without an agent, preserve evidence gates/conflict holds, commit in parts and document required API credentials. User selected daily03:00Asia/Ho_Chi_Minh.
Goal: execute fresh web discovery, evidence checks and conditional publication through the existing collector and enrichment pipeline, without an LLM, connected search export or agent runtime.
Inputs: Brave Web Search API key via Airflow Connection `tripmind_brave_search` password (or BRAVE_SEARCH_API_KEY for standalone Python); existing published200-target preparation;183-candidate seed ledger; latest145-decision hold ledger.
Schedule: cron `0 3 * * *`, explicit Asia/Ho_Chi_Minh start date, catchupFalse, one active run/task, bounded retries/timeouts. Paused for initial credential setup; only this DAG is enabled by the user after configuration.
Collector: standalone scheduled mode requires a configured search API and successful searches, never a silent RSS/old-candidate fallback after API failure. New run gets fresh cache; retry reuses successful evidence and retries failed searches.
State: durable per-run directories and atomic checksummed current-state pointer. Preserve exact200identities, keep previously accepted descriptions out of research, and carry all prior conflict holds (including the7new holds) across runs and restarts.
Publication:0eligible changes skips preparation/publication; eligible changes use existing exact-identity/source-drift/checksum, SilverDQ, Gold validation, serving/cache/RAG gates. Advance publication pointer only after SUCCESS.
Idempotency: stable runID on Airflow retry, resume frozen artifacts, no duplicate publication, no stale run overwriting newer state. Serialize with the existing province publication advisory lock.
Audit: existing pipeline_attempts/system_alerts capture attempts/failure types; review decisions/citations remain durable. No secret values in artifacts, XCom, exception text or application logs.
Runtime: reuse installed Airflow2.9.3Docker image/dependencies; mount seed preparation/ledger read-only and a separate writable research volume. Use the image's isolated dbt executable when publishing.
Acceptance: fail-first tests prove credential/search failures block publication, conflict holds survive later runs, completed/retried runs are idempotent, accepted records are not researched again, and stale runs cannot rewind state.
Acceptance: real DagBag imports/cycle/schedule/timezone/retry checks run in Airflow image; existing offline verify/full pytest pass; real missing-key CLI/DAG preflight is demonstrated without writes to destination data.
Out of scope: creating a paid account/key, relaxing evidence rules, fixing Wikidata conflicts, unrelated DAG schedules, API/schema redesign, external push/deploy.
