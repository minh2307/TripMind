"""Semantic embeddings & grounded RAG answer synthesis for M9 (D02 / FR-AI-005 / BRL-RAG-001)."""

from __future__ import annotations

import hashlib
import json
import math
import re
import time
import unicodedata
from dataclasses import dataclass
from typing import Any

import httpx

from app.core.config import Settings
from app.core.pii import normalize_vi_text, redact_pii_text
from app.modules.demo_ai.intent import spell_out_hcmc
from app.modules.demo_ai.provider import ProviderUnavailableError
from pipelines.tripmind_de.attribute_parser import describe_opening_hours

EMBEDDING_DIM = 768
DEFAULT_EMBEDDING_PROVIDER = "mock"
DEFAULT_EMBEDDING_MODEL = "semantic-768-v2"
EMBEDDING_VERSION = f"{DEFAULT_EMBEDDING_PROVIDER}:{DEFAULT_EMBEDDING_MODEL}:{EMBEDDING_DIM}"
RAG_SIMILARITY_THRESHOLD = 0.22

_TOKEN_RE = re.compile(r"[a-z0-9]+")
_LOCATION_QUALIFIER_RE = re.compile(
    r"\b(?:o|tai|in|at)\s+([a-z0-9]+(?:\s+[a-z0-9]+){0,2})",
)
_QUALIFIER_STOPWORDS = {
    "viet", "nam", "day", "do", "day", "dau", "nao", "nhung", "cac", "nhieu",
    "nay", "kia", "gan", "trong", "ngoai", "khu", "vuc", "thanh", "pho", "tinh",
    "ban", "dem", "ngay", "sang", "chieu", "toi", "mua", "he", "dong", "xuan", "thu",
}


# Words that ask something rather than name something. What is left of a question names the place or the subject.
_QUESTION_PHRASES = (
    "giờ mở cửa", "mở cửa", "đóng cửa", "mấy giờ", "bao nhiêu", "bao lâu", "giá vé", "vé vào cửa", "thông tin", "lịch trình",
    "địa chỉ", "địa điểm", "điểm đến", "tham quan", "du lịch", "nổi tiếng", "nổi bật", "đặc biệt", "gia đình", "trẻ em",
    "giới thiệu", "cho biết", "như thế nào", "ở đâu", "khi nào", "lúc nào", "hôm nay", "ngày mai", "cuối tuần", "thành phố",
    "giờ", "giá", "vé", "mở", "đóng", "phí", "tiền", "là", "có", "gì", "không", "nào", "ở", "tại", "của", "và", "hay", "hoặc",
    "với", "cho", "tôi", "mình", "em", "xin", "hãy", "hỏi", "biết", "về", "đi", "đến", "vào", "từ", "lúc", "khi", "thì", "được",
    "bị", "các", "những", "một", "này", "đó", "đây", "nên", "cần", "muốn", "thăm", "xem", "gần", "trong", "nhất", "đẹp", "tỉnh",
    "điểm", "nơi", "chỗ", "khoảng", "tầm", "ạ", "nhé", "nhỉ", "vậy", "thế", "ngày", "tên", "mấy", "bạn", "giúp", "tìm", "gợi ý",
)
# Typed without accents these may belong to a name: "cho" is also "chợ", "dong" is in "Đông Ba".
_NAME_LIKE_WITHOUT_ACCENTS = {"cho", "dong", "em", "tam", "ve", "mo", "gia", "can", "ten", "bi", "ban", "the"}
_PLACE_KINDS = {"bao", "tang", "cong", "vien", "chua", "den", "cho", "nha", "tho", "ho", "nui", "bai", "bien", "pho", "co"}


class EmbeddingProviderError(RuntimeError):
    """Raised when an external embedding provider fails or times out."""

    def __init__(self, message: str, *, timed_out: bool = False) -> None:
        super().__init__(message)
        self.timed_out = timed_out


@dataclass(frozen=True)
class EmbeddingContract:
    """Versioned semantic embedding contract shared between query and corpus (D02)."""

    provider: str
    model: str
    dimension: int
    version: str


