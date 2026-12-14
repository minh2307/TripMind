"""Incremental RAG embedding sync from Gold destinations to pgvector (APP-5-01, RSK-016)."""

from __future__ import annotations

import hashlib
import math
import re
from typing import Any

from pipelines.tripmind_de.observability import observed_pipeline
from pipelines.tripmind_de.text_utils import normalize_vi_text

EMBEDDING_DIM = 384
EMBEDDING_VERSION = "hash-embed-384-v1"
_TOKEN_RE = re.compile(r"[a-z0-9]+")


def _embed_text_384(text: str) -> str:
    """Compute deterministic 384-dim pgvector literal matching services/api rag service."""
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

    vec = [0.0] * EMBEDDING_DIM
    for feat, weight in features:
        digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
        val = int.from_bytes(digest, "big")
        bucket = val % EMBEDDING_DIM
        sign = 1.0 if ((val >> 63) & 1) == 0 else -1.0
        vec[bucket] += sign * weight

    l2 = math.sqrt(sum(x * x for x in vec))
    if l2 > 0.0:
        vec = [x / l2 for x in vec]
    return "[" + ",".join(f"{x:.6f}" for x in vec) + "]"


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
    hours_text = str(opening_hours_json) if opening_hours_json else "Chưa xác minh"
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
) -> dict[str, int]:
    """Refresh changed Gold content even when its original source edit time is unchanged."""
    with db_conn.cursor() as cur:
        cur.execute("SELECT to_regclass('public.knowledge_rag_chunks')")
        reg = cur.fetchone()
        table_exists = (reg[0] if isinstance(reg, tuple) else reg.get("to_regclass")) if reg else None
        if table_exists is None:
            return {"chunks_upserted": 0, "skipped_unchanged": 0}

        where_clause = "WHERE d.province_code = ANY(%s)" if province_codes else ""
        params: tuple[Any, ...] = (province_codes,) if province_codes else ()
        cur.execute(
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
                c.source_updated_at AS existing_updated_at,
                c.content AS existing_content,
                c.embedding_version AS existing_embedding_version
            FROM destinations d
            LEFT JOIN administrative_units au
              ON au.id = d.administrative_unit_id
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
                )
            else:
                row_tuple = row

            dest_id = row_tuple[0]
            province_code = row_tuple[2]
            primary_source = row_tuple[9]
            dest_updated_at = row_tuple[10]
            existing_updated_at = row_tuple[12]

            content = _build_chunk_text(row_tuple[:13])
            if (existing_updated_at is not None and existing_updated_at >= dest_updated_at
                    and row_tuple[13] == content and row_tuple[14] == EMBEDDING_VERSION):
                skipped += 1
                continue

            vec_literal = _embed_text_384(content)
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
                (dest_id, province_code, content, primary_source, dest_updated_at, EMBEDDING_VERSION, vec_literal),
            )
            upserted += 1

        db_conn.commit()
        return {"chunks_upserted": upserted, "skipped_unchanged": skipped}
