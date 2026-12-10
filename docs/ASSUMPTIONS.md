# ASSUMPTIONS & DEPENDENCIES — TripMind Data Platform

- **Project:** TripMind Data Platform — Tourism Data Lakehouse, Gold Data API & Thin AI Consumer
- **Document ID:** `ASM-TRIPMIND-001`
- **Version:** `2.0.0-draft`
- **Status:** `READY FOR APPROVAL`
- **Phase:** Phase C — Data Engineering-First Architecture
- **Single Source of Truth:** [SRS.md](file:///home/nguyen-son-minh/Downloads/TripMind%20AI/docs/SRS.md)
- **Last Updated:** `2026-12-10`

---

| ID | Nội dung giả định / Ràng buộc phụ thuộc | Trạng thái |
|---|---|---|
| `ASM-001` | Phạm vi địa lý bao phủ toàn bộ **34 đơn vị hành chính cấp tỉnh** và cấp xã trực thuộc theo Nghị quyết `202/2025/QH15` (`01/07/2025`), lưu trữ SCD Type 2. | `Confirmed` |
| `ASM-002` | Sản phẩm lõi là **Tourism Data Lakehouse & Gold Data API**; không triển khai OTA (đặt phòng/vé/thanh toán/tồn kho) và tách `M6/M7/M8` sang Downstream App Scope. | `Confirmed (DE-First Pivot)` |
| `ASM-003` | Hệ thống sử dụng stack DE chuẩn Production: `MinIO (S3) + Apache Iceberg + Apache Kafka (KRaft) + Apache Airflow + Python/DuckDB + dbt + Great Expectations + PostgreSQL/PostGIS + Redis + FastAPI + Next.js`. | `Confirmed (DE-First Pivot)` |
| `ASM-004` | Dữ liệu POI được nạp từ 3+ nguồn hợp pháp (`OSM`, `Wikidata/Wikipedia`, `Cổng du lịch công khai`), kiểm duyệt `tos_approved = true`. | `Confirmed (OQ-009)` |
| `ASM-005` | Không nguồn đơn lẻ nào có đủ 100% giờ mở cửa/giá vé cho 34 tỉnh; thuộc tính thiếu được giữ `NULL` kèm `UNVERIFIED` (tuyệt đối không điền giả). | `Confirmed Principle` |
| `ASM-006` | Mọi API serving và Thin AI Demo hợp nhất trên `Python / FastAPI` (loại bỏ `Java Spring Boot` để tối ưu đồng bộ stack Data Engineering). | `Confirmed (DE-First Pivot)` |
| `ASM-007` | External LLM chính là `Gemini 2.5 Flash` hoặc `GPT-4o-mini` (có spend cap & PII redaction); `Ollama` chỉ dùng cho local dev / CI mock test (`OQ-007`). | `Confirmed (OQ-007)` |
| `ASM-008` | Bản đồ dùng `OpenStreetMap + MapLibre GL JS`; định tuyến dùng `Valhalla` hỗ trợ `CAR`, `MOTORCYCLE`, `WALKING` (`OQ-008`). | `Confirmed (OQ-008)` |
