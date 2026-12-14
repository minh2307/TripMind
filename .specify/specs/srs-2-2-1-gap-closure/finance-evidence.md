# T006 and T007 finance verification

Scope covers the finance backend and the finance portion of AC14. T008 and T039 track the browser and other UI requirements.

- T006 retains paid settlement rows and offsets each payment against both members’ remaining balances. Replaying mark-paid preserves the original settlement ID and timestamp. Reopening a payment preserves the original ID when the recomputed transfer still covers the same debtor and creditor. If the transfer disappears, PATCH returns `superseded_settlement_id` so clients can refresh the trip. `transfer_count` counts the returned list including paid history. `open_transfer_count` counts outstanding transfers, with a maximum of N−1 when the trip has members.
- T007 serializes finance operations for an existing trip with `FOR NO KEY UPDATE` on its `demo_trips` row. Expense, split, aggregate, and open settlement changes commit together. Budget PUT reads its response under the write transaction. The request models and split validators require integer VND. The existing PostgreSQL schema supports this behavior.

## Before the fix

Ran the regression cases against `9bbbcdfc` finance router and service modules in a temporary package copy, with the rest of the workspace unchanged. PostgreSQL 16 ran in a fresh loopback-only test container with the repository’s `03_operational_postgis_schema.sql` applied.

```sh
RUN_INTEGRATION_TESTS=1 FINANCE_TEST_DATABASE_URL="$finance_test_dsn" \
  .venv/bin/python -m pytest -q -o "pythonpath=. $baseline_copy services/api" \
  tests/integration/test_sprint3_finance_e2e.py -k 'paid_settlement or concurrent'
```

Four cases failed on their business assertions. The paid 50 VND reappeared in the remaining debt, giving 70 VND due instead of 20 VND. Concurrent writes against a new category produced a 500 and a 201. Concurrent writes against an existing category persisted 100 VND instead of 170 VND. Concurrent group expenses left two open transfers of 50 and 20 VND for the same pair.

Two review regressions also failed against the initial finance fix. Reopening the paid 50 VND after incurring another 20 VND returned the deleted 50 VND row. Reopening after a balancing expense returned a deleted row even though no open transfer remained. Reproduced with `RUN_INTEGRATION_TESTS=1 FINANCE_TEST_DATABASE_URL="$finance_test_dsn" .venv/bin/python -m pytest -q tests/integration/test_sprint3_finance_e2e.py -k paid_settlement` and then `-k supersession`.

## After the fix

```sh
RUN_INTEGRATION_TESTS=1 FINANCE_TEST_DATABASE_URL="$finance_test_dsn" \
  DATABASE_URL="$finance_test_dsn" API_BASE_URL="$finance_test_api_url" \
  BOOTSTRAP_DEMO_PASSWORD="$finance_test_demo_password" \
  .venv/bin/python -m pytest -q tests/integration/test_sprint3_finance_e2e.py

.venv/bin/python -m pytest -q tests/unit/test_finance_m6_m8.py

.venv/bin/ruff check services/api/app/modules/finance \
  tests/unit/test_finance_m6_m8.py tests/integration/test_sprint3_finance_e2e.py

git diff --check -- services/api/app/modules/finance \
  tests/unit/test_finance_m6_m8.py tests/integration/test_sprint3_finance_e2e.py
```

- **8 integration cases passed.** The existing TC-APP-003 case logged in and used the real Uvicorn API with PostgreSQL and Redis. Seven focused cases mounted the production finance router with a test identity and used the real psycopg pool. PostgreSQL lock gates established actual overlap for both concurrent writers. Both exhausted-BIGINT cases returned 500 and left the previous transaction state intact. The paid/replay case produced zero balances after payment, then 20 VND outstanding after a new 40 VND expense. Reopening the 50 VND payment produced one open transfer of 70 VND under the original ID and replay returned the same row. A balancing expense made reopening explicitly report that the former transfer was superseded.
- **8 unit cases passed.** Coverage includes integer/custom split validation, exact alert thresholds, zero-sum arithmetic and authenticated owner checks. The sandboxed ASGI test hung at a threadpool boundary. The same test command passed in the approved unsandboxed environment.
- Ruff and whitespace checks passed.
