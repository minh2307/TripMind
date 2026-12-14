"""Persist every pipeline task attempt independently of its business transaction."""
from pathlib import Path

from alembic import context, op

from migrations.baseline import require_destructive_opt_in

revision = "0005_pipeline_attempts"
down_revision = "0004_gold_release"
branch_labels = None
depends_on = None


def upgrade() -> None:
    path = Path(__file__).resolve().parents[2] / "sql/postgis/10_pipeline_attempts.sql"
    op.execute(path.read_text(encoding="utf-8"))


def downgrade() -> None:
    require_destructive_opt_in(context.get_x_argument(as_dictionary=True))
    op.drop_table("pipeline_attempts")
