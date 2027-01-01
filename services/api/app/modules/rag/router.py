"""FastAPI endpoints for APP-5 AI Travel Knowledge Assistant — RAG with pgvector (M9)."""

from __future__ import annotations

import hashlib
import json
import time
import uuid
from typing import Any

from fastapi import APIRouter, Depends, Request, status
from pydantic import BaseModel, Field

from app.core.config import Settings, get_settings
from app.core.errors import ProblemException
from app.core.pii import normalize_vi_text, redact_pii_text
from app.core.security import AuthContext, get_current_user, require_admin
from app.modules.demo_ai.provider import ProviderUnavailableError
from app.modules.rag.service import (
    EmbeddingProviderError,
    contract_from_settings,
    embed_text,
    format_pgvector_literal,
    sync_rag_embeddings_db,
    synthesize_rag_answer,
)

router = APIRouter(prefix="/api/v1/ai", tags=["AI RAG Knowledge (M9)"])


class KnowledgeQueryRequest(BaseModel):
    question: str = Field(min_length=2, max_length=1000)
    province_code: str | None = Field(default=None, max_length=30)
    top_k: int = Field(default=3, ge=1, le=10)


class KnowledgeSyncRequest(BaseModel):
    province_codes: list[str] | None = None


class AnswerReportRequest(BaseModel):
    reason: str = Field(pattern="^(INACCURATE|OFFENSIVE|UNSAFE|OTHER)$")
    question: str = Field(min_length=1, max_length=1000)
    answer: str = Field(min_length=1, max_length=6000)
    note: str | None = Field(default=None, max_length=500)


def _record_rag_usage(
    db: Any,
    *,
    user_id: str,
    provider: str,
    model_name: str,
    prompt_tokens: int,
    completion_tokens: int,
    latency_ms: int,
    estimated_cost_usd: float,
    status: str,
) -> None:
    db.execute(
        """
        INSERT INTO llm_usage_metrics (
            user_id, provider, model_name, prompt_tokens, completion_tokens,
            latency_ms, estimated_cost_usd, status
        )
        VALUES (%s::uuid, %s, %s, %s, %s, %s, %s, %s)
        """,
        (
            user_id,
            provider,
            model_name,
            prompt_tokens,
            completion_tokens,
            latency_ms,
            estimated_cost_usd,
            status,
        ),
    )


@router.post("/answer-reports", status_code=status.HTTP_202_ACCEPTED)
def report_ai_answer(
    body: AnswerReportRequest,
    request: Request,
    _user: AuthContext = Depends(get_current_user),
) -> dict[str, str]:
    """Let a signed-in traveler flag an AI answer. The report is stored without the reporter."""
    report_id = str(uuid.uuid4())
    request.app.state.db.execute(
        """
        INSERT INTO audit_logs (actor_id, action, resource_type, resource_id, metadata_json)
        VALUES (NULL, %s, 'AI_ANSWER', %s, %s::jsonb)
        """,
        (
            "AI_ANSWER_REPORTED",
            report_id,
            json.dumps(
                {
                    "reason": body.reason,
                    "question": redact_pii_text(body.question),
                    "answer": redact_pii_text(body.answer),
                    "note": redact_pii_text(body.note),
                },
                ensure_ascii=False,
            ),
        ),
    )
    return {"status": "RECEIVED", "report_id": report_id}


@router.post("/knowledge-query")
def query_rag_knowledge(
    body: KnowledgeQueryRequest,
    request: Request,
    user: AuthContext = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Answer local travel questions strictly from verified Gold pgvector HNSW chunks with citations."""
    started = time.perf_counter()
    db = request.app.state.db
    question_redacted = redact_pii_text(body.question) or ""
    contract = contract_from_settings(settings)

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

    cache_raw = (
        f"{contract.version}|{settings.llm_provider}|{settings.llm_model}|"
        f"{normalize_vi_text(question_redacted)}|{body.province_code or 'ALL'}|{body.top_k}"
    )
    cache_key = f"rag:query:{hashlib.sha256(cache_raw.encode('utf-8')).hexdigest()}"
    redis_store = getattr(request.app.state, "redis", None)
    if redis_store is not None:
        cached = redis_store.get_json(cache_key)
        if cached:
            latency_ms = max(1, int((time.perf_counter() - started) * 1000))
            return {**cached, "latency_ms": latency_ms, "cached": True}

    try:
        query_vec_literal = format_pgvector_literal(
            embed_text(question_redacted, contract=contract, settings=settings)
        )
    except EmbeddingProviderError as exc:
        latency_ms = max(1, int((time.perf_counter() - started) * 1000))
        _record_rag_usage(
            db,
            user_id=user.user_id,
            provider=contract.provider,
            model_name=contract.model,
            prompt_tokens=max(1, len(question_redacted) // 4),
            completion_tokens=0,
            latency_ms=latency_ms,
            estimated_cost_usd=0.0,
            status="TIMEOUT" if exc.timed_out else "ERROR",
        )
        raise ProblemException(
            status=503,
            title="Embedding Provider Unavailable",
            error_code="AI_UNAVAILABLE",
            detail="AI embedding service is temporarily unavailable.",
        ) from exc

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
            WHERE c.province_code = %s
              AND d.serving_active = TRUE
              AND d.verification_status = 'VERIFIED'
              AND c.is_active = TRUE
              AND c.embedding_version = %s
            ORDER BY c.embedding <=> %s::vector ASC
            LIMIT %s
            """,
            (query_vec_literal, body.province_code, contract.version, query_vec_literal, body.top_k),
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
              AND d.verification_status = 'VERIFIED'
              AND c.is_active = TRUE
              AND c.embedding_version = %s
            ORDER BY c.embedding <=> %s::vector ASC
            LIMIT %s
            """,
            (query_vec_literal, contract.version, query_vec_literal, body.top_k),
        )

    try:
        rag_result = synthesize_rag_answer(settings, question_redacted, rows)
    except ProviderUnavailableError as exc:
        latency_ms = max(1, int((time.perf_counter() - started) * 1000))
        _record_rag_usage(
            db,
            user_id=user.user_id,
            provider=settings.llm_provider,
            model_name=settings.llm_model,
            prompt_tokens=max(1, len(question_redacted) // 4),
            completion_tokens=0,
            latency_ms=latency_ms,
            estimated_cost_usd=0.0,
            status="TIMEOUT" if exc.timed_out else "ERROR",
        )
        raise ProblemException(
            status=503,
            title="AI RAG Provider Unavailable",
            error_code="AI_UNAVAILABLE",
            detail="AI knowledge assistant is temporarily unavailable.",
        ) from exc

    latency_ms = max(1, int((time.perf_counter() - started) * 1000))
    _record_rag_usage(
        db,
        user_id=user.user_id,
        provider=rag_result.provider,
        model_name=rag_result.model_name,
        prompt_tokens=rag_result.prompt_tokens,
        completion_tokens=rag_result.completion_tokens,
        latency_ms=latency_ms,
        estimated_cost_usd=rag_result.estimated_cost_usd,
        status="SUCCESS",
    )

    response_payload = {
        "answer": rag_result.answer,
        "grounded": rag_result.grounded,
        "refused_out_of_scope": rag_result.refused_out_of_scope,
        "citations": rag_result.citations,
        "embedding_version": contract.version,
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
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Incrementally sync verified Gold destination text embeddings into pgvector."""
    res = sync_rag_embeddings_db(
        request.app.state.db,
        province_codes=body.province_codes if body else None,
        settings=settings,
    )
    return {"status": "SYNCED", **res}
