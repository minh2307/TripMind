"""Live Docker Integration Test for APP-5 (TC-APP-004 RAG pgvector) & APP-1-04."""

from __future__ import annotations

import os
import sys
import uuid
from pathlib import Path

import httpx
import psycopg
import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pipelines.tripmind_de.rag_embeddings_sync import sync_rag_embeddings
from pipelines.tripmind_de.settings import get_pipeline_settings

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_INTEGRATION_TESTS") != "1",
    reason="Set RUN_INTEGRATION_TESTS=1 with live Docker stack to execute E2E RAG tests",
)


def test_tc_app_004_pgvector_hnsw_rag_and_quarantine_resolve() -> None:
    settings = get_pipeline_settings()
    api_url = os.getenv("API_BASE_URL", "http://localhost:8000")

    ddl = (ROOT / "sql" / "postgis" / "06_ai_rag_pgvector_schema.sql").read_text(encoding="utf-8")
    with psycopg.connect(settings.database_url) as conn:
        with conn.cursor() as cur:
            cur.execute(ddl)
            conn.commit()

        # First sync ensures all Gold destinations are embedded; second sync must be incremental no-op
        sync_rag_embeddings(conn)
        second_sync = sync_rag_embeddings(conn)
        assert second_sync["chunks_upserted"] == 0
        assert second_sync["skipped_unchanged"] >= 1

        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT indexdef
                FROM pg_indexes
                WHERE tablename = 'knowledge_rag_chunks'
                  AND indexname = 'idx_rag_chunks_embedding_hnsw'
                """
            )
            idx_row = cur.fetchone()
            assert idx_row is not None and "hnsw" in idx_row[0].lower()

    with httpx.Client(base_url=api_url, timeout=15.0) as client:
        traveler_login = client.post(
            "/api/v1/auth/login",
            json={"email": "demo@tripmind.vn", "password": os.getenv("BOOTSTRAP_DEMO_PASSWORD", "TripMindDemo2026!")},
        )
        assert traveler_login.status_code == 200, traveler_login.text
        traveler_headers = {"Authorization": f"Bearer {traveler_login.json()['access_token']}"}

        admin_login = client.post(
            "/api/v1/auth/login",
            json={"email": "admin@tripmind.vn", "password": os.getenv("BOOTSTRAP_ADMIN_PASSWORD", "TripMindAdmin2026!")},
        )
        assert admin_login.status_code == 200, admin_login.text
        admin_headers = {"Authorization": f"Bearer {admin_login.json()['access_token']}"}

        # 1. In-scope grounded query (< 6000 ms, mandatory Gold citations)
        in_scope = client.post(
            "/api/v1/ai/knowledge-query",
            headers=traveler_headers,
            json={"question": "Bãi biển Mỹ Khê ở Đà Nẵng có đặc điểm gì?", "top_k": 3},
        )
        assert in_scope.status_code == 200, in_scope.text
        in_data = in_scope.json()
        assert in_data["grounded"] is True
        assert in_data["refused_out_of_scope"] is False
        assert len(in_data["citations"]) >= 1
        assert in_data["latency_ms"] < 6000

        # 2. Out-of-scope query -> 0% hallucination explicit refusal
        out_scope = client.post(
            "/api/v1/ai/knowledge-query",
            headers=traveler_headers,
            json={"question": "Tháp Eiffel ở Paris Pháp giá vé bao nhiêu?", "top_k": 3},
        )
        assert out_scope.status_code == 200, out_scope.text
        out_data = out_scope.json()
        assert out_data["grounded"] is False
        assert out_data["refused_out_of_scope"] is True
        assert out_data["citations"] == []
        assert "Chưa có thông tin xác minh" in out_data["answer"]

        # 3. APP-1-04 Quarantine resolve endpoint
        q_resp = client.post(
            f"/api/v1/quarantine/{uuid.uuid4()}/resolve",
            headers=admin_headers,
            json={"resolution": "DISCARDED", "note": "Duplicate test record"},
        )
        assert q_resp.status_code == 200, q_resp.text
        assert q_resp.json()["status"] == "RESOLVED"
