"""Add bounded live-share lifetime and revocation without altering baseline DDL."""
from alembic import context, op

from migrations.baseline import require_destructive_opt_in

revision = "0002_live_share_lifetime"
down_revision = "0001_operational_baseline"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE itinerary_clones_and_live ADD COLUMN share_expires_at TIMESTAMPTZ NOT NULL DEFAULT (NOW() + INTERVAL '7 days')")
    op.execute("ALTER TABLE itinerary_clones_and_live ADD COLUMN share_revoked_at TIMESTAMPTZ")


def downgrade() -> None:
    require_destructive_opt_in(context.get_x_argument(as_dictionary=True))
    op.drop_column("itinerary_clones_and_live", "share_revoked_at")
    op.drop_column("itinerary_clones_and_live", "share_expires_at")
