# SQL protection

Treat existing `sql/**/*.sql` files as protected migration history. Do not edit,
rename or delete them without explicit user approval. Use a new migration file
for schema evolution, aligned with the existing numbering and database dialect.

Inspect schema usages, dependencies and rollback requirements before proposing a
migration. Never run destructive SQL or drop/reset a database without approval.
Use a disposable database for migration tests and report the exact checks.

`make validate-s1` checks baseline file presence and executes Gold DDL in SQLite;
it does not prove PostgreSQL/PostGIS/pgvector or Iceberg migrations work.
