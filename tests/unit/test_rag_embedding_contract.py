"""Unit tests for T028 semantic embedding contract, D02 (768/1536), and pgvector migration."""

from __future__ import annotations

import math
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
API_DIR = ROOT / "services" / "api"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(API_DIR) not in sys.path:
    sys.path.insert(0, str(API_DIR))


def test_embedding_contract_defaults_to_768_and_matches_pipeline() -> None:
    from app.modules.rag.service import (
        EMBEDDING_DIM as API_DIM,
        EMBEDDING_VERSION as API_VERSION,
        embed_text,
    )
    from pipelines.tripmind_de.rag_embeddings_sync import (
        EMBEDDING_DIM as PIPE_DIM,
        EMBEDDING_VERSION as PIPE_VERSION,
        embed_text_for_sync,
    )

    assert API_DIM == 768
    assert PIPE_DIM == 768
    assert API_VERSION == PIPE_VERSION
    assert "384" not in API_VERSION

    api_vec = embed_text("Phố cổ Hội An di sản văn hóa")
    pipe_vec = embed_text_for_sync("Phố cổ Hội An di sản văn hóa")
    assert len(api_vec) == 768
    assert len(pipe_vec) == 768
    assert api_vec == pipe_vec
    assert math.isclose(math.sqrt(sum(x * x for x in api_vec)), 1.0, rel_tol=1e-5)


def test_embedding_contract_rejects_unsupported_dimension() -> None:
    from app.core.config import Settings

    with pytest.raises(ValueError, match="768"):
        Settings(embedding_dimension=384)


def test_embedding_version_changes_with_provider_model_or_dimension() -> None:
    from app.modules.rag.service import resolve_embedding_contract

    c_mock = resolve_embedding_contract(provider="mock", model="semantic-768-v2", dimension=768)
    c_openai = resolve_embedding_contract(provider="openai", model="text-embedding-3-small", dimension=768)
    c_1536 = resolve_embedding_contract(provider="openai", model="text-embedding-3-small", dimension=1536)

    assert c_mock.version != c_openai.version
    assert c_openai.version != c_1536.version
    assert c_mock.dimension == 768
    assert c_1536.dimension == 1536


def test_pgvector_migration_0007_upgrades_to_768_and_protects_gold() -> None:
    sql_path = ROOT / "sql" / "postgis" / "12_rag_embedding_contract.sql"
    mig_path = ROOT / "migrations" / "versions" / "0007_rag_embedding_contract.py"
    assert sql_path.exists()
    assert mig_path.exists()

    sql = sql_path.read_text(encoding="utf-8")
    assert "VECTOR(768)" in sql
    assert "vector_dims(embedding) <> 768" in sql
    assert "idx_rag_chunks_embedding_hnsw" in sql
    assert "content_hash" in sql
    assert "is_active" in sql
    assert "DROP TABLE IF EXISTS destinations" not in sql
