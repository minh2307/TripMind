"""Migrate knowledge_rag_chunks to D02 semantic embedding contract (VECTOR(768), content_hash, is_active)."""

from pathlib import Path

from alembic import context, op

from migrations.baseline import require_destructive_opt_in

revision = "0007_rag_embedding_contract"
down_revision = "0006_redistribution_policy"
branch_labels = None
depends_on = None


def upgrade() -> None:
    path = Path(__file__).resolve().parents[2] / "sql/postgis/12_rag_embedding_contract.sql"
    op.execute(path.read_text(encoding="utf-8"))


def downgrade() -> None:
    require_destructive_opt_in(context.get_x_argument(as_dictionary=True))
    op.execute("DROP INDEX IF EXISTS idx_rag_chunks_active_version")
    op.execute("DROP INDEX IF EXISTS idx_rag_chunks_embedding_hnsw")
    op.execute("DELETE FROM knowledge_rag_chunks WHERE vector_dims(embedding) <> 384")
    op.execute("ALTER TABLE knowledge_rag_chunks ALTER COLUMN embedding TYPE VECTOR(384)")
    op.execute("ALTER TABLE knowledge_rag_chunks ALTER COLUMN embedding_version TYPE VARCHAR(40)")
    op.execute("ALTER TABLE knowledge_rag_chunks ALTER COLUMN embedding_version SET DEFAULT 'hash-embed-384-v1'")
    op.execute("ALTER TABLE knowledge_rag_chunks DROP COLUMN IF EXISTS is_active")
    op.execute("ALTER TABLE knowledge_rag_chunks DROP COLUMN IF EXISTS content_hash")
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_rag_chunks_embedding_hnsw "
        "ON knowledge_rag_chunks USING hnsw (embedding vector_cosine_ops)"
    )
