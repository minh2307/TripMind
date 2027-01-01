"""Incremental RAG embedding sync from Gold destinations to pgvector (APP-5-01, D02, RSK-016)."""

from __future__ import annotations

import hashlib
import math
import re
import time
from typing import Any

import httpx

from pipelines.tripmind_de.attribute_parser import describe_opening_hours
from pipelines.tripmind_de.observability import observed_pipeline
from pipelines.tripmind_de.settings import PipelineSettings, get_pipeline_settings
from pipelines.tripmind_de.text_utils import normalize_vi_text

EMBEDDING_DIM = 768
DEFAULT_EMBEDDING_PROVIDER = "mock"
DEFAULT_EMBEDDING_MODEL = "semantic-768-v2"
EMBEDDING_VERSION = f"{DEFAULT_EMBEDDING_PROVIDER}:{DEFAULT_EMBEDDING_MODEL}:{EMBEDDING_DIM}"
_TOKEN_RE = re.compile(r"[a-z0-9]+")


def resolve_sync_embedding_contract(settings: PipelineSettings | None = None) -> tuple[str, str, int, str]:
    """Return (provider, model, dimension, version) matching services/api D02 contract."""
    provider = (settings.embedding_provider if settings else DEFAULT_EMBEDDING_PROVIDER).strip().lower()
    model = (settings.embedding_model if settings else DEFAULT_EMBEDDING_MODEL).strip()
    dimension = int(settings.embedding_dimension if settings else EMBEDDING_DIM)
    if dimension not in {768, 1536}:
        raise ValueError(f"Unsupported embedding dimension {dimension}; D02 requires 768 or 1536.")
    return provider, model, dimension, f"{provider}:{model}:{dimension}"


def embed_text_for_sync(
    text: str,
    *,
    dimension: int = EMBEDDING_DIM,
) -> list[float]:
    """Compute deterministic L2-normalized semantic-hash vector matching services/api rag service."""
    if dimension not in {768, 1536}:
        raise ValueError(f"Unsupported embedding dimension {dimension}; D02 requires 768 or 1536.")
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

    vec = [0.0] * dimension
    for feat, weight in features:
        digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
        val = int.from_bytes(digest, "big")
        bucket = val % dimension
        sign = 1.0 if ((val >> 63) & 1) == 0 else -1.0
        vec[bucket] += sign * weight

    l2 = math.sqrt(sum(x * x for x in vec))
    if l2 > 0.0:
        vec = [x / l2 for x in vec]
    return vec


def _format_pgvector(vec: list[float]) -> str:
    return "[" + ",".join(f"{x:.6f}" for x in vec) + "]"


def compute_sync_content_hash(content: str, embedding_version: str) -> str:
    """Compute SHA-256 hash binding content (including aliases) and embedding version."""
    return hashlib.sha256(f"{embedding_version}|{content}".encode("utf-8")).hexdigest()


def _embed_with_retry(
    text: str,
    *,
    provider: str,
    model: str,
    dimension: int,
    max_attempts: int = 3,
    api_key: str = "",
    base_url: str = "https://api.openai.com/v1",
) -> str:
    """Embed text with bounded retry on transient provider failures."""
    if provider in {"mock", "deterministic"}:
        return _format_pgvector(embed_text_for_sync(text, dimension=dimension))

    last_exc: Exception | None = None
    for attempt in range(max_attempts):
        try:
            if not api_key:
                raise RuntimeError("LLM_API_KEY is required for external embedding provider.")
            if provider in {"openai", "openai_compatible"}:
                resp = httpx.post(
                    f"{base_url.rstrip('/')}/embeddings",
                    headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                    json={"model": model, "input": text, "dimensions": dimension},
                    timeout=30.0,
                )
                if resp.status_code != 200:
                    raise RuntimeError(f"Embedding provider HTTP {resp.status_code}")
                vec = resp.json()["data"][0]["embedding"]
            elif provider == "gemini":
                resp = httpx.post(
                    f"https://generativelanguage.googleapis.com/v1beta/models/{model}:embedContent",
                    headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
                    json={"content": {"parts": [{"text": text}]}, "outputDimensionality": dimension},
                    timeout=30.0,
                )
                if resp.status_code != 200:
                    raise RuntimeError(f"Gemini embedding HTTP {resp.status_code}")
                vec = resp.json()["embedding"]["values"]
            else:
                raise RuntimeError(f"Unsupported embedding provider '{provider}'.")

            if not isinstance(vec, list) or len(vec) != dimension:
                raise RuntimeError(f"Embedding dimension mismatch: expected {dimension}")
            return _format_pgvector([float(x) for x in vec])
        except Exception as exc:
            last_exc = exc
            if attempt + 1 < max_attempts:
                time.sleep(0.05 * (attempt + 1))
    raise RuntimeError(f"RAG embedding failed after {max_attempts} attempts: {last_exc}") from last_exc


