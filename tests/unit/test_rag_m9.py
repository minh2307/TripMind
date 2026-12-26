"""Unit tests for APP-5 AI RAG (M9 pgvector) and APP-1-04 Quarantine Resolve."""

from __future__ import annotations

import math
import sys
import uuid
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
API_DIR = ROOT / "services" / "api"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(API_DIR) not in sys.path:
    sys.path.insert(0, str(API_DIR))

from auth_helpers import FakeSecurityRedis, issue_test_token
from app.core.config import Settings, get_settings
from app.main import create_app
from app.modules.rag.service import build_grounded_rag_answer, embed_text


def _cosine(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b))


def test_embed_text_768_vietnamese_accent_similarity() -> None:
    v_accent = embed_text("Phố cổ Hội An di sản văn hóa")
    v_plain = embed_text("pho co hoi an di san van hoa")
    v_other = embed_text("Tháp Eiffel Paris nước Pháp")

    assert len(v_accent) == 768
    assert math.isclose(math.sqrt(sum(x * x for x in v_accent)), 1.0, rel_tol=1e-5)
    assert _cosine(v_accent, v_plain) > 0.85
    assert _cosine(v_accent, v_other) < 0.25


def test_grounded_rag_answer_citations_and_out_of_scope_refusal() -> None:
    chunks = [
        {
            "destination_id": str(uuid.uuid4()),
            "canonical_name": "Bãi biển Mỹ Khê",
            "province_code": "48",
            "content": "Bãi biển Mỹ Khê Đà Nẵng nổi tiếng cát trắng mịn.",
            "source_name": "OSM_OVERPASS_GEOFABRIK",
            "verification_status": "VERIFIED",
            "similarity": 0.72,
        }
    ]
    ok = build_grounded_rag_answer("Bãi biển Mỹ Khê", chunks)
    assert ok["grounded"] is True
    assert ok["refused_out_of_scope"] is False
    assert len(ok["citations"]) == 1
    assert ok["citations"][0]["source_name"] == "OSM_OVERPASS_GEOFABRIK"

    low_chunks = [{**chunks[0], "similarity": 0.05}]
    refused = build_grounded_rag_answer("Tháp Eiffel Paris", low_chunks)
    assert refused["grounded"] is False
    assert refused["refused_out_of_scope"] is True
    assert refused["citations"] == []
    assert "Chưa có thông tin xác minh" in refused["answer"]


def test_unverified_and_stale_chunks_are_never_labeled_verified() -> None:
    for status in ("UNVERIFIED", "STALE"):
        chunks = [
            {
                "destination_id": str(uuid.uuid4()),
                "canonical_name": "Điểm chưa kiểm định",
                "province_code": "48",
                "content": f"Trạng thái xác minh: {status}. Nguồn dữ liệu: USER.",
                "source_name": "USER",
                "verification_status": status,
                "similarity": 0.95,
            }
        ]
        res = build_grounded_rag_answer("Điểm chưa kiểm định", chunks)
        assert res["grounded"] is False
        assert res["refused_out_of_scope"] is True
        assert res["citations"] == []
        assert "Thông tin xác minh" not in res["answer"]
        assert "Chưa có thông tin xác minh" in res["answer"]


def test_same_poi_name_with_out_of_scope_location_is_refused() -> None:
    chunks = [
        {
            "destination_id": str(uuid.uuid4()),
            "canonical_name": "Phố cổ Hội An",
            "province_name": "Đà Nẵng",
            "province_code": "48",
            "content": "Địa điểm: Phố cổ Hội An. Tỉnh/Thành phố: Đà Nẵng. Di sản văn hóa thế giới.",
            "source_name": "WIKIDATA",
            "verification_status": "VERIFIED",
            "similarity": 0.81,
        }
    ]
    refused = build_grounded_rag_answer("Phố cổ Hội An ở Paris nước Pháp có gì?", chunks)
    assert refused["grounded"] is False
    assert refused["refused_out_of_scope"] is True
    assert refused["citations"] == []
    assert "Chưa có thông tin xác minh" in refused["answer"]