@dataclass(frozen=True)
class RagAnswerResult:
    """Synthesized RAG answer with grounding metadata and genuine LLM usage telemetry."""

    answer: str
    grounded: bool
    refused_out_of_scope: bool
    citations: list[dict[str, Any]]
    provider: str
    model_name: str
    prompt_tokens: int
    completion_tokens: int
    latency_ms: int
    estimated_cost_usd: float


def resolve_embedding_contract(
    provider: str = DEFAULT_EMBEDDING_PROVIDER,
    model: str = DEFAULT_EMBEDDING_MODEL,
    dimension: int = EMBEDDING_DIM,
) -> EmbeddingContract:
    """Resolve and validate the D02 embedding contract (768 or 1536 dimensions only)."""
    norm_provider = (provider or DEFAULT_EMBEDDING_PROVIDER).strip().lower()
    norm_model = (model or DEFAULT_EMBEDDING_MODEL).strip()
    if dimension not in {768, 1536}:
        raise ValueError(f"Unsupported embedding dimension {dimension}; D02 requires 768 or 1536.")
    version = f"{norm_provider}:{norm_model}:{dimension}"
    return EmbeddingContract(
        provider=norm_provider,
        model=norm_model,
        dimension=dimension,
        version=version,
    )


def contract_from_settings(settings: Settings) -> EmbeddingContract:
    """Build EmbeddingContract from FastAPI application settings."""
    return resolve_embedding_contract(
        provider=settings.embedding_provider,
        model=settings.embedding_model,
        dimension=settings.embedding_dimension,
    )


def _feature_tokens(text: str) -> list[tuple[str, float]]:
    """Extract normalized unigrams, bigrams, and char 3-grams for accent-tolerant Vietnamese search."""
    norm = normalize_vi_text(text)
    words = [w for w in _TOKEN_RE.findall(norm) if len(w) >= 2]
    features: list[tuple[str, float]] = []
    for w in words:
        features.append((f"w:{w}", 2.0))
        if len(w) >= 4:
            for i in range(len(w) - 2):
                features.append((f"c:{w[i:i + 3]}", 0.5))
    for i in range(len(words) - 1):
        features.append((f"b:{words[i]}_{words[i + 1]}", 1.5))
    return features


def _semantic_hash_vector(text: str, dimension: int = EMBEDDING_DIM) -> list[float]:
    """Compute a deterministic L2-normalized semantic-hash vector of target dimension (768/1536)."""
    if dimension not in {768, 1536}:
        raise ValueError(f"Unsupported embedding dimension {dimension}; D02 requires 768 or 1536.")
    vec = [0.0] * dimension
    for feat, weight in _feature_tokens(text):
        digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
        val = int.from_bytes(digest, "big")
        bucket = val % dimension
        sign = 1.0 if ((val >> 63) & 1) == 0 else -1.0
        vec[bucket] += sign * weight

    norm = math.sqrt(sum(x * x for x in vec))
    if norm <= 0.0:
        return vec
    return [x / norm for x in vec]


