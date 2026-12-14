"""FastAPI endpoints for APP-5 AI Travel Knowledge Assistant — RAG with pgvector (M9)."""

from __future__ import annotations

import hashlib
import time
from typing import Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from app.core.config import Settings, get_settings
from app.core.errors import ProblemException
from app.core.pii import normalize_vi_text, redact_pii_text
from app.core.security import AuthContext, get_current_user, require_admin
from app.modules.rag.service import (
    build_grounded_rag_answer,
    embed_text_384,
    format_pgvector_literal,
    sync_rag_embeddings_db,
)

router = APIRouter(prefix="/api/v1/ai", tags=["AI RAG Knowledge (M9)"])


class KnowledgeQueryRequest(BaseModel):
    question: str = Field(min_length=2, max_length=1000)
    province_code: str | None = Field(default=None, max_length=30)
    top_k: int = Field(default=3, ge=1, le=10)


class KnowledgeSyncRequest(BaseModel):
    province_codes: list[str] | None = None


@router.post("/knowledge-query")
def query_rag_knowledge(
    body: KnowledgeQueryRequest,
    request: Request,
    user: AuthContext = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Answer local travel questions strictly from Gold pgvector HNSW chunks with source citations."""
    started = time.perf_counter()
    db = request.app.state.db
    question_redacted = redact_pii_text(body.question) or ""

    spend_row = db.fetch_one(
        """
        SELECT COALESCE(SUM(estimated_cost_usd), 0)::float AS total_usd
        FROM llm_usage_metrics
        WHERE created_at >= DATE_TRUNC('day', NOW())
        """
    )
    if spend_row and float(spend_row["total_usd"]) >= settings.llm_daily_spend_cap_usd:
        raise ProblemException(
            status=429,
            title="Daily LLM Spend Cap Reached",
            error_code="LLM_SPEND_CAP_EXCEEDED",
            detail="Daily AI RAG budget cap has been reached.",
        )

    cache_raw = f"{normalize_vi_text(question_redacted)}|{body.province_code or 'ALL'}|{body.top_k}"
    cache_key = f"rag:query:{hashlib.sha256(cache_raw.encode('utf-8')).hexdigest()}"
    redis_store = getattr(request.app.state, "redis", None)
    if redis_store is not None:
        cached = redis_store.get_json(cache_key)
        if cached:
            latency_ms = max(1, int((time.perf_counter() - started) * 1000))
            return {**cached, "latency_ms": latency_ms, "cached": True}

    query_vec_literal = format_pgvector_literal(embed_text_384(question_redacted))
    if body.province_code:
        rows = db.fetch_all(
            """
            SELECT c.destination_id::text AS destination_id,
                   d.canonical_name,
                   c.province_code,
                   c.content,
                   c.source_name,
                   d.verification_status,
                   (1 - (c.embedding <=> %s::vector))::float AS similarity
            FROM knowledge_rag_chunks c
            JOIN destinations d ON d.id = c.destination_id
            WHERE c.province_code = %s AND d.serving_active = TRUE
            ORDER BY c.embedding <=> %s::vector ASC
            LIMIT %s
            """,
            (query_vec_literal, body.province_code, query_vec_literal, body.top_k),
        )
    else:
        rows = db.fetch_all(
            """
            SELECT c.destination_id::text AS destination_id,
                   d.canonical_name,
                   c.province_code,
                   c.content,
                   c.source_name,
                   d.verification_status,
                   (1 - (c.embedding <=> %s::vector))::float AS similarity
            FROM knowledge_rag_chunks c
            JOIN destinations d ON d.id = c.destination_id
            WHERE d.serving_active = TRUE
            ORDER BY c.embedding <=> %s::vector ASC
            LIMIT %s
            """,
            (query_vec_literal, query_vec_literal, body.top_k),
        )

    result = build_grounded_rag_answer(question_redacted, rows)
    latency_ms = max(1, int((time.perf_counter() - started) * 1000))

    db.execute(
        """
        INSERT INTO llm_usage_metrics (user_id, provider, model_name, prompt_tokens, completion_tokens, latency_ms, estimated_cost_usd, status)
        VALUES (%s::uuid, %s, %s, %s, %s, %s, %s, 'SUCCESS')
        """,
        (
            user.user_id,
            settings.llm_provider,
            "rag-pgvector-hnsw-v1",
            max(1, len(question_redacted) // 4),
            max(1, len(result["answer"]) // 4),
            latency_ms,
            0.0,
        ),
    )

    response_payload = {
        **result,
        "question_redacted": question_redacted,
        "latency_ms": latency_ms,
        "cached": False,
    }
    if redis_store is not None:
        redis_store.set_json(cache_key, response_payload, ttl_seconds=300)
    return response_payload


@router.post("/knowledge-sync")
def trigger_rag_sync(
    request: Request,
    body: KnowledgeSyncRequest | None = None,
    _admin: AuthContext = Depends(require_admin),
) -> dict[str, Any]:
    """Incrementally sync Gold destination text embeddings into pgvector."""
    res = sync_rag_embeddings_db(
        request.app.state.db,
        province_codes=body.province_codes if body else None,
    )
    return {"status": "SYNCED", **res}
