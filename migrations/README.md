# Operational PostgreSQL baseline

Run from the repository root with the development virtualenv installed. Supply
`DATABASE_URL` through the environment or a secret manager; do not put it in
`alembic.ini` or shell command arguments.

```sh
.venv/bin/python -m alembic upgrade head
.venv/bin/python -m alembic current
```

Revision `0001_operational_baseline` runs the protected SQL 03–07 in one PostgreSQL
transaction. SHA-256 checksums make edits to historical files fail closed. Future
changes belong in new Alembic revisions. PostgreSQL must provide PostGIS,
pg_trgm, pgcrypto and pgvector; initial installation needs extension privileges.

For an existing populated deployment, take a backup and use explicit adoption:

```sh
.venv/bin/python -m alembic -x adopt_existing=1 upgrade head
```

Adoption creates an empty reference schema, applies the baseline there, and
compares all expected tables' columns, types, defaults, nullability, constraints
and indexes, including collation, row security and extra triggers/policies. It
refuses partial/incompatible schemas and leaves their rows and
version unchanged. It requires CREATE SCHEMA privileges and briefly locks the
baseline tables; run during a maintenance window. It removes only its own empty
reference schema. Extra unrelated tables are allowed. Do not use `alembic stamp`
to bypass validation. Offline `--sql` mode is intentionally unsupported.

Downgrade removes the baseline tables and their data. Use only on a disposable
database, with an explicit destructive opt-in:

```sh
.venv/bin/python -m alembic -x allow_destructive=1 downgrade base
```

Extensions remain installed. External dependencies cause downgrade to roll back;
it never uses CASCADE against application tables. Migration errors suppress
database details to avoid exposing connection credentials or row contents.

For live regression checks, set `RUN_INTEGRATION_TESTS=1` and
`MIGRATIONS_TEST_DATABASE_URL` to a disposable server's administrative database
(the role needs CREATE DATABASE). Then run:

```sh
.venv/bin/python -m pytest tests/integration/test_migrations_e2e.py -q
```

Each test creates its own random database and removes only that database.