def embed_text(
    text: str,
    *,
    contract: EmbeddingContract | None = None,
    settings: Settings | None = None,
) -> list[float]:
    """Embed text using the configured D02 contract (mock deterministic or external provider)."""
    active = contract or (contract_from_settings(settings) if settings is not None else resolve_embedding_contract())
    if active.provider in {"mock", "deterministic"}:
        return _semantic_hash_vector(text, dimension=active.dimension)

    if settings is None:
        raise EmbeddingProviderError("Settings required for external embedding provider.")
    api_key = settings.llm_api_key.strip()
    if not api_key:
        raise EmbeddingProviderError("LLM_API_KEY is not configured for embedding provider.")

    timeout = min(float(settings.llm_timeout_seconds), 30.0)
    try:
        if active.provider in {"openai", "openai_compatible"}:
            resp = httpx.post(
                f"{settings.llm_base_url.rstrip('/')}/embeddings",
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                json={"model": active.model, "input": text, "dimensions": active.dimension},
                timeout=timeout,
            )
            if resp.status_code != 200:
                raise EmbeddingProviderError(f"Embedding provider returned HTTP {resp.status_code}.")
            vec = resp.json()["data"][0]["embedding"]
        elif active.provider == "gemini":
            endpoint = (
                f"https://generativelanguage.googleapis.com/v1beta/models/"
                f"{active.model}:embedContent"
            )
            resp = httpx.post(
                endpoint,
                headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
                json={
                    "content": {"parts": [{"text": text}]},
                    "outputDimensionality": active.dimension,
                },
                timeout=timeout,
            )
            if resp.status_code != 200:
                raise EmbeddingProviderError(f"Gemini embedding returned HTTP {resp.status_code}.")
            vec = resp.json()["embedding"]["values"]
        else:
            raise EmbeddingProviderError(f"Unsupported embedding provider '{active.provider}'.")
    except httpx.TimeoutException as exc:
        raise EmbeddingProviderError("Embedding provider timed out.", timed_out=True) from exc
    except httpx.HTTPError as exc:
        raise EmbeddingProviderError(f"Embedding transport failure: {type(exc).__name__}") from exc

    if not isinstance(vec, list) or len(vec) != active.dimension:
        raise EmbeddingProviderError(
            f"Embedding dimension mismatch: expected {active.dimension}, got {len(vec) if isinstance(vec, list) else 'invalid'}."
        )
    return [float(x) for x in vec]


def format_pgvector_literal(vec: list[float]) -> str:
    """Format a float vector as a pgvector literal string '[x1,x2,...]'."""
    return "[" + ",".join(f"{x:.6f}" for x in vec) + "]"


def compute_chunk_content_hash(content: str, embedding_version: str) -> str:
    """Compute SHA-256 hash binding chunk content (including aliases) and embedding version."""
    payload = f"{embedding_version}|{content}".encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def build_destination_chunk_text(row: dict[str, Any]) -> str:
    """Build a factual Vietnamese knowledge chunk strictly from verified Gold POI attributes."""
    name = row.get("canonical_name") or ""
    aliases = row.get("aliases_text") or ""
    province_name = row.get("province_name") or row.get("province_code") or ""
    category = row.get("category") or ""
    description = row.get("description") or "Chưa có mô tả chi tiết."
    hours_text = describe_opening_hours(row.get("opening_hours_json"))
    ticket_vnd = row.get("estimated_ticket_price_vnd")
    ticket_text = f"{int(ticket_vnd):,} VND" if ticket_vnd is not None else "Chưa xác minh"
    verification = row.get("verification_status") or "UNVERIFIED"
    source = row.get("primary_source") or "Gold DB"

    parts = [
        f"Địa điểm: {name}.",
        f"Tỉnh/Thành phố: {province_name}.",
        f"Danh mục: {category}.",
    ]
    if aliases:
        parts.append(f"Tên gọi khác: {aliases}.")
    parts.extend(
        [
            f"Mô tả: {description}",
            f"Giờ mở cửa: {hours_text}.",
            f"Giá vé tham khảo: {ticket_text}.",
            f"Trạng thái xác minh: {verification}.",
            f"Nguồn dữ liệu: {source}.",
        ]
    )
    return redact_pii_text(" ".join(parts)) or ""


def _is_chunk_verified(chunk: dict[str, Any]) -> bool:
    """Ensure only VERIFIED chunks can ever be presented as verified knowledge."""
    status = chunk.get("verification_status")
    if status is not None:
        return str(status).strip().upper() == "VERIFIED"
    content = str(chunk.get("content") or "")
    if "Trạng thái xác minh: UNVERIFIED" in content or "Trạng thái xác minh: STALE" in content:
        return False
    return True


