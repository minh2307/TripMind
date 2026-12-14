"""Persist idempotent quarantine steward decisions and corrected replay identity."""
from pathlib import Path

from alembic import context, op

from migrations.baseline import require_destructive_opt_in

revision = '0003_quarantine_review'
down_revision = '0002_live_share_lifetime'
branch_labels = None
depends_on = None


def upgrade() -> None:
    script = Path(__file__).resolve().parents[2] / 'sql/postgis/08_quarantine_review.sql'
    op.execute(script.read_text())


def downgrade() -> None:
    require_destructive_opt_in(context.get_x_argument(as_dictionary=True))
    op.drop_table('quarantine_reviews')
