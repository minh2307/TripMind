-- Additive migration for M9 RAG embedding contract (D02: VECTOR(768) + HNSW, content_hash, is_active).
DROP INDEX IF EXISTS idx_rag_chunks_embedding_hnsw;

ALTER TABLE knowledge_rag_chunks
    ALTER COLUMN embedding_version TYPE VARCHAR(120),
    ALTER COLUMN embedding_version SET DEFAULT 'mock:semantic-768-v2:768';

ALTER TABLE knowledge_rag_chunks
    ADD COLUMN IF NOT EXISTS content_hash VARCHAR(64),
    ADD COLUMN IF NOT EXISTS is_active BOOLEAN NOT NULL DEFAULT TRUE;

DELETE FROM knowledge_rag_chunks WHERE vector_dims(embedding) <> 768;

ALTER TABLE knowledge_rag_chunks
    ALTER COLUMN embedding TYPE VECTOR(768);

CREATE INDEX IF NOT EXISTS idx_rag_chunks_embedding_hnsw
    ON knowledge_rag_chunks USING hnsw (embedding vector_cosine_ops);

CREATE INDEX IF NOT EXISTS idx_rag_chunks_active_version
    ON knowledge_rag_chunks (is_active, embedding_version, province_code);
