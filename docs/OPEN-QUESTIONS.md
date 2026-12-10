# OPEN QUESTIONS — TripMind Data Platform

- **Project:** TripMind Data Platform — Tourism Data Lakehouse, Gold Data API & Thin AI Consumer
- **Document ID:** `OQ-TRIPMIND-001`
- **Version:** `2.0.0-draft`
- **Status:** `READY FOR APPROVAL` *(13 Resolved / Superseded — 3 Non-Blocking Deferred)*
- **Phase:** Phase C — Data Engineering-First Architecture
- **Single Source of Truth:** [SRS.md](file:///home/nguyen-son-minh/Downloads/TripMind%20AI/docs/SRS.md)
- **Last Updated:** `2026-12-10`

---

## 1. Các quyết định đã chốt & Cập nhật theo định hướng DE-First

- **`OQ-001` (Địa bàn toàn quốc):** Bao phủ toàn bộ `34` đơn vị hành chính cấp tỉnh và cấp xã trực thuộc (`Nghị quyết 202/2025/QH15`) theo mô hình SCD Type 2.
- **`OQ-002` & `DE-Pivot` (Phạm vi lõi DE vs Downstream App):** Đưa **Tourism Data Lakehouse (`MinIO + Iceberg + Kafka + Airflow + DuckDB + dbt + Great Expectations`)** và **Gold Data API (`FastAPI + PostGIS`)** làm trọng tâm lõi MVP; thu gọn Web/AI (`Next.js + Valhalla`) thành Thin Consumer; chuyển `M6`, `M7`, `M8`, `M9`, OTA sang Downstream / Future Scope.
- **`OQ-007`, `OQ-008`, `OQ-009`, `OQ-014`, `OQ-021`:** Giữ nguyên các quyết định về LLM + spend cap, MapLibre/Valhalla, 3 nguồn POI hợp pháp, ẩn danh hóa PII theo Nghị định `13/2023/NĐ-CP`, và danh mục hành chính GSO + OSM/GADM.

## 2. Defer to Design / TBD (`3` items — Non-Blocking)

| ID | Description | Impact | Owner | Required Decision | Status |
|---|---|---|---|---|---|
| `OQ-010` | Chu kỳ refresh (`refresh cadence`) và ngưỡng `STALE` theo từng nhóm thuộc tính (giờ mở cửa, giá vé, mô tả). | Cảnh báo độ tươi trên Gold/UI và lịch chạy Airflow DAG. | Data Engineer / PO | Chốt số ngày SLA freshness theo nhóm thuộc tính khi cấu hình DAG/dbt. | `Defer to Design / TBD` |
| `OQ-024` | Thông số thương mại hóa Gold Data API & gói B2B Data Marts sau giai đoạn MVP. | Hoạch định bảng giá & quota gói API B2B. | Product Owner | Chốt chính sách giá & tier trước khi thương mại hóa. | `Defer to Design / TBD` |
| `OQ-025` | Chính sách retention chi tiết cho Iceberg snapshots (Time Travel window) và Kafka topic retention. | Dung lượng lưu trữ MinIO & Kafka disk retention. | Data Engineer | Chốt số ngày giữ snapshot & Kafka log retention trong Docker/Prod config. | `Defer to Design / TBD` |