def _has_out_of_scope_location_qualifier(query_redacted: str, chunks: list[dict[str, Any]]) -> bool:
    """Detect queries naming a place qualifier ('ở X' / 'in X') absent from all retrieved verified chunks."""
    norm_query = normalize_vi_text(query_redacted)
    matches = _LOCATION_QUALIFIER_RE.findall(norm_query)
    if not matches:
        return False

    corpus_haystack = " ".join(
        normalize_vi_text(
            f"{c.get('canonical_name', '')} {c.get('province_name', '')} {c.get('content', '')}"
        )
        for c in chunks
    )
    corpus_tokens = set(_TOKEN_RE.findall(corpus_haystack))
    for phrase in matches:
        tokens = [t for t in _TOKEN_RE.findall(phrase) if len(t) >= 3 and t not in _QUALIFIER_STOPWORDS]
        if not tokens:
            continue
        if not any(tok in corpus_tokens for tok in tokens):
            return True
    return False


def _subject_words(question: str) -> list[str]:
    """Words of the question that name a place or a subject, without accents."""
    words = re.findall(r"[^\W_]+", unicodedata.normalize("NFC", question).lower())
    plain = all(word.isascii() for word in words)
    phrases = [phrase.split() for phrase in _QUESTION_PHRASES]
    if plain:
        phrases = [[normalize_vi_text(word) for word in phrase] for phrase in phrases]
        phrases = [phrase for phrase in phrases if len(phrase) > 1 or phrase[0] not in _NAME_LIKE_WITHOUT_ACCENTS]
    subject = []
    at = 0
    while at < len(words):
        length = max((len(phrase) for phrase in phrases if words[at:at + len(phrase)] == phrase), default=0)
        if not length:
            subject.append(normalize_vi_text(words[at]))
        at += length or 1
    return subject


def _names_place(question: str, chunk: dict[str, Any]) -> bool:
    subject = _subject_words(question)
    name = _TOKEN_RE.findall(normalize_vi_text(str(chunk.get("canonical_name") or "")))
    return bool(set(name) - _PLACE_KINDS) and any(subject[at:at + len(name)] == name for at in range(len(subject)))


def _is_about_place(question: str, chunk: dict[str, Any]) -> bool:
    """Similar wording is not enough: "Bảo tàng A" and "Bảo tàng B" share most of it, and only one was asked about."""
    if _names_place(question, chunk):
        return True
    name = _TOKEN_RE.findall(normalize_vi_text(str(chunk.get("canonical_name") or "")))
    known = set(name) | set(_TOKEN_RE.findall(normalize_vi_text(str(chunk.get("content") or ""))))
    return set(_subject_words(question)) <= known


def _select_chunks(question: str, chunks: list[dict[str, Any]], similarity_threshold: float) -> list[dict[str, Any]]:
    """Chunks that may support an answer; empty means the question has to be refused."""
    question = spell_out_hcmc(question)
    matched = [
        chunk
        for chunk in chunks
        if (float(chunk.get("similarity") or 0.0) >= similarity_threshold or _names_place(question, chunk))
        and _is_chunk_verified(chunk)
        and _is_about_place(question, chunk)
    ]
    return [] if _has_out_of_scope_location_qualifier(question, matched) else matched


def _refusal_payload() -> dict[str, Any]:
    return {
        "answer": "Chưa có thông tin xác minh cho câu hỏi này. Bạn thử hỏi về một điểm đến khác nhé.",
        "grounded": False,
        "refused_out_of_scope": True,
        "citations": [],
    }


def _strip_retrieval_metadata(content: str) -> str:
    cleaned = re.sub(
        r"\s*Trạng thái xác minh: (?:VERIFIED|UNVERIFIED|STALE)\.\s*Nguồn dữ liệu:.*\.\s*$",
        "",
        content.strip(),
    )
    for code, label in {
        "BEACH": "Biển",
        "MOUNTAIN": "Núi",
        "CULTURE": "Văn hóa",
        "FOOD": "Ẩm thực",
        "ENTERTAINMENT": "Giải trí",
    }.items():
        cleaned = cleaned.replace(f"Danh mục: {code}.", f"Danh mục: {label}.")
    return redact_pii_text(cleaned) or ""


