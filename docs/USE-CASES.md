# USE CASES — TripMind Data Platform

- **Project:** TripMind Data Platform — Tourism Data Lakehouse, Gold Data API & Thin AI Consumer
- **Document ID:** `UC-TRIPMIND-001`
- **Version:** `2.0.0-draft`
- **Status:** `READY FOR APPROVAL`
- **Phase:** Phase C — Data Engineering-First Architecture
- **Single Source of Truth:** [SRS.md](file:///home/nguyen-son-minh/Downloads/TripMind%20AI/docs/SRS.md)
- **Last Updated:** `2026-12-10`

---

| UC ID | Use Case Name | Primary Actor | Preconditions | Main Flow Summary | Exception / Alternative | Postconditions |
|---|---|---|---|---|---|---|
| `UC-001` | Quản lý & cập nhật Địa giới hành chính SCD Type 2 (`34` tỉnh) | Data Engineer (`ACT-001`) | Nguồn GSO/GADM hợp lệ (`OQ-021`). | Trigger `dag_admin_units_sync` -> kiểm tra cây 2 cấp -> chạy dbt SCD2 đóng `effective_to` cũ, mở bản mới -> cập nhật alias 63 tỉnh cũ & đồng bộ PostGIS. | Thiếu mã tỉnh hoặc gãy cây -> dừng DAG, giữ nguyên bản hiện hành. | `dim_administrative_unit` giữ đủ lịch sử v1/v2. |
| `UC-002` | Thu thập đa nguồn tăng cường theo Watermark vào Bronze Iceberg | Data Engineer (`ACT-001`) | `DataSource.tos_approved = true`. | Đọc `IngestionWatermark` -> gọi OSM/Wikidata/Portals theo rate-limit -> merge idempotent vào `bronze.raw_poi_events` -> cập nhật watermark. | Nguồn chưa duyệt ToS -> chặn DAG; lỗi mạng -> retry & giữ watermark cũ. | Bronze lưu bất biến, sẵn sàng backfill/replay. |
| `UC-003` | Xử lý Sự kiện Feedback & Telemetry thời gian thực qua Kafka | Demo User / B2B (`ACT-003`, `ACT-002`) | Kafka topics sẵn sàng. | FastAPI redact PII -> produce event lên `poi_feedback_events` / `search_telemetry_events` -> consumer micro-batch ghi vào Bronze Iceberg. | Payload hỏng schema quá 3 retry -> đẩy sang `dlq_events`. | Event hợp lệ vào Bronze `< 10s`; lỗi cô lập ở DLQ. |
| `UC-004` | Chuẩn hóa Silver, Khử trùng không gian & DQ Gate (`Great Expectations`) | Data Engineer (`ACT-001`) | Batch Bronze sẵn sàng. | DuckDB chuẩn hóa UTF-8/WGS84, Spatial Join 2 cấp, dedup `<= 150m` -> Great Expectations kiểm tra Data Contracts & chấm `data_quality_score`. | Breaking schema change -> dừng DAG bảo vệ Gold; tọa độ lỗi -> đẩy `quarantine.poi_quarantine`. | Silver sạch, trùng `< 2%`, `0` tọa độ lỗi sang Gold. |
| `UC-005` | Xây dựng Gold Star Schema (`dbt`) & Time Travel Replay | Data Analyst / DE (`ACT-001`, `ACT-002`) | Silver vượt qua DQ Gate. | Chạy `dbt run && dbt test` cập nhật `dim_*`/`fct_*`, xuất `fct_provincial_coverage` 34 tỉnh, ghi Iceberg snapshot. | `dbt test` fail -> dừng bước sync PostGIS, cảnh báo DE. | Star Schema nhất quán, truy vấn Time Travel được snapshot cũ. |
| `UC-006` | Kiểm tra Anomaly Gate & Đồng bộ nguyên tử Gold -> PostGIS | Data Engineer (`ACT-001`) | `fct_provincial_coverage` cập nhật. | Kiểm tra `volume_drop <= 20%` -> transaction upsert Gold sang PostGIS -> xóa cache Redis liên quan. | Hụt `> 20%` POI -> phát `VOLUME_ANOMALY` và chặn sync; lỗi DB -> rollback 100%. | Zero-downtime serving sync. |
| `UC-007` | Giám sát Lineage, Freshness & Duyệt Quarantine trên Data Portal | Data Engineer (`ACT-001`) | FastAPI & Next.js hoạt động. | Mở `/data-portal` xem scorecard 34 tỉnh, cờ `is_stale`, truy vết `DataLineageRecord` về Bronze và duyệt Quarantine/Feedback. | Lỗi tải -> hiển thị thông báo rõ ràng. | Minh bạch toàn bộ chất lượng và nguồn gốc dữ liệu. |
| `UC-008` | Tiêu thụ Gold Data API & Analytical Marts (B2B Consumer) | B2B API Consumer (`ACT-002`) | Có `X-API-Key` hợp lệ. | Gọi `/destinations`, `/nearby`, `/lineage`, `/analytics/coverage` -> kiểm tra rate-limit Redis -> trả dữ liệu chuẩn kèm provenance. | Key thu hồi -> `401/403`; quá hạn mức -> `429`. | B2B khai thác dữ liệu chuẩn hóa ổn định. |
| `UC-009` | Khám phá Bản đồ POI toàn quốc & Gửi Feedback sai sót | Demo End-User (`ACT-003`) | Web App + Gold PostGIS sẵn sàng. | Tìm điểm đến trên MapLibre GL JS (tên mới hoặc tên cũ) -> xem `source`/`data_quality_score`/`UNVERIFIED` -> gửi feedback vào Kafka. | Thiếu giá/giờ mở cửa -> hiển thị `"Chưa xác minh"`. | Vòng phản hồi dữ liệu khép kín về Lakehouse. |
| `UC-010` | Chạy Thin AI Travel Planner Demo & Chia sẻ `ShareLink` read-only | Demo End-User (`ACT-003`) | Gold DB + Valhalla + LLM sẵn sàng. | Nhập yêu cầu -> FastAPI redact PII -> AI gọi 7 tool lấy Gold POI & `Valhalla` -> tạo nháp demo & `ShareLink` read-only. | LLM/Valhalla lỗi -> trả lỗi có cấu trúc, không crash Gold API. | Chứng minh `0%` AI hallucination trên dữ liệu Gold. |
