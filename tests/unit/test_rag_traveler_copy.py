"""User answers retain destination facts without exposing retrieval metadata."""

from app.modules.rag.service import build_destination_chunk_text, build_grounded_rag_answer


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
