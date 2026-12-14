# AI AGENT REQUIREMENTS (THIN CONSUMER) — TripMind Data Platform

- **Project:** TripMind — National-Scale Tourism Data Lakehouse, Local Guide Hub & Affiliate Travel Platform
- **Document ID:** `AI-TRIPMIND-001`
- **Version:** `2.1.0-draft`
- **Status:** `READY FOR APPROVAL`
- **Phase:** Phase C — Data Lakehouse, Local Guide Hub & Affiliate Architecture
- **Single Source of Truth:** [SRS.md](file:///home/nguyen-son-minh/Downloads/TripMind%20AI/docs/SRS.md)
- **Last Updated:** `2026-12-10`

---

## 1. Vai trò Lớp Tiêu thụ AI Mỏng (AI Travel Planner, Plan B & Free-Time)

Trên nền **Gold Data API** và **Valhalla Routing Engine**, AI Agent (`Python / FastAPI`) chỉ sử dụng dữ liệu Gold đã kiểm chứng (tập trung sâu 5 điểm nóng Golden Seed `OQ-026`) để đảm bảo **0% hallucination**:

- **LLM Engine (`OQ-007`):** `Gemini 2.5 Flash` hoặc `GPT-4o-mini` cho môi trường chạy chính; `Ollama` chỉ dùng cho `local dev / CI mock test`.
- **7 Tool Contracts (Gọi trực tiếp Gold PostGIS & Valhalla):**
  1. `search_destinations`: Tra cứu POI toàn quốc (34 tỉnh, hỗ trợ tên cũ 63 tỉnh/huyện, lọc theo `min_dq_score`).
  2. `get_place_details`: Đọc chi tiết POI kèm `source`, `updated_at`, `data_quality_score`, `verification_status`.
  3. `get_route`: Tính khoảng cách & thời gian qua `Valhalla` (`CAR`, `MOTORCYCLE`, `WALKING`).
  4. `check_opening_hours`: Kiểm tra xung đột giờ mở cửa (nếu `NULL`, trả `UNVERIFIED` chứ không giả định 24/7).
  5. `build_itinerary`: Tạo bản nháp (`DRAFT`/`PROPOSED`, giới hạn tối đa `2` nháp/trip).
  6. `validate_itinerary`: Hậu kiểm 100% `destination_id` tồn tại trong Gold DB và mật độ di chuyển hợp lý.
  7. `estimate_reference_cost`: Tổng hợp giá vé tham khảo VND (chỉ dùng `estimated_ticket_price_vnd` từ Gold; thiếu ghi `TBD`).
- **Nút "Chữa cháy" Plan B & Gợi ý giờ tự do (`FR-API-004`):**
  - Đổi điểm Plan B nhanh trong bán kính gần (ví dụ trời mưa -> ưu tiên điểm trong nhà/bảo tàng/ẩm thực, hoặc tránh quá tải).
  - Gợi ý lấp khoảng thời gian tự do quanh khu lưu trú dựa trên truy vấn không gian PostGIS + `Valhalla`.
  - Cache các tuyến/lịch trình phổ biến trên Redis để tối ưu chi phí LLM (`RSK-014`).

---

## 2. Guardrails, Affiliate Integrity, PII Redaction & Graceful Degradation

- **Zero-Hallucination (`NFR-AI-001`, `BRL-APP-001`):** Cấm AI tự bịa địa điểm, tọa độ, khoảng cách hay giá vé; mọi thực thể trả ra UI phải qua `validate_itinerary`.
- **Non-Biased Affiliate Ranking (`BRL-AFF-001`):** Cấm AI ưu tiên đề xuất điểm xa/kém chất lượng chỉ vì hoa hồng Affiliate; chỉ hiển thị nút liên kết đối tác 4 nhóm đúng ngữ cảnh và gắn nhãn *"Liên kết đối tác"*.
- **PII Redaction (`BRL-API-002`):** Lọc bỏ `email`, `password_hash`, `ip_raw`, `token` trước khi gửi prompt sang External LLM hoặc lưu `AgentConversation` / `LlmUsageMetric`.
- **Loop & Cost Guard (`BRL-APP-001`, `RSK-011`):** Tối đa `8` vòng lặp tool, `hard timeout = 60 s`, cache tuyến phổ biến, cấu hình trần chi phí ngày/tháng qua biến môi trường và ghi nhận `LlmUsageMetric`.
- **Fault Isolation (`NFR-AVAIL-001`):** Nếu External LLM hoặc `Valhalla` gián đoạn, toàn bộ Data Pipeline (`Airflow/Kafka/Iceberg/dbt`) và **Gold Data API** vẫn hoạt động bình thường `100%`, trả cảnh báo có cấu trúc (`ROUTING_UNAVAILABLE` / `AI_UNAVAILABLE`).
