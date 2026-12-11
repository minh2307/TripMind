"""Migration checks create and remove only their own disposable databases."""

from __future__ import annotations

import os
import subprocess
import sys
import uuid
from pathlib import Path
from types import SimpleNamespace

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from alembic.util import CommandError
from psycopg import sql
from sqlalchemy.engine import make_url

from migrations.baseline import baseline_sql, table_names

ROOT = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.skipif(
    os.getenv("RUN_INTEGRATION_TESTS") != "1" or not os.getenv("MIGRATIONS_TEST_DATABASE_URL"),
    reason="Requires RUN_INTEGRATION_TESTS=1 and MIGRATIONS_TEST_DATABASE_URL on a disposable PostgreSQL server",
)


class PrivateDatabaseURL(str):
    def __repr__(self) -> str:
        return "<redacted PostgreSQL test URL>"


@pytest.fixture
def migration_db(monkeypatch):
    admin_url = make_url(os.environ["MIGRATIONS_TEST_DATABASE_URL"]).set(drivername="postgresql")
    name = "tripmind_migrations_" + uuid.uuid4().hex
    with psycopg.connect(admin_url.render_as_string(hide_password=False), autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        # Pytest includes fixture reprs in failure reports; never expose its credentials.
        url = PrivateDatabaseURL(admin_url.set(database=name).render_as_string(hide_password=False))
        monkeypatch.setenv("DATABASE_URL", url)
        try:
            yield url
        finally:
            # This database was created by this fixture; no shared tables/databases are removed.
            admin.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(name)))


def config(*options: str) -> Config:
    result = Config(str(ROOT / "alembic.ini"))
    result.cmd_opts = SimpleNamespace(x=list(options))
    return result


def install_legacy(url: str) -> None:
    with psycopg.connect(url) as connection:
        for script in baseline_sql():
            connection.execute(script)
        connection.execute("INSERT INTO users(display_name) VALUES ('adoption sentinel')")


def test_upgrade_head_current_and_guarded_downgrade_base(migration_db: str) -> None:
    command.upgrade(config(), "head")
    current = subprocess.run(
        [sys.executable, "-m", "alembic", "-c", str(ROOT / "alembic.ini"), "current"],
        cwd=ROOT, capture_output=True, text=True, check=True,
    )
    assert "0001_operational_baseline (head)" in current.stdout
    with psycopg.connect(migration_db) as connection:
        connection.execute("INSERT INTO users(display_name) VALUES ('downgrade sentinel')")
    with pytest.raises(CommandError, match="allow_destructive=1"):
        command.downgrade(config(), "base")
    with psycopg.connect(migration_db) as connection:
        assert connection.execute("SELECT display_name FROM users").fetchone()[0] == "downgrade sentinel"
        assert connection.execute("SELECT version_num FROM alembic_version").fetchone()[0] == "0001_operational_baseline"
    command.downgrade(config("allow_destructive=1"), "base")
    with psycopg.connect(migration_db) as connection:
        assert connection.execute("SELECT to_regclass('public.users')").fetchone()[0] is None
        assert connection.execute("SELECT count(*) FROM alembic_version").fetchone()[0] == 0
        assert connection.execute("SELECT 1 FROM pg_extension WHERE extname = 'postgis'").fetchone() == (1,)
    command.upgrade(config(), "head")


def test_explicit_adoption_preserves_rows_and_schema(migration_db: str) -> None:
    install_legacy(migration_db)
    with pytest.raises(CommandError, match="adopt_existing=1"):
        command.upgrade(config(), "head")
    command.upgrade(config("adopt_existing=1"), "head")
    with psycopg.connect(migration_db) as connection:
        assert connection.execute("SELECT display_name FROM users").fetchone()[0] == "adoption sentinel"
        assert connection.execute("SELECT version_num FROM alembic_version").fetchone()[0] == "0001_operational_baseline"
        assert connection.execute("SELECT count(*) FROM pg_namespace WHERE nspname LIKE 'tripmind_check_%'").fetchone()[0] == 0


@pytest.mark.parametrize("mutation", [
    "DROP TABLE trip_stops",
    "ALTER TABLE users ALTER COLUMN display_name TYPE text",
    "ALTER TABLE users ALTER COLUMN display_name DROP NOT NULL",
    "ALTER TABLE users ALTER COLUMN status SET DEFAULT 'LOCKED'",
    "ALTER TABLE users DROP CONSTRAINT users_status_check",
    "DROP INDEX idx_destinations_location",
    "ALTER TABLE users ENABLE ROW LEVEL SECURITY",
])
def test_partial_or_incompatible_adoption_rolls_back(migration_db: str, mutation: str) -> None:
    install_legacy(migration_db)
    with psycopg.connect(migration_db) as connection:
        connection.execute(mutation)
    with pytest.raises(CommandError, match="adoption refused"):
        command.upgrade(config("adopt_existing=1"), "head")
    with psycopg.connect(migration_db) as connection:
        assert connection.execute("SELECT display_name FROM users").fetchone()[0] == "adoption sentinel"
        assert connection.execute("SELECT to_regclass('public.alembic_version')").fetchone()[0] is None


def test_new_upgrade_refuses_partial_database(migration_db: str) -> None:
    with psycopg.connect(migration_db) as connection:
        connection.execute("CREATE TABLE users(id integer)")
    with pytest.raises(CommandError, match="Existing baseline tables"):
        command.upgrade(config(), "head")
    with psycopg.connect(migration_db) as connection:
        assert connection.execute("SELECT count(*) FROM users").fetchone()[0] == 0
        for name in table_names(baseline_sql()):
            if name != "users":
                assert connection.execute("SELECT to_regclass(%s)", (f"public.{name}",)).fetchone()[0] is None


def test_external_dependency_prevents_destructive_cascade(migration_db: str) -> None:
    command.upgrade(config(), "head")
    with psycopg.connect(migration_db) as connection:
        connection.execute("INSERT INTO users(display_name) VALUES ('dependency sentinel')")
        connection.execute("CREATE TABLE outside_baseline(user_id uuid REFERENCES users(id))")
    with pytest.raises(CommandError, match="transaction rolled back"):
        command.downgrade(config("allow_destructive=1"), "base")
    with psycopg.connect(migration_db) as connection:
        assert connection.execute("SELECT display_name FROM users").fetchone()[0] == "dependency sentinel"
        assert connection.execute("SELECT to_regclass('public.trip_stops')").fetchone()[0] == "trip_stops"
        assert connection.execute("SELECT to_regclass('public.outside_baseline')").fetchone()[0] == "outside_baseline"
