"""Phase 4 Guide & Affiliate hardening: signed context, conversion ledger, unique badges, inquiry inbox, live reminders."""

from pathlib import Path

from alembic import context, op

from migrations.baseline import require_destructive_opt_in

revision = "0008_guide_affiliate_phase4"
down_revision = "0007_rag_embedding_contract"
branch_labels = None
depends_on = None


def upgrade() -> None:
    path = Path(__file__).resolve().parents[2] / "sql/postgis/13_guide_affiliate_phase4.sql"
    op.execute(path.read_text(encoding="utf-8"))


def downgrade() -> None:
    require_destructive_opt_in(context.get_x_argument(as_dictionary=True))
    op.execute("ALTER TABLE itinerary_clones_and_live DROP COLUMN IF EXISTS meeting_reminder_at")
    op.execute("ALTER TABLE itinerary_clones_and_live DROP COLUMN IF EXISTS meeting_reminder_text")
    op.execute("ALTER TABLE micro_tour_inquiries DROP CONSTRAINT IF EXISTS micro_tour_inquiries_status_check")
    op.execute(
        "ALTER TABLE micro_tour_inquiries ADD CONSTRAINT micro_tour_inquiries_status_check "
        "CHECK (status IN ('PENDING', 'ACCEPTED', 'DECLINED'))"
    )
    op.execute("ALTER TABLE micro_tour_inquiries DROP COLUMN IF EXISTS guide_response_note")
    op.execute("DROP INDEX IF EXISTS idx_guide_contributions_guide_status")
    op.execute("DROP TABLE IF EXISTS guide_verified_contributions")
    op.execute("DROP TABLE IF EXISTS guide_payout_batches")
    op.execute("DROP INDEX IF EXISTS idx_affiliate_conversions_guide_status")
    op.execute("DROP TABLE IF EXISTS affiliate_conversions")
    op.execute("ALTER TABLE affiliate_click_logs DROP COLUMN IF EXISTS context_verified")
    op.execute("ALTER TABLE affiliate_click_logs DROP COLUMN IF EXISTS excluded_reason")
    op.execute("ALTER TABLE affiliate_click_logs DROP COLUMN IF EXISTS is_spam")
