"""Enrichment must refresh retrieval content without forging a newer source edit."""

from datetime import datetime, timezone

from pipelines.tripmind_de.rag_embeddings_sync import _build_chunk_text, sync_rag_embeddings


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
