"""Offline safety checks for the protected operational baseline."""

from pathlib import Path

import pytest

from migrations.baseline import (
    BASELINE_FILES,
    MigrationSafetyError,
    baseline_sql,
    database_url,
    normalize_definition,
    require_destructive_opt_in,
)


def test_baseline_is_complete_and_checksums_match() -> None:
    scripts = baseline_sql()
    assert len(scripts) == 5
    assert "trip_stops" in scripts[-1]
    assert "CREATE EXTENSION IF NOT EXISTS vector" in scripts[0]


def test_modified_history_fails_closed(tmp_path: Path) -> None:
    for name, _ in BASELINE_FILES:
        target = tmp_path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("-- changed protected SQL")
    with pytest.raises(MigrationSafetyError, match="checksum"):
        baseline_sql(tmp_path)


def test_schema_normalization_preserves_default_and_check_literals() -> None:
    expression = "ON tripmind_check_abc.users CHECK (status <> 'public.ACTIVE'::text)"
    assert normalize_definition(expression, "tripmind_check_abc") == "ON users CHECK (status <> 'public.ACTIVE'::text)"


@pytest.mark.parametrize("value", [None, "", "0", "true", "yes"])
def test_downgrade_requires_exact_explicit_opt_in(value: str | None) -> None:
    with pytest.raises(MigrationSafetyError, match="allow_destructive=1"):
        require_destructive_opt_in({"allow_destructive": value})


def test_destructive_opt_in() -> None:
    require_destructive_opt_in({"allow_destructive": "1"})


@pytest.mark.parametrize("scheme", ["postgresql", "postgres", "postgresql+psycopg"])
def test_database_url_uses_psycopg3_without_password_interpolation(scheme: str) -> None:
    url = database_url({"DATABASE_URL": f"{scheme}://app:p%40ss%25word@localhost/scratch"})
    assert url.drivername == "postgresql+psycopg"
    assert url.password == "p@ss%word"


@pytest.mark.parametrize("url", [None, "", "sqlite:///db", "postgresql://app:private@["])
def test_url_errors_never_expose_supplied_secrets(url: str | None) -> None:
    with pytest.raises(MigrationSafetyError) as error:
        database_url({"DATABASE_URL": url})
    assert "private" not in str(error.value)
