"""Checksum-protected operational baseline (SQL 03 through 07)."""

from alembic import context, op

from migrations.baseline import (
    MigrationSafetyError,
    adopt_existing,
    baseline_sql,
    execute_baseline,
    existing_tables,
    require_destructive_opt_in,
    table_names,
)

revision = "0001_operational_baseline"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    connection = op.get_bind()
    scripts = baseline_sql()
    tables = table_names(scripts)
    options = context.get_x_argument(as_dictionary=True)
    if options.get("adopt_existing") == "1":
        adopt_existing(connection, scripts, tables)
    elif set(tables) & existing_tables(connection):
        raise MigrationSafetyError("Existing baseline tables detected; validate with -x adopt_existing=1 upgrade head")
    else:
        execute_baseline(connection, scripts)


def downgrade() -> None:
    require_destructive_opt_in(context.get_x_argument(as_dictionary=True))
    connection = op.get_bind()
    for table in reversed(table_names(baseline_sql())):
        # No CASCADE: dependencies outside this baseline must abort the transaction.
        connection.exec_driver_sql(f'DROP TABLE public."{table}"')
