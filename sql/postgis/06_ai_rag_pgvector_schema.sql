-- =============================================================================
-- TripMind Data Platform - APP-5 AI Travel Knowledge Assistant RAG (M9 pgvector)
-- Idempotent PostgreSQL + pgvector (HNSW) DDL matching SRS v2.2.0-draft (FR-AI-005)
-- =============================================================================

CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS knowledge_rag_chunks (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    destination_id      UUID NOT NULL REFERENCES destinations(id) ON DELETE CASCADE,
    province_code       VARCHAR(30) NOT NULL,
    chunk_index         INTEGER NOT NULL DEFAULT 0 CHECK (chunk_index >= 0),
    content             TEXT NOT NULL,
    source_name         VARCHAR(100) NOT NULL,
    source_updated_at   TIMESTAMPTZ NOT NULL,
    embedding_version   VARCHAR(40) NOT NULL DEFAULT 'hash-embed-384-v1',
    embedding           VECTOR(384) NOT NULL,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (destination_id, chunk_index)
);

CREATE INDEX IF NOT EXISTS idx_rag_chunks_embedding_hnsw
    ON knowledge_rag_chunks USING hnsw (embedding vector_cosine_ops);

CREATE INDEX IF NOT EXISTS idx_rag_chunks_province
    ON knowledge_rag_chunks (province_code);
