"""Add atomic Gold publication pointer, tombstones, lineage and cache retry outbox."""
from pathlib import Path

from alembic import context, op
from migrations.baseline import require_destructive_opt_in

revision = '0004_gold_release'
down_revision = '0003_quarantine_review'
branch_labels = None
depends_on = None


def upgrade() -> None:
    path = Path(__file__).resolve().parents[2] / 'sql' / 'postgis' / '09_gold_release.sql'
    op.get_bind().exec_driver_sql(path.read_text())


def downgrade() -> None:
    require_destructive_opt_in(context.get_x_argument(as_dictionary=True))
    op.drop_table('gold_cache_invalidations')
    op.drop_table('gold_publication')
    for column in ('source_record_id', 'source_name', 'bronze_ingestion_id', 'bronze_snapshot_id', 'release_id'):
        op.drop_column('data_lineage_records', column)
    op.drop_column('destinations', 'release_id')
    op.drop_column('destinations', 'serving_active')
