"""Add redistribution_policy columns on data_sources and destinations."""

from pathlib import Path

from alembic import context, op

from migrations.baseline import require_destructive_opt_in

revision = "0006_redistribution_policy"
down_revision = "0005_pipeline_attempts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    path = Path(__file__).resolve().parents[2] / "sql/postgis/11_redistribution_policy.sql"
    op.execute(path.read_text(encoding="utf-8"))


def downgrade() -> None:
    require_destructive_opt_in(context.get_x_argument(as_dictionary=True))
    op.execute("ALTER TABLE destinations DROP COLUMN IF EXISTS redistribution_policy")
    op.execute("ALTER TABLE data_sources DROP COLUMN IF EXISTS redistribution_policy")