def _build_chunk_text(row: tuple[Any, ...]) -> str:
    (
        _dest_id,
        canonical_name,
        _province_code,
        province_name,
        category,
        description,
        opening_hours_json,
        ticket_vnd,
        verification_status,
        primary_source,
        _updated_at,
        aliases_text,
        _existing_updated_at,
    ) = row
    hours_text = describe_opening_hours(opening_hours_json)
    ticket_text = f"{int(ticket_vnd):,} VND" if ticket_vnd is not None else "Chưa xác minh"
    parts = [
        f"Địa điểm: {canonical_name}.",
        f"Tỉnh/Thành phố: {province_name or _province_code}.",
        f"Danh mục: {category}.",
    ]
    if aliases_text:
        parts.append(f"Tên gọi khác: {aliases_text}.")
    parts.extend(
        [
            f"Mô tả: {description or 'Chưa có mô tả chi tiết.'}",
            f"Giờ mở cửa: {hours_text}.",
            f"Giá vé tham khảo: {ticket_text}.",
            f"Trạng thái xác minh: {verification_status}.",
            f"Nguồn dữ liệu: {primary_source}.",
        ]
    )
    return " ".join(parts)


@observed_pipeline("sync_rag_embeddings")
def sync_rag_embeddings(
    db_conn: Any,
    province_codes: list[str] | None = None,
    *,
    settings: PipelineSettings | None = None,
) -> dict[str, int]:
    """Refresh changed Gold content/aliases/model even when source timestamp is unchanged, and retire stale/removed chunks."""
    import os

    provider, model, dimension, version = resolve_sync_embedding_contract(settings or get_pipeline_settings())
    api_key = os.getenv("LLM_API_KEY", "").strip()
    base_url = os.getenv("LLM_BASE_URL", "https://api.openai.com/v1")

    with db_conn.cursor() as cur:
        cur.execute("SELECT to_regclass('public.knowledge_rag_chunks')")
        reg = cur.fetchone()
        table_exists = (reg[0] if isinstance(reg, tuple) else reg.get("to_regclass")) if reg else None
        if table_exists is None:
            return {"chunks_upserted": 0, "skipped_unchanged": 0}

        where_clause = "WHERE d.serving_active = TRUE AND d.verification_status = 'VERIFIED'" + (
            " AND d.province_code = ANY(%s)" if province_codes else ""
        )
        params: tuple[Any, ...] = (province_codes,) if province_codes else ()
        cur.execute(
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
            LEFT JOIN administrative_units au
              ON au.id = d.administrative_unit_id
            LEFT JOIN administrative_units province
              ON province.unit_code = d.province_code
             AND province.level_type = 'PROVINCE_CITY'
             AND province.is_current = TRUE
            LEFT JOIN knowledge_rag_chunks c
              ON c.destination_id = d.id AND c.chunk_index = 0
            {where_clause}
            ORDER BY d.province_code ASC, d.canonical_name ASC
            """,
            params,
        )
        rows = cur.fetchall()

        upserted = 0
        skipped = 0
        for row in rows:
            if isinstance(row, dict):
                row_tuple = (
                    row["destination_id"],
                    row["canonical_name"],
                    row["province_code"],
                    row["province_name"],
                    row["category"],
                    row["description"],
                    row["opening_hours_json"],
                    row["estimated_ticket_price_vnd"],
                    row["verification_status"],
                    row["primary_source"],
                    row["updated_at"],
                    row["aliases_text"],
                    row["existing_updated_at"],
                    row.get("existing_content"),
                    row.get("existing_embedding_version"),
                    row.get("existing_content_hash"),
                    row.get("existing_is_active"),
                )
            else:
                row_tuple = row

            dest_id = row_tuple[0]
            province_code = row_tuple[2]
            primary_source = row_tuple[9]
            dest_updated_at = row_tuple[10]
            existing_updated_at = row_tuple[12]
            existing_content = row_tuple[13] if len(row_tuple) > 13 else None
            existing_version = row_tuple[14] if len(row_tuple) > 14 else None
            existing_hash = row_tuple[15] if len(row_tuple) > 15 else None
            existing_active = row_tuple[16] if len(row_tuple) > 16 else True

            content = _build_chunk_text(row_tuple[:13])
            content_hash = compute_sync_content_hash(content, version)
            unchanged = (
                existing_updated_at is not None
                and existing_updated_at >= dest_updated_at
                and existing_version == version
                and (existing_hash == content_hash or (existing_hash is None and existing_content == content))
                and existing_active is not False
            )
            if unchanged:
                skipped += 1
                continue

            vec_literal = _embed_with_retry(
                content,
                provider=provider,
                model=model,
                dimension=dimension,
                api_key=api_key,
                base_url=base_url,
            )
            cur.execute(
                """
                INSERT INTO knowledge_rag_chunks (
                    destination_id, province_code, chunk_index, content,
                    source_name, source_updated_at, embedding_version, embedding,
                    content_hash, is_active, updated_at
                )
                VALUES (%s::uuid, %s, 0, %s, %s, %s, %s, %s::vector, %s, TRUE, NOW())
                ON CONFLICT (destination_id, chunk_index) DO UPDATE SET
                    province_code = EXCLUDED.province_code,
                    content = EXCLUDED.content,
                    source_name = EXCLUDED.source_name,
                    source_updated_at = EXCLUDED.source_updated_at,
                    embedding_version = EXCLUDED.embedding_version,
                    embedding = EXCLUDED.embedding,
                    content_hash = EXCLUDED.content_hash,
                    is_active = TRUE,
                    updated_at = NOW()
                """,
                (dest_id, province_code, content, primary_source, dest_updated_at, version, vec_literal, content_hash),
            )
            upserted += 1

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
        retired = int(getattr(cur, "rowcount", 0) or 0)
        db_conn.commit()
        result = {"chunks_upserted": upserted, "skipped_unchanged": skipped}
        if retired > 0:
            result["chunks_retired"] = retired
        return result
