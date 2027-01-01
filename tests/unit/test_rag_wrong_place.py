"""The assistant must not answer a question about one place with the facts of another."""
import pytest

from app.modules.rag.service import EMBEDDING_VERSION, build_destination_chunk_text, build_grounded_rag_answer, embed_text


def _chunk(name, area, category, hours, price):
    content = build_destination_chunk_text({
        "canonical_name": name, "aliases_text": name, "province_name": area, "category": category,
        "opening_hours_json": {"raw": hours}, "estimated_ticket_price_vnd": price,
        "verification_status": "VERIFIED", "primary_source": "OSM_OVERPASS_GEOFABRIK",
    })
    return {"destination_id": name, "canonical_name": name, "content": content,
            "source_name": "OSM_OVERPASS_GEOFABRIK", "verification_status": "VERIFIED"}


CHUNKS = [
    _chunk("Bảo tàng Mỹ thuật Việt Nam", "Phường Ba Đình, Thành phố Hà Nội", "CULTURE", "Mo-Su 08:30-17:00", 40000),
    _chunk("Công viên Thủ Lệ", "Phường Giảng Võ, Thành phố Hà Nội", "ENTERTAINMENT", "Mo-Su 06:00-18:00", 50000),
    _chunk("Hội quán vịnh Nha Trang", "Phường Bắc Nha Trang, Tỉnh Khánh Hoà", "CULTURE", "Mo-Su 06:00-18:00", 30000),
    _chunk("Dinh Độc Lập", "Phường Bến Thành, Thành phố Hồ Chí Minh", "CULTURE", "08:00-15:30", 65000),
]


def _ask(question):
    assert EMBEDDING_VERSION.startswith("mock:")
    query = embed_text(question)
    ranked = sorted(
        ({**chunk, "similarity": sum(a * b for a, b in zip(query, embed_text(chunk["content"]), strict=True))} for chunk in CHUNKS),
        key=lambda chunk: -chunk["similarity"],
    )
    return build_grounded_rag_answer(question, ranked[:3])


@pytest.mark.parametrize("question", [
    "Bảo tàng Hồ Chí Minh mở cửa mấy giờ?",
    "Bảo tàng Mỹ thuật Thành phố Hồ Chí Minh giá vé bao nhiêu?",
    "Công viên Thống Nhất mở cửa mấy giờ?",
    "Chợ Bến Thành mở cửa mấy giờ?",
    "bao tang lich su viet nam gia ve bao nhieu",
    "Dinh Bảo Đại giá vé bao nhiêu?",
])
def test_a_question_about_another_place_is_refused(question):
    answer = _ask(question)
    assert answer["refused_out_of_scope"] is True, answer["answer"]
    assert answer["citations"] == []


@pytest.mark.parametrize(("question", "place"), [
    ("Dinh Độc Lập mở cửa mấy giờ?", "Dinh Độc Lập"),
    ("Dinh Độc Lập ở TP.HCM có đặc điểm gì?", "Dinh Độc Lập"),
    ("dinh doc lap gia ve bao nhieu", "Dinh Độc Lập"),
    ("Kiến trúc của Dinh Độc Lập có gì đặc sắc?", "Dinh Độc Lập"),
    ("Giá vé Bảo tàng Mỹ thuật ở Hà Nội là bao nhiêu?", "Bảo tàng Mỹ thuật Việt Nam"),
    ("Cho tôi hỏi Công viên Thủ Lệ mở cửa lúc nào?", "Công viên Thủ Lệ"),
])
def test_a_question_about_a_known_place_cites_only_that_place(question, place):
    answer = _ask(question)
    assert [item["canonical_name"] for item in answer["citations"]] == [place]