def test_rag_api_pii_redaction_spend_cap_and_quarantine_resolve_rbac() -> None:
    class _FakeDB:
        def __init__(self, spend_usd: float = 0.0) -> None:
            self.spend_usd = spend_usd
            self.executed: list[tuple[str, tuple]] = []
            self.queries: list[tuple[str, tuple]] = []

        def fetch_one(self, sql: str, _params: tuple = ()):
            if "SUM(estimated_cost_usd)" in sql:
                return {"total_usd": self.spend_usd}
            return None

        def fetch_all(self, sql: str, params: tuple = ()):
            self.queries.append((sql, params))
            return [
                {
                    "destination_id": str(uuid.uuid4()),
                    "canonical_name": "Phố cổ Hội An",
                    "province_code": "48",
                    "content": "Di sản văn hóa Hội An liên hệ guide@example.com.",
                    "source_name": "WIKIDATA",
                    "verification_status": "VERIFIED",
                    "similarity": 0.65,
                }
            ]

        def execute(self, sql: str, params: tuple = ()) -> int:
            self.executed.append((sql, params))
            return 1

    app = create_app()
    app.state.redis = FakeSecurityRedis()
    fake_db = _FakeDB(spend_usd=0.0)
    app.state.db = fake_db
    client = TestClient(app)

    user_token = issue_test_token(app, str(uuid.uuid4()), "TRAVELER")
    admin_token = issue_test_token(app, str(uuid.uuid4()), "DATA_ADMIN")

    # PII must be redacted from both question_redacted and answer context
    resp = client.post(
        "/api/v1/ai/knowledge-query",
        headers={"Authorization": f"Bearer {user_token}"},
        json={"question": "Phố cổ Hội An liên hệ user@example.com sdt 0905123456"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert "user@example.com" not in body["question_redacted"]
    assert "0905123456" not in body["question_redacted"]
    assert "guide@example.com" not in body["answer"]
    assert body["grounded"] is True
    assert body["embedding_version"].endswith(":768")
    assert "verification_status = 'VERIFIED'" in fake_db.queries[0][0]
    assert "is_active = TRUE" in fake_db.queries[0][0]
    assert "embedding_version = %s" in fake_db.queries[0][0]

    # Spend cap exceeded returns 429
    fake_db.spend_usd = 100.0
    cap_resp = client.post(
        "/api/v1/ai/knowledge-query",
        headers={"Authorization": f"Bearer {user_token}"},
        json={"question": "Hội An có gì?"},
    )
    assert cap_resp.status_code == 429
    assert cap_resp.json()["error_code"] == "LLM_SPEND_CAP_EXCEEDED"

    # Quarantine resolve enforces Admin role
    q_id = str(uuid.uuid4())
    forbid = client.post(
        f"/api/v1/quarantine/{q_id}/resolve",
        headers={"Authorization": f"Bearer {user_token}"},
        json={"resolution": "APPROVED_REPLAY"},
    )
    assert forbid.status_code == 403

    app.state.iceberg = type("MissingQuarantine", (), {"get_quarantine_record": lambda self, _: None})()
    ok_res = client.post(
        f"/api/v1/quarantine/{q_id}/resolve",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"resolution": "APPROVED_REPLAY", "note": "Verified coordinates"},
    )
    assert ok_res.status_code == 404
    assert ok_res.json()["error_code"] == "QUARANTINE_NOT_FOUND"


def test_rag_api_records_genuine_provider_usage_and_handles_outage(monkeypatch) -> None:
    import httpx

    class _FakeDB:
        def __init__(self) -> None:
            self.usage_writes: list[tuple] = []

        def fetch_one(self, sql: str, _params: tuple = ()):
            if "SUM(estimated_cost_usd)" in sql:
                return {"total_usd": 0.0}
            return None

        def fetch_all(self, _sql: str, _params: tuple = ()):
            return [
                {
                    "destination_id": str(uuid.uuid4()),
                    "canonical_name": "Phố cổ Hội An",
                    "province_code": "48",
                    "content": "Di sản văn hóa Hội An.",
                    "source_name": "WIKIDATA",
                    "verification_status": "VERIFIED",
                    "similarity": 0.78,
                }
            ]

        def execute(self, sql: str, params: tuple = ()) -> int:
            if "INSERT INTO llm_usage_metrics" in sql:
                self.usage_writes.append(params)
            return 1

    app = create_app()
    app.state.redis = FakeSecurityRedis()
    fake_db = _FakeDB()
    app.state.db = fake_db
    app.dependency_overrides[get_settings] = lambda: Settings(
        llm_provider="openai",
        llm_model="gpt-4o-mini",
        llm_api_key="test-key",
        embedding_provider="mock",
        embedding_model="semantic-768-v2",
        embedding_dimension=768,
    )
    client = TestClient(app)
    token = issue_test_token(app, str(uuid.uuid4()), "TRAVELER")

    class _OkResponse:
        status_code = 200

        @staticmethod
        def json():
            return {
                "choices": [{"message": {"content": "[1] Phố cổ Hội An là di sản văn hóa."}}],
                "usage": {"prompt_tokens": 120, "completion_tokens": 35},
            }

    monkeypatch.setattr(httpx, "post", lambda *args, **kwargs: _OkResponse())
    ok = client.post(
        "/api/v1/ai/knowledge-query",
        headers={"Authorization": f"Bearer {token}"},
        json={"question": "Phố cổ Hội An có gì đặc biệt?"},
    )
    assert ok.status_code == 200
    assert ok.json()["citations"][0]["source_name"] == "WIKIDATA"
    assert len(fake_db.usage_writes) == 1
    _uid, prov, model, p_tok, c_tok, _lat, cost, status = fake_db.usage_writes[0]
    assert prov == "openai"
    assert model == "gpt-4o-mini"
    assert p_tok == 120
    assert c_tok == 35
    assert cost > 0.0
    assert status == "SUCCESS"

    def _timeout_post(*_args, **_kwargs):
        raise httpx.ReadTimeout("timed out")

    monkeypatch.setattr(httpx, "post", _timeout_post)
    outage = client.post(
        "/api/v1/ai/knowledge-query",
        headers={"Authorization": f"Bearer {token}"},
        json={"question": "Phố cổ Hội An mở cửa mấy giờ?"},
    )
    assert outage.status_code == 503
    assert outage.json()["error_code"] == "AI_UNAVAILABLE"
    assert fake_db.usage_writes[-1][-1] == "TIMEOUT"