def _build_citations(chunks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "destination_id": str(chunk["destination_id"]),
            "canonical_name": chunk.get("canonical_name") or "Địa điểm",
            "province_code": chunk.get("province_code"),
            "source_name": chunk.get("source_name") or "Gold DB",
            "similarity": round(float(chunk["similarity"]), 4),
            "verification_status": chunk.get("verification_status") or "VERIFIED",
        }
        for chunk in chunks
    ]


def build_grounded_rag_answer(
    query_redacted: str,
    retrieved_chunks: list[dict[str, Any]],
    similarity_threshold: float = RAG_SIMILARITY_THRESHOLD,
) -> dict[str, Any]:
    """Synthesize a 0%-hallucination answer with mandatory Gold citations or explicit refusal."""
    matched = _select_chunks(query_redacted, retrieved_chunks, similarity_threshold)
    if not matched:
        return _refusal_payload()

    lines = [f"Thông tin xác minh cho truy vấn '{query_redacted}':"]
    for idx, chunk in enumerate(matched, start=1):
        name = chunk.get("canonical_name") or "Địa điểm"
        content = _strip_retrieval_metadata(str(chunk.get("content") or ""))
        lines.append(f"[{idx}] {name}: {content}")

    return {
        "answer": "\n".join(lines),
        "grounded": True,
        "refused_out_of_scope": False,
        "citations": _build_citations(matched),
    }


def _estimate_llm_cost_usd(prompt_tokens: int, completion_tokens: int) -> float:
    return round((prompt_tokens * 0.15 + completion_tokens * 0.60) / 1_000_000.0, 6)


