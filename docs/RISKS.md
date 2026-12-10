# RISK REGISTER — TripMind Data Platform

- **Project:** TripMind Data Platform — Tourism Data Lakehouse, Gold Data API & Thin AI Consumer
- **Document ID:** `RSK-TRIPMIND-001`
- **Version:** `2.0.0-draft`
- **Status:** `READY FOR APPROVAL`
- **Phase:** Phase C — Data Engineering-First Architecture
- **Single Source of Truth:** [SRS.md](file:///home/nguyen-son-minh/Downloads/TripMind%20AI/docs/SRS.md)
- **Last Updated:** `2026-12-10`

---

| Risk ID | Category | Mô tả rủi ro | Likelihood | Impact | Severity | Biện pháp kiểm soát tích hợp trong SRS |
|---|---|---|---|---|---|---|
| `RSK-001` | Data Source Completeness | Nguồn mở (OSM/Wikidata) thiếu giờ mở cửa, giá vé ở nhiều tỉnh. | High | High | **Critical** | Gắn `NULL` + `UNVERIFIED`, chấm DQ Score minh bạch, kết hợp Kafka feedback + Golden Seed dataset trọng điểm. |
| `RSK-002` | Breaking Schema Drift | Nguồn ngoài đổi schema đột ngột làm hỏng pipeline. | Medium | High | **High** | Great Expectations Schema Contract gate ở biên Bronze/Silver chặn breaking change và giữ nguyên Gold cũ (`BRL-TRN-002`). |
| `RSK-003` | Data Duplication | Trùng POI giữa OSM, Wikidata và cổng du lịch. | High | Medium | **High** | DuckDB spatial (`<= 150m`) + fuzzy string deduplication, giữ `DestinationAlias` & `DestinationSourceMapping` (`FR-TRN-001`). |
| `RSK-004` | Licensing / ToS | Vi phạm bản quyền dữ liệu thương mại. | Medium | High | **High** | Bắt buộc kiểm duyệt `tos_approved = true` & `license_type` trước ingestion (`BRL-ING-001`). |
| `RSK-005` | Admin Boundary Drift | Thay đổi địa giới hành chính làm gãy bộ lọc. | Medium | High | **High** | SCD Type 2 `dim_administrative_unit` + `AdministrativeUnitAlias` (`FR-ING-001`, Nghị quyết `202/2025/QH15`). |
| `RSK-006` | Streaming Poison Pill | Message hỏng schema làm treo Kafka consumer. | Medium | High | **High** | Validate JSON Schema & đẩy sang `dlq_events` sau tối đa 3 lần retry (`FR-ING-003`). |
| `RSK-007` | Volume Drop Anomaly | Lỗi extract trả về 0 dòng làm xóa nhầm dữ liệu Gold/PostGIS. | Medium | High | **Critical** | Volume Anomaly Gate chặn atomic sync sang PostGIS nếu `volume_drop > 20%` (`FR-OBS-003`). |
| `RSK-008` | Local Infra Overhead | Cụm Docker (Airflow + Kafka + MinIO + PostGIS + Valhalla) nặng RAM. | High | Medium | **High** | Tối ưu Docker Compose profile (Kafka KRaft single-broker, Airflow LocalExecutor, MinIO single-node cho dev/demo). |
| `RSK-009` | PII Leakage | Lộ PII vào Kafka telemetry hoặc External LLM. | Medium | High | **High** | PII redaction bắt buộc tại FastAPI trước khi produce Kafka hoặc gọi LLM (`BRL-API-002`). |
| `RSK-010` | AI Hallucination | AI Demo tự bịa địa điểm hoặc khoảng cách. | High | High | **Critical** | Hậu kiểm 100% `destination_id` với Gold DB + bắt buộc định tuyến qua `Valhalla` (`FR-API-004`). |
| `RSK-011` | LLM Cost Spike | Lặp tool gọi LLM liên tục tăng chi phí. | Medium | Medium | **Medium** | Giới hạn `8` vòng lặp, cache kết quả, đặt trần ngân sách ngày/tháng qua env (`BRL-DEMO-001`). |
| `RSK-012` | Scope Creep | Kéo nghiệp vụ app nặng (`M6/M7/M8`, OTA booking) quay lại làm loãng trọng tâm DE. | High | High | **High** | Khóa chặt ranh giới MVP DE-First và đẩy `M6/M7/M8`/OTA sang Downstream Future Scope. |
