# Safety review of T001–T004

Static review of the uncommitted safety changes on `feat/srs221-safety`. Test execution from the implementation is recorded separately in `auth-evidence.md`. This review did not rerun those tests.

| Task | Verdict | Evidence |
|---|---|---|
| T001 | Changes required | `services/api/app/core/pii.py:10–14` misses the API's own `access_token` field, bare JWT strings and IPv6 addresses. `pipelines/tripmind_de/kafka_microbatch.py:89–92` copies schema-valid feedback verbatim into Bronze, including retained messages from before the producer fix. Cover these forms in the shared sanitizer and apply it when consuming feedback. |
| T002 | Session checks pass static review | Bearer resolution checks the JWT, Redis session, current database status and role. Logout removes one session. Production startup validates required credentials. Auth fixtures inject dependencies through test-only entry points. |
| T003 | Passes static review | Login, signup and feedback consume peer-specific budgets. Other API requests consume public, user or B2B budgets. Redis failures produce an error before route execution. CORS wraps the limiter. |
| T004 | Changes required | Planner locks the trip row while counting and inserting. The share route at `services/api/app/modules/trips/router.py:510` calls the read-then-insert helper at lines 168–196 without sharing this lock. Parallel first-share requests can each create a draft. Lock the same trip row before selecting the latest snapshot and keep the insert in that transaction. The live UUID guard and token expiry/revocation checks are present. |

## Final review

| Task | Verdict | Evidence |
|---|---|---|
| T001 | Findings resolved | The shared sanitizer covers API credential fields, bare JWTs and IPv6 and runs on retained Kafka feedback and telemetry before Bronze writes. The Airflow Dockerfile copies the shared module to the import path. PII evidence records thirteen passing focused cases and an isolated import. |
| T004 | Quota finding resolved | The share snapshot helper and Planner now acquire the same trip-row lock before reading or creating drafts. Both hold it through commit. The parent reported seven passing quota/live unit tests and twelve passing migration integration cases. |
| T005 | Pass | `PoiMap.tsx` supplies a text node through `textContent` and `setDOMContent`. The public browser regression verifies literal markup and absence of an event-handler element. |
| T006 | Reopening finding resolved | Reconciliation reuses the reopened ID for its directed pair and returns the persisted amount. If no matching pair remains, PATCH identifies the superseded ID. The response distinguishes open transfers from the historical count. PostgreSQL evidence covers the 70 VND merge, replay and the superseded outcome. |
| T007 | Pass | Finance writes acquire the trip parent lock before reading dependent rows. Expenses, splits, reconciliation and budget changes share the psycopg transaction. The finance evidence records eight PostgreSQL integration and eight unit cases, including real overlap and rollback. |
| T008 | Pass | The backend enums drive color while utilization drives width and accessible text. Browser fixtures exercise integer VND, threshold values, and capped visual fill above 100%. |
| T049 | Pass | CI installs the lockfile and runs lint, type checking, production build, browser installation and Playwright as distinct steps. Frontend evidence records seven passing browser cases against a production build. Hosted CI execution remains unverified. |

T001–T008 and T049 pass this scoped code review. This follow-up reviewed implementation evidence without rerunning suites. PII tests used Kafka and Iceberg doubles and an isolated Airflow import. The full Airflow image build and GitHub-hosted frontend CI were unverified in this review.
