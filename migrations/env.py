"""Use the deployment environment without logging connection URLs or database errors."""

import os

from alembic import context
from alembic.util import CommandError
from sqlalchemy import create_engine, pool

from migrations.baseline import MigrationSafetyError, database_url


def run_migrations() -> None:
    if context.is_offline_mode():
        raise MigrationSafetyError("Offline SQL generation is unsupported: safety checks require a live database")
    engine = create_engine(database_url(os.environ), poolclass=pool.NullPool, echo=False, hide_parameters=True)
    try:
        with engine.connect() as connection:
            context.configure(connection=connection, target_metadata=None, version_table_schema="public")
            with context.begin_transaction():
                connection.exec_driver_sql("SET LOCAL search_path TO public")
                connection.exec_driver_sql("SELECT pg_advisory_xact_lock(747269706)")
                context.run_migrations()
    finally:
        engine.dispose()


try:
    run_migrations()
except MigrationSafetyError as exc:
    raise CommandError(str(exc)) from None
except Exception:
    raise CommandError("Database migration failed; transaction rolled back (database details suppressed)") from None
