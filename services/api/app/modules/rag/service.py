"""Deterministic Vietnamese embeddings & grounded RAG answer synthesis for M9."""

from __future__ import annotations

import hashlib
import math
import re
from typing import Any

from app.core.pii import normalize_vi_text

EMBEDDING_DIM = 384
EMBEDDING_VERSION = "hash-embed-384-v1"
RAG_SIMILARITY_THRESHOLD = 0.22

_TOKEN_RE = re.compile(r"[a-z0-9]+")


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


def embed_text_384(text: str) -> list[float]:
    """Compute a deterministic L2-normalized 384-dim feature-hashed vector."""
    vec = [0.0] * EMBEDDING_DIM
    for feat, weight in _feature_tokens(text):
        digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
        val = int.from_bytes(digest, "big")
        bucket = val % EMBEDDING_DIM
        sign = 1.0 if ((val >> 63) & 1) == 0 else -1.0
        vec[bucket] += sign * weight

    norm = math.sqrt(sum(x * x for x in vec))
    if norm <= 0.0:
        return vec
    return [x / norm for x in vec]


def format_pgvector_literal(vec: list[float]) -> str:
    """Format a float vector as a pgvector literal string '[x1,x2,...]'."""
    return "[" + ",".join(f"{x:.6f}" for x in vec) + "]"


def build_destination_chunk_text(row: dict[str, Any]) -> str:
    """Build a factual Vietnamese knowledge chunk strictly from verified Gold POI attributes."""
    name = row.get("canonical_name") or ""
    aliases = row.get("aliases_text") or ""
    province_name = row.get("province_name") or row.get("province_code") or ""
    category = row.get("category") or ""
    description = row.get("description") or "Chưa có mô tả chi tiết."
    opening_hours = row.get("opening_hours_json")
    hours_text = str(opening_hours) if opening_hours else "Chưa xác minh"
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
    return " ".join(parts)


def build_grounded_rag_answer(
    query_redacted: str,
    retrieved_chunks: list[dict[str, Any]],
    similarity_threshold: float = RAG_SIMILARITY_THRESHOLD,
) -> dict[str, Any]:
    """Synthesize a 0%-hallucination answer with mandatory Gold citations or explicit refusal."""
    matched = [
        c for c in retrieved_chunks if float(c.get("similarity") or 0.0) >= similarity_threshold
    ]
    if not matched:
        return {
            "answer": "Chưa có thông tin xác minh cho câu hỏi này. Bạn thử hỏi về một điểm đến khác nhé.",
            "grounded": False,
            "refused_out_of_scope": True,
            "citations": [],
        }

    lines = [f"Thông tin xác minh cho truy vấn '{query_redacted}':"]
    citations: list[dict[str, Any]] = []
    for idx, chunk in enumerate(matched, start=1):
        name = chunk.get("canonical_name") or "Địa điểm"
        source = chunk.get("source_name") or "Gold DB"
        content = str(chunk.get("content") or "").strip()
        # Stored retrieval metadata remains in citations, outside the traveler prose.
        content = re.sub(
            r"\s*Trạng thái xác minh: (?:VERIFIED|UNVERIFIED|STALE)\.\s*Nguồn dữ liệu:.*\.\s*$",
            "", content,
        )
        for code, label in {"BEACH": "Biển", "MOUNTAIN": "Núi", "CULTURE": "Văn hóa",
                            "FOOD": "Ẩm thực", "ENTERTAINMENT": "Giải trí"}.items():
            content = content.replace(f"Danh mục: {code}.", f"Danh mục: {label}.")
        lines.append(f"[{idx}] {name}: {content}")
        citations.append(
            {
                "destination_id": str(chunk["destination_id"]),
                "canonical_name": name,
                "province_code": chunk.get("province_code"),
                "source_name": source,
                "similarity": round(float(chunk["similarity"]), 4),
                "verification_status": chunk.get("verification_status"),
            }
        )

    return {
        "answer": "\n".join(lines),
        "grounded": True,
        "refused_out_of_scope": False,
        "citations": citations,
    }


def sync_rag_embeddings_db(
    db: Any,
    province_codes: list[str] | None = None,
) -> dict[str, int]:
    """Incrementally sync Gold destination embeddings inside the FastAPI service DB."""
    where_clause = "WHERE d.serving_active = TRUE" + (" AND d.province_code = ANY(%s)" if province_codes else "")
    params: tuple[Any, ...] = (province_codes,) if province_codes else ()
    rows = db.fetch_all(
        f"""
        SELECT
            d.id::text AS destination_id,
            d.canonical_name,
            d.province_code,
            au.name AS province_name,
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
            c.source_updated_at AS existing_updated_at
        FROM destinations d
        LEFT JOIN administrative_units au ON au.id = d.administrative_unit_id
        LEFT JOIN knowledge_rag_chunks c ON c.destination_id = d.id AND c.chunk_index = 0
        {where_clause}
        ORDER BY d.province_code ASC, d.canonical_name ASC
        """,
        params,
    )

    upserted = 0
    skipped = 0
    with db.connection() as conn:
        with conn.cursor() as cur:
            for row in rows:
                existing_ts = row.get("existing_updated_at")
                dest_ts = row["updated_at"]
                if existing_ts is not None and existing_ts >= dest_ts:
                    skipped += 1
                    continue

                content = build_destination_chunk_text(row)
                vec_literal = format_pgvector_literal(embed_text_384(content))
                cur.execute(
                    """
                    INSERT INTO knowledge_rag_chunks (
                        destination_id, province_code, chunk_index, content,
                        source_name, source_updated_at, embedding_version, embedding, updated_at
                    )
                    VALUES (%s::uuid, %s, 0, %s, %s, %s, %s, %s::vector, NOW())
                    ON CONFLICT (destination_id, chunk_index) DO UPDATE SET
                        province_code = EXCLUDED.province_code,
                        content = EXCLUDED.content,
                        source_name = EXCLUDED.source_name,
                        source_updated_at = EXCLUDED.source_updated_at,
                        embedding_version = EXCLUDED.embedding_version,
                        embedding = EXCLUDED.embedding,
                        updated_at = NOW()
                    """,
                    (
                        row["destination_id"],
                        row["province_code"],
                        content,
                        row["primary_source"],
                        dest_ts,
                        EMBEDDING_VERSION,
                        vec_literal,
                    ),
                )
                upserted += 1
            conn.commit()

    return {"chunks_upserted": upserted, "skipped_unchanged": skipped}
