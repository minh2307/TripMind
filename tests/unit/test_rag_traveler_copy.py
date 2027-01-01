"""User answers retain destination facts without exposing retrieval metadata."""

import pytest

from app.modules.rag.service import build_destination_chunk_text, build_grounded_rag_answer
from pipelines.tripmind_de.rag_embeddings_sync import _build_chunk_text


def test_answer_hides_source_and_status_metadata_but_preserves_citations():
    content = build_destination_chunk_text({
        "canonical_name": "Bãi biển Mỹ Khê", "province_name": "Đà Nẵng", "category": "BEACH",
        "description": "Bãi biển có cát trắng.", "primary_source": "OSM_OVERPASS_GEOFABRIK",
        "verification_status": "VERIFIED",
    })
    answer = build_grounded_rag_answer("Mỹ Khê", [{
        "destination_id": "test-destination", "canonical_name": "Bãi biển Mỹ Khê",
        "content": content, "source_name": "OSM_OVERPASS_GEOFABRIK", "similarity": 0.9,
    }])
    assert "Bãi biển có cát trắng." in answer["answer"]
    assert "OSM_OVERPASS_GEOFABRIK" not in answer["answer"]
    assert "VERIFIED" not in answer["answer"]
    assert "BEACH" not in answer["answer"]
    assert answer["citations"][0]["source_name"] == "OSM_OVERPASS_GEOFABRIK"


@pytest.mark.parametrize(("raw", "expected"), [
    ("Mo-Su 10:30-14:00, 17:30-21:00", "Hằng ngày 10:30-14:00, 17:30-21:00"),
    ("Tu-Su 09:00-16:30", "T3-CN 09:00-16:30"),
    ("08:00-15:30", "08:00-15:30"),
    ("Mo off; Tu-Su 14:00-21:00", "T2 nghỉ; T3-CN 14:00-21:00"),
    ("Mo closed; Tu-Su 07:00-19:00", "T2 nghỉ; T3-CN 07:00-19:00"),
])
def test_opening_hours_read_as_plain_text_in_both_chunk_builders(raw, expected):
    hours = {"raw": raw, "rules": [{"days": ["Mo"], "state": "open", "intervals": []}], "timezone": "Asia/Ho_Chi_Minh"}
    service_text = build_destination_chunk_text({"canonical_name": "Bảo tàng", "opening_hours_json": hours})
    sync_text = _build_chunk_text(
        ("id", "Bảo tàng", "48", "Đà Nẵng", "CULTURE", None, hours, None, "VERIFIED", "OSM", None, "", None)
    )
    for text in (service_text, sync_text):
        assert f"Giờ mở cửa: {expected}." in text
        assert "{" not in text