def synthesize_rag_answer(
    settings: Settings,
    query_redacted: str,
    retrieved_chunks: list[dict[str, Any]],
    *,
    similarity_threshold: float = RAG_SIMILARITY_THRESHOLD,
) -> RagAnswerResult:
    """Filter verified chunks, enforce refusal/citations, and call configured LLM provider."""
    started = time.monotonic()
    matched = _select_chunks(query_redacted, retrieved_chunks, similarity_threshold)
    if not matched:
        refusal = _refusal_payload()
        elapsed_ms = max(1, int((time.monotonic() - started) * 1000))
        return RagAnswerResult(
            **refusal,
            provider=settings.llm_provider,
            model_name=settings.llm_model if settings.llm_provider not in {"mock", "deterministic"} else "grounded-rag-mock",
            prompt_tokens=max(1, len(query_redacted) // 4),
            completion_tokens=max(1, len(refusal["answer"]) // 4),
            latency_ms=elapsed_ms,
            estimated_cost_usd=0.0,
        )

    provider = settings.llm_provider.strip().lower()
    if provider in {"mock", "deterministic"}:
        result = build_grounded_rag_answer(query_redacted, matched, similarity_threshold=similarity_threshold)
        elapsed_ms = max(1, int((time.monotonic() - started) * 1000))
        return RagAnswerResult(
            **result,
            provider=settings.llm_provider,
            model_name="grounded-rag-mock",
            prompt_tokens=max(1, len(query_redacted) // 4),
            completion_tokens=max(1, len(result["answer"]) // 4),
            latency_ms=elapsed_ms,
            estimated_cost_usd=0.0,
        )

    api_key = settings.llm_api_key.strip()
    if not api_key:
        raise ProviderUnavailableError("LLM_API_KEY is not configured.", timed_out=False)

    context_items = [
        {
            "index": idx,
            "destination_id": str(c["destination_id"]),
            "canonical_name": c.get("canonical_name"),
            "source_name": c.get("source_name"),
            "content": _strip_retrieval_metadata(str(c.get("content") or "")),
        }
        for idx, c in enumerate(matched, start=1)
    ]
    messages = [
        {
            "role": "system",
            "content": (
                "You are TripMind grounded RAG assistant. Answer in Vietnamese strictly using ONLY the provided "
                "verified Gold context items, citing [index]. If the question asks about a different place/country "
                "or facts not supported by the context, output exactly REFUSE_OUT_OF_SCOPE."
            ),
        },
        {
            "role": "user",
            "content": json.dumps({"question": query_redacted, "verified_context": context_items}, ensure_ascii=False),
        },
    ]

    timeout_seconds = min(float(settings.llm_timeout_seconds), 60.0)
    try:
        if provider in {"openai", "openai_compatible"}:
            resp = httpx.post(
                f"{settings.llm_base_url.rstrip('/')}/chat/completions",
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                json={"model": settings.llm_model, "messages": messages, "temperature": 0.1},
                timeout=timeout_seconds,
            )
            if resp.status_code != 200:
                raise ProviderUnavailableError(f"RAG provider returned HTTP {resp.status_code}.", timed_out=False)
            data = resp.json()
            raw_answer = str(data["choices"][0]["message"]["content"]).strip()
            usage = data.get("usage") or {}
            prompt_tokens = int(usage.get("prompt_tokens") or max(1, len(query_redacted) // 4))
            completion_tokens = int(usage.get("completion_tokens") or max(1, len(raw_answer) // 4))
        elif provider == "gemini":
            endpoint = (
                f"https://generativelanguage.googleapis.com/v1beta/models/"
                f"{settings.llm_model}:generateContent"
            )
            resp = httpx.post(
                endpoint,
                headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
                json={
                    "contents": [{"parts": [{"text": json.dumps(messages, ensure_ascii=False)}]}],
                    "generationConfig": {"temperature": 0.1},
                },
                timeout=timeout_seconds,
            )
            if resp.status_code != 200:
                raise ProviderUnavailableError(f"Gemini RAG provider returned HTTP {resp.status_code}.", timed_out=False)
            data = resp.json()
            raw_answer = str(data["candidates"][0]["content"]["parts"][0]["text"]).strip()
            usage = data.get("usageMetadata") or {}
            prompt_tokens = int(usage.get("promptTokenCount") or max(1, len(query_redacted) // 4))
            completion_tokens = int(usage.get("candidatesTokenCount") or max(1, len(raw_answer) // 4))
        else:
            raise ProviderUnavailableError(f"Unsupported LLM provider '{settings.llm_provider}'.", timed_out=False)
    except httpx.TimeoutException as exc:
        raise ProviderUnavailableError("RAG LLM provider timed out.", timed_out=True) from exc
    except httpx.HTTPError as exc:
        raise ProviderUnavailableError(f"RAG LLM transport failure: {type(exc).__name__}", timed_out=False) from exc

    elapsed_ms = max(1, int((time.monotonic() - started) * 1000))
    cost = _estimate_llm_cost_usd(prompt_tokens, completion_tokens)
    if "REFUSE_OUT_OF_SCOPE" in raw_answer or not raw_answer:
        refusal = _refusal_payload()
        return RagAnswerResult(
            **refusal,
            provider=settings.llm_provider,
            model_name=settings.llm_model,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            latency_ms=elapsed_ms,
            estimated_cost_usd=cost,
        )

    return RagAnswerResult(
        answer=redact_pii_text(raw_answer) or raw_answer,
        grounded=True,
        refused_out_of_scope=False,
        citations=_build_citations(matched),
        provider=settings.llm_provider,
        model_name=settings.llm_model,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        latency_ms=elapsed_ms,
        estimated_cost_usd=cost,
    )


def sync_rag_embeddings_db(
    db: Any,
    province_codes: list[str] | None = None,
    *,
    settings: Settings | None = None,
) -> dict[str, int]:
    """Incrementally sync verified Gold destination embeddings inside the FastAPI service DB."""
    contract = contract_from_settings(settings) if settings is not None else resolve_embedding_contract()
    where_clause = "WHERE d.serving_active = TRUE AND d.verification_status = 'VERIFIED'" + (
        " AND d.province_code = ANY(%s)" if province_codes else ""
    )
    params: tuple[Any, ...] = (province_codes,) if province_codes else ()
    rows = db.fetch_all(
        f"""
        SELECT
            d.id::text AS destination_id,
            d.canonical_name,
            d.province_code,
            concat_ws(', ', au.name, NULLIF(province.name, au.name)) AS province_name,
            d.category,
            d.description,
            d.opening_hours_json,
            d.estimated_ticket_price_vnd,
            d.verification_status,
            d.primary_source,
            d.updated_at,
            (
                SELECT string_agg(DISTINCT da.alias_name, ', ')
                FROM destination_aliases da
                WHERE da.destination_id = d.id
            ) AS aliases_text,
            c.source_updated_at AS existing_updated_at,
            c.content AS existing_content,
            c.embedding_version AS existing_embedding_version,
            c.content_hash AS existing_content_hash,
            c.is_active AS existing_is_active
        FROM destinations d
        LEFT JOIN administrative_units au ON au.id = d.administrative_unit_id
        LEFT JOIN administrative_units province
          ON province.unit_code = d.province_code
         AND province.level_type = 'PROVINCE_CITY'
         AND province.is_current = TRUE
        LEFT JOIN knowledge_rag_chunks c ON c.destination_id = d.id AND c.chunk_index = 0
        {where_clause}
        ORDER BY d.province_code ASC, d.canonical_name ASC
        """,
        params,
    )

    upserted = 0
    skipped = 0
    retired = 0
    with db.connection() as conn:
        with conn.cursor() as cur:
            for row in rows:
                content = build_destination_chunk_text(row)
                content_hash = compute_chunk_content_hash(content, contract.version)
                existing_ts = row.get("existing_updated_at")
                dest_ts = row["updated_at"]
                unchanged = (
                    existing_ts is not None
                    and existing_ts >= dest_ts
                    and row.get("existing_embedding_version") == contract.version
                    and (
                        row.get("existing_content_hash") == content_hash
                        or (row.get("existing_content_hash") is None and row.get("existing_content") == content)
                    )
                    and row.get("existing_is_active") is not False
                )
                if unchanged:
                    skipped += 1
                    continue

                vec_literal = format_pgvector_literal(
                    embed_text(content, contract=contract, settings=settings)
                )
                cur.execute(
                    """
                    INSERT INTO knowledge_rag_chunks (
                        destination_id, province_code, chunk_index, content,
                        source_name, source_updated_at, embedding_version, content_hash,
                        is_active, embedding, updated_at
                    )
                    VALUES (%s::uuid, %s, 0, %s, %s, %s, %s, %s, TRUE, %s::vector, NOW())
                    ON CONFLICT (destination_id, chunk_index) DO UPDATE SET
                        province_code = EXCLUDED.province_code,
                        content = EXCLUDED.content,
                        source_name = EXCLUDED.source_name,
                        source_updated_at = EXCLUDED.source_updated_at,
                        embedding_version = EXCLUDED.embedding_version,
                        content_hash = EXCLUDED.content_hash,
                        is_active = TRUE,
                        embedding = EXCLUDED.embedding,
                        updated_at = NOW()
                    """,
                    (
                        row["destination_id"],
                        row["province_code"],
                        content,
                        row["primary_source"],
                        dest_ts,
                        contract.version,
                        content_hash,
                        vec_literal,
                    ),
                )
                upserted += 1

            # Retire chunks whose destination is no longer active or no longer VERIFIED.
            retire_filter = "AND c.province_code = ANY(%s)" if province_codes else ""
            cur.execute(
                f"""
                UPDATE knowledge_rag_chunks c
                SET is_active = FALSE, updated_at = NOW()
                WHERE c.is_active = TRUE
                  {retire_filter}
                  AND NOT EXISTS (
                      SELECT 1 FROM destinations d
                      WHERE d.id = c.destination_id
                        AND d.serving_active = TRUE
                        AND d.verification_status = 'VERIFIED'
                  )
                """,
                params,
            )
            retired = int(cur.rowcount or 0)
            conn.commit()

    return {"chunks_upserted": upserted, "skipped_unchanged": skipped, "chunks_retired": retired}
