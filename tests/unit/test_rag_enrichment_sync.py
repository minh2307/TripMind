"""Enrichment, alias/model hash refresh, tombstone retirement, and retry observability tests (T030)."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest

from pipelines.tripmind_de.rag_embeddings_sync import (
    _build_chunk_text,
    compute_sync_content_hash,
    sync_rag_embeddings,
)
from pipelines.tripmind_de.settings import PipelineSettings


def _make_settings(provider: str = "mock", model: str = "semantic-768-v2", dim: int = 768) -> PipelineSettings:
    return PipelineSettings(
        repo_root=Path("."),
        database_url="postgresql://u:p@localhost:5432/db",
        redis_url="redis://localhost:6379/0",
        minio_endpoint="http://localhost:9000",
        minio_root_user="u",
        minio_root_password="p",
        minio_bucket="b",
        iceberg_rest_uri="http://localhost:8181",
        kafka_bootstrap_servers="localhost:9092",
        freshness_sla_days=30,
        volume_anomaly_drop_threshold=0.20,
        embedding_provider=provider,
        embedding_model=model,
        embedding_dimension=dim,
    )


def test_changed_description_updates_embedding_at_same_source_revision_and_rerun_skips():
    stamp = datetime(2026, 12, 1, tzinfo=timezone.utc)
    base = (
        "00000000-0000-4000-8000-000000000001",
        "Bảo tàng",
        "48",
        "Phường Hải Châu",
        "CULTURE",
        "Mô tả mới đã đối chiếu.",
        None,
        None,
        "STALE",
        "OSM_OVERPASS_GEOFABRIK",
        stamp,
        "",
        stamp,
    )

    class Connection:
        rows = [(*base, "Mô tả cũ", "hash-384-v1")]
        writes = []

        def cursor(self):
            return self

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def execute(self, sql, params=()):
            if "INSERT INTO knowledge_rag_chunks" in sql:
                self.writes.append(params)

        def fetchone(self):
            return ("knowledge_rag_chunks",)

        def fetchall(self):
            return self.rows

        def commit(self):
            pass

    connection = Connection()
    assert sync_rag_embeddings(connection) == {"chunks_upserted": 1, "skipped_unchanged": 0}
    assert connection.writes[0][2] == _build_chunk_text(base)
    assert connection.writes[0][4] == stamp
    connection.rows = [(*base, _build_chunk_text(base), connection.writes[0][5])]
    connection.writes = []
    assert sync_rag_embeddings(connection) == {"chunks_upserted": 0, "skipped_unchanged": 1}
    assert connection.writes == []


def test_alias_and_model_change_refresh_without_timestamp_change_and_retires_removed():
    stamp = datetime(2026, 12, 1, tzinfo=timezone.utc)
    row_v1 = (
        "00000000-0000-4000-8000-000000000002",
        "Chùa Cầu",
        "48",
        "Đà Nẵng",
        "CULTURE",
        "Di tích lịch sử.",
        None,
        None,
        "VERIFIED",
        "WIKIDATA",
        stamp,
        "Lai Viễn Kiều",
        stamp,
    )
    content_v1 = _build_chunk_text(row_v1)
    version_v1 = "mock:semantic-768-v2:768"
    hash_v1 = compute_sync_content_hash(content_v1, version_v1)

    class _Conn:
        def __init__(self) -> None:
            self.rows = [(*row_v1, content_v1, version_v1, hash_v1, True)]
            self.writes: list[tuple] = []
            self.retired_queries: list[str] = []
            self.rowcount = 0
            self._last_sql = ""

        def cursor(self):
            return self

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def execute(self, sql, params=()):
            self._last_sql = sql
            if "INSERT INTO knowledge_rag_chunks" in sql:
                self.writes.append(params)
                self.rowcount = 1
            elif "UPDATE knowledge_rag_chunks" in sql:
                self.retired_queries.append(sql)
                self.rowcount = 2
            else:
                self.rowcount = 0

        def fetchone(self):
            return ("knowledge_rag_chunks",)

        def fetchall(self):
            return self.rows

        def commit(self):
            pass

    conn = _Conn()
    # 1. Alias changed at identical updated_at -> must refresh and also report retired chunks
    row_alias_changed = (*row_v1[:11], "Lai Viễn Kiều, Japanese Covered Bridge", stamp)
    conn.rows = [(*row_alias_changed, content_v1, version_v1, hash_v1, True)]
    res_alias = sync_rag_embeddings(conn, settings=_make_settings())
    assert res_alias == {"chunks_upserted": 1, "skipped_unchanged": 0, "chunks_retired": 2}
    assert len(conn.writes) == 1
    assert len(conn.retired_queries) == 1

    # 2. Model changed with identical text & timestamp -> must re-embed under new version
    new_content = _build_chunk_text(row_alias_changed)
    new_hash_v1 = compute_sync_content_hash(new_content, version_v1)
    conn.rows = [(*row_alias_changed, new_content, version_v1, new_hash_v1, True)]
    conn.writes = []
    res_model = sync_rag_embeddings(conn, settings=_make_settings(model="semantic-768-v3"))
    assert res_model["chunks_upserted"] == 1
    assert conn.writes[0][5] == "mock:semantic-768-v3:768"


def test_embedding_transient_failure_retries_and_persistent_failure_raises(monkeypatch):
    import httpx

    stamp = datetime(2026, 12, 1, tzinfo=timezone.utc)
    row = (
        "00000000-0000-4000-8000-000000000003",
        "Bà Nà Hills",
        "48",
        "Đà Nẵng",
        "ENTERTAINMENT",
        "Khu du lịch.",
        None,
        None,
        "VERIFIED",
        "WIKIDATA",
        stamp,
        "",
        None,
        None,
        None,
        None,
        None,
    )

    class _Conn:
        def cursor(self):
            return self

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def execute(self, _sql, _params=()):
            self.rowcount = 0

        def fetchone(self):
            return ("knowledge_rag_chunks",)

        def fetchall(self):
            return [row]

        def commit(self):
            pass

    monkeypatch.setenv("LLM_API_KEY", "test-key")
    attempts = {"count": 0}

    class _OkEmbed:
        status_code = 200

        @staticmethod
        def json():
            return {"data": [{"embedding": [0.01] * 768}]}

    def _flaky_post(*_args, **_kwargs):
        attempts["count"] += 1
        if attempts["count"] < 2:
            raise httpx.ReadTimeout("transient")
        return _OkEmbed()

    monkeypatch.setattr(httpx, "post", _flaky_post)
    res = sync_rag_embeddings(_Conn(), settings=_make_settings(provider="openai", model="text-embedding-3-small"))
    assert res == {"chunks_upserted": 1, "skipped_unchanged": 0}
    assert attempts["count"] == 2

    def _always_fail(*_args, **_kwargs):
        raise httpx.ReadTimeout("down")

    monkeypatch.setattr(httpx, "post", _always_fail)
    with pytest.raises(RuntimeError, match="failed after 3 attempts"):
        sync_rag_embeddings(_Conn(), settings=_make_settings(provider="openai", model="text-embedding-3-small"))
