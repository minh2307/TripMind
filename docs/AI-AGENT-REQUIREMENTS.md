# AI AGENT REQUIREMENTS (THIN CONSUMER) — TripMind Data Platform

- **Project:** TripMind Data Platform — Tourism Data Lakehouse, Gold Data API & Thin AI Consumer
- **Document ID:** `AI-TRIPMIND-001`
- **Version:** `2.0.0-draft`
- **Status:** `READY FOR APPROVAL`
- **Phase:** Phase C — Data Engineering-First Architecture
- **Single Source of Truth:** [SRS.md](file:///home/nguyen-son-minh/Downloads/TripMind%20AI/docs/SRS.md)
- **Last Updated:** `2026-12-10`

---

## 1. Vai trò Lớp Tiêu thụ AI Mỏng (Thin AI Travel Demo)

Trong kiến trúc **Data Engineering-First**, AI Agent (`Python / FastAPI`) đóng vai trò **lớp tiêu thụ mỏng (Thin Consumer)** trên nền **Gold Data API** và **Valhalla Routing Engine** để chứng minh dữ liệu Gold sạch ngăn chặn hoàn toàn AI hallucination:

- **LLM Engine (`OQ-007`):** `Gemini 2.5 Flash` hoặc `GPT-4o-mini` cho môi trường chạy chính; `Ollama` chỉ dùng cho `local dev / CI mock test`.
- **7 Tool Contracts (Gọi trực tiếp Gold PostGIS & Valhalla):**
  1. `search_destinations`: Tra cứu POI toàn quốc (34 tỉnh, hỗ trợ tên cũ 63 tỉnh/huyện, lọc theo `min_dq_score`).
  2. `get_place_details`: Đọc chi tiết POI kèm `source`, `updated_at`, `data_quality_score`, `verification_status`.
  3. `get_route`: Tính khoảng cách & thời gian qua `Valhalla` (`CAR`, `MOTORCYCLE`, `WALKING`).
  4. `check_opening_hours`: Kiểm tra xung đột giờ mở cửa (nếu `NULL`, trả `UNVERIFIED` chứ không giả định 24/7).
  5. `build_itinerary`: Tạo bản nháp demo (`DRAFT`/`PROPOSED`, giới hạn tối đa `2` nháp/trip demo).
  6. `validate_itinerary`: Hậu kiểm 100% `destination_id` tồn tại trong Gold DB và mật độ di chuyển hợp lý.
  7. `estimate_reference_cost`: Tổng hợp giá vé tham khảo VND (chỉ dùng `estimated_ticket_price_vnd` từ Gold; thiếu ghi `TBD`).

---

## 2. Guardrails, PII Redaction & Graceful Degradation

- **Zero-Hallucination (`NFR-AI-001`):** Cấm AI tự bịa địa điểm, tọa độ, khoảng cách hay giá vé; mọi thực thể trả ra UI phải qua `validate_itinerary`.
- **PII Redaction (`BRL-API-002`):** Lọc bỏ `email`, `api_key`, `ip_raw`, `token` trước khi gửi prompt sang External LLM hoặc lưu `AgentConversation`.
- **Loop & Cost Guard (`BRL-DEMO-001`):** Tối đa `8` vòng lặp tool, `hard timeout = 60 s`, cấu hình trần chi phí ngày/tháng qua biến môi trường và ghi nhận `LlmUsageMetric`.
- **Fault Isolation (`NFR-AVAIL-001`):** Nếu External LLM hoặc `Valhalla` gián đoạn, toàn bộ Data Pipeline (`Airflow/Kafka/Iceberg/dbt`) và **Gold Data API** vẫn hoạt động bình thường `100%`.
