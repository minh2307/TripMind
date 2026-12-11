"""Immutable SQL baseline and fail-closed adoption checks."""

from __future__ import annotations

import hashlib
import re
import uuid
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.engine import URL, make_url

ROOT = Path(__file__).resolve().parents[1]
BASELINE_FILES = (
    ("sql/postgis/03_operational_postgis_schema.sql", "97214005b10e3c58ba4af511f32aaf6e135c514fc4b76c9e0bd8c4d86410e2de"),
    ("sql/postgis/04_finance_m6_m8_schema.sql", "3b06c7351f64aa1dfcd17ec4a43d10553183f921117ec04daddf80a6057797d6"),
    ("sql/postgis/05_guide_affiliate_schema.sql", "6f9a454d0a5f240ee215ec01c034db9df69c55f06d0d14286778e092b6553d53"),
    ("sql/postgis/06_ai_rag_pgvector_schema.sql", "1806a4923d0842e79c7e5e16a151494548c7a00189a7281ae394ab6c4c7d90cb"),
    ("sql/postgis/07_user_trips_stops_schema.sql", "16e6623240e5d82706153ed348740938f13855a6ce5dab5435bd4a29cc3e1c7c"),
)


class MigrationSafetyError(RuntimeError):
    """A safe, credential-free explanation of a refused migration."""


def baseline_sql(root: Path = ROOT) -> list[str]:
    scripts = []
    for name, checksum in BASELINE_FILES:
        content = (root / name).read_bytes()
        if hashlib.sha256(content).hexdigest() != checksum:
            raise MigrationSafetyError(f"Protected SQL checksum mismatch: {name}; add a new revision instead")
        scripts.append(content.decode("utf-8"))
    return scripts


def database_url(environ) -> URL:
    try:
        url = make_url(environ.get("DATABASE_URL") or "")
        if url.drivername not in {"postgres", "postgresql", "postgresql+psycopg"} or not url.database:
            raise ValueError
        return url.set(drivername="postgresql+psycopg")
    except Exception:
        raise MigrationSafetyError("Set DATABASE_URL to a valid PostgreSQL database URL") from None


def require_destructive_opt_in(options: dict) -> None:
    if options.get("allow_destructive") != "1":
        raise MigrationSafetyError("Destructive downgrade refused; scratch databases only: -x allow_destructive=1")


def table_names(scripts: list[str]) -> list[str]:
    return list(dict.fromkeys(re.findall(r"CREATE TABLE IF NOT EXISTS\s+(\w+)", "\n".join(scripts))))


def execute_baseline(connection, scripts: list[str]) -> None:
    # Raw execute avoids parameter interpretation and supports the protected multi-statement DDL.
    with connection.connection.driver_connection.cursor() as cursor:
        for script in scripts:
            cursor.execute(script)


def existing_tables(connection) -> set[str]:
    return set(connection.execute(text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")).scalars())


def normalize_definition(definition: str, schema: str) -> str:
    # Schema qualifiers differ in the reference; SQL string literals must stay exact.
    parts = re.split(r"('(?:[^']|'')*')", definition)
    for index in range(0, len(parts), 2):
        parts[index] = re.sub(rf"\b(?:{re.escape(schema)}|public)\.", "", parts[index])
    return "".join(parts)


def schema_signature(connection, schema: str, tables: list[str]) -> list[tuple]:
    """Compare types, defaults, checks/FKs, uniqueness and indexes without reading user rows."""
    rows = connection.execute(text("""
        SELECT c.relname, 'column', a.attname,
               concat_ws('|', format_type(a.atttypid, a.atttypmod), a.attnotnull::text,
                   coalesce(pg_get_expr(d.adbin, d.adrelid), ''), a.attidentity, a.attgenerated,
                   a.attcollation::regcollation::text)
        FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
        JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped
        LEFT JOIN pg_attrdef d ON d.adrelid = c.oid AND d.adnum = a.attnum
        WHERE n.nspname = :schema AND c.relname = ANY(:tables) AND c.relkind = 'r'
        UNION ALL
        SELECT c.relname, 'constraint', k.conname,
               pg_get_constraintdef(k.oid, true) || '|' || k.convalidated::text
        FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
        JOIN pg_constraint k ON k.conrelid = c.oid
        WHERE n.nspname = :schema AND c.relname = ANY(:tables)
        UNION ALL
        SELECT c.relname, 'index', i.relname,
               pg_get_indexdef(x.indexrelid) || '|' || x.indisvalid::text || '|' || x.indisready::text
        FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
        JOIN pg_index x ON x.indrelid = c.oid JOIN pg_class i ON i.oid = x.indexrelid
        WHERE n.nspname = :schema AND c.relname = ANY(:tables)
        UNION ALL
        SELECT c.relname, 'table', c.relname,
               concat_ws('|', c.relkind, c.relpersistence, c.relrowsecurity, c.relforcerowsecurity)
        FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = :schema AND c.relname = ANY(:tables)
        UNION ALL
        SELECT c.relname, 'trigger', t.tgname, pg_get_triggerdef(t.oid) || '|' || t.tgenabled::text
        FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
        JOIN pg_trigger t ON t.tgrelid = c.oid AND NOT t.tgisinternal
        WHERE n.nspname = :schema AND c.relname = ANY(:tables)
        UNION ALL
        SELECT c.relname, 'policy', p.polname, p.polcmd::text
        FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
        JOIN pg_policy p ON p.polrelid = c.oid
        WHERE n.nspname = :schema AND c.relname = ANY(:tables)
        ORDER BY 1, 2, 3
    """), {"schema": schema, "tables": tables}).all()
    return [tuple(normalize_definition(str(value), schema) for value in row) for row in rows]


def adopt_existing(connection, scripts: list[str], tables: list[str]) -> None:
    if not set(tables).issubset(existing_tables(connection)):
        raise MigrationSafetyError("Existing baseline is partial; adoption refused")
    extensions = set(connection.execute(text("SELECT extname FROM pg_extension")).scalars())
    if not {"postgis", "pg_trgm", "pgcrypto", "vector"}.issubset(extensions):
        raise MigrationSafetyError("Existing baseline extensions are incomplete; adoption refused")
    connection.exec_driver_sql("LOCK TABLE " + ", ".join(f'public."{name}"' for name in tables) + " IN ACCESS EXCLUSIVE MODE")
    shadow = "tripmind_check_" + uuid.uuid4().hex
    connection.exec_driver_sql(f'CREATE SCHEMA "{shadow}"')
    connection.exec_driver_sql(f'SET LOCAL search_path TO "{shadow}", public')
    execute_baseline(connection, scripts)
    connection.exec_driver_sql("SET LOCAL search_path TO public")
    if schema_signature(connection, "public", tables) != schema_signature(connection, shadow, tables):
        raise MigrationSafetyError("Existing baseline schema is incompatible; adoption refused")
    # Only the empty reference schema created by this transaction is removed.
    connection.exec_driver_sql(f'DROP SCHEMA "{shadow}" CASCADE')
