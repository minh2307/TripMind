# BUSINESS RULES — TripMind Data Platform

- **Project:** TripMind Data Platform — Tourism Data Lakehouse, Gold Data API & Thin AI Consumer
- **Document ID:** `BRL-TRIPMIND-001`
- **Version:** `2.0.0-draft`
- **Status:** `READY FOR APPROVAL`
- **Phase:** Phase C — Data Engineering-First Architecture
- **Single Source of Truth:** [SRS.md](file:///home/nguyen-son-minh/Downloads/TripMind%20AI/docs/SRS.md)
- **Last Updated:** `2026-12-10`

---

## Complete Normative Business Rules Catalog (`12` Core DE Rules)

| Rule ID | Domain | Quy tắc nghiệp vụ bắt buộc (Normative Statement) | Lớp thực thi | Xử lý vi phạm / Ngoại lệ |
|---|---|---|---|---|
| `BRL-ING-001` | Ingestion | Mọi nguồn dữ liệu trong `DataSource` phải có `license_type`, `tos_approved = true` và cấu hình rate-limit trước khi chạy bất kỳ DAG thu thập nào. | Airflow / Extractor | Chặn chạy DAG với nguồn chưa duyệt và ghi `AuditLog`. |
| `BRL-ING-002` | Ingestion | Các nguồn hỗ trợ thay đổi tăng cường phải lưu và cập nhật `IngestionWatermark` nguyên tử chỉ sau khi batch Bronze commit thành công vào Iceberg; hỗ trợ chế độ backfill/replay theo `(source, province_code, date_range)`. | Airflow / Iceberg | Nếu commit Bronze thất bại, giữ nguyên watermark cũ để lần sau chạy lại an toàn. |
| `BRL-ING-003` | Streaming | Sự kiện đẩy vào Kafka (`poi_feedback_events`, `search_telemetry_events`) phải hợp lệ theo JSON Schema đăng ký; bản ghi sai định dạng hoặc xử lý lỗi quá ngưỡng retry phải đẩy sang `dlq_events`. | FastAPI / Kafka Consumer | Không làm kẹt consumer group; lưu payload gốc + lý do lỗi vào DLQ. |
| `BRL-TRN-001` | Lakehouse | Dữ liệu phải đi tuần tự `Bronze (Immutable) -> Silver (Cleaned/Deduped) -> Gold (Serving & Marts)`; bảng Bronze Iceberg chỉ cho phép append/merge idempotent, không ghi đè mất lịch sử gốc. | Iceberg / Airflow | Từ chối publish Gold nếu không có `pipeline_run_id` hợp lệ từ Silver. |
| `BRL-TRN-002` | Schema / DQ | Mọi thay đổi schema ở đầu vào Silver phải kiểm tra tương thích với Data Contract; **breaking schema change** (mất cột bắt buộc, đổi kiểu dữ liệu không tương thích) phải dừng luồng nạp Gold và giữ nguyên snapshot Gold đang phục vụ. | Great Expectations / Airflow | Chuyển batch lỗi sang Quarantine, phát cảnh báo `CRITICAL` cho Data Engineer. |
| `BRL-TRN-003` | Silver DQ | Mỗi POI hợp lệ phải có tọa độ WGS84 nằm trong vùng địa lý hợp lệ của Việt Nam (`lat ∈ [8.0, 23.5]`, `lng ∈ [102.0, 110.0]`), tên chuẩn UTF-8, ít nhất 1 danh mục, `source` và `updated_at`; thuộc tính phụ thiếu (giờ mở cửa, giá vé, ảnh) phải để `NULL` kèm `verification_status = UNVERIFIED` (cấm bịa/điền 0 giả). | DuckDB / Great Expectations | Bản ghi vi phạm trường bắt buộc đẩy sang `quarantine.poi_quarantine`; bản ghi thiếu trường phụ đi qua kèm điểm `data_quality_score` tương ứng. |
| `BRL-TRN-004` | Dedup & Lineage | Khử trùng đa nguồn ở Silver kết hợp khoảng cách không gian (`ST_DWithin <= 150m`) và độ tương đồng tên chuẩn hóa (`>= 0.82`); khi hợp nhất thành 1 Golden Record, phải bảo toàn mọi tên phụ vào `DestinationAlias` và mọi nguồn đóng góp vào `DestinationSourceMapping`. | DuckDB / dbt | Bảo đảm `100%` Golden Record truy vết được về toàn bộ nguồn Bronze gốc. |
| `BRL-TRN-005` | Admin SCD2 | Danh mục đơn vị hành chính Việt Nam lưu theo **SCD Type 2** (`effective_from`, `effective_to`, `is_current`, `version`) cho `34` tỉnh/thành + `2` cấp (Nghị quyết `202/2025/QH15`), kèm `AdministrativeUnitAlias` cho 63 tỉnh/huyện cũ; cập nhật danh mục mới chỉ tạo phiên bản mới, không phá vỡ khóa lịch sử. | dbt / PostGIS | Mọi truy vấn theo tên cũ hay tên mới đều resolve đúng về `administrative_unit_sk` hiện hành. |
| `BRL-OBS-001` | Freshness & Anomaly | Tầng Gold đánh dấu cờ `is_stale = true` khi `NOW() - updated_at > freshness_sla_days` (`OQ-010`); mỗi lần chạy Silver/Gold phải kiểm tra độ sụt giảm khối lượng bản ghi theo tỉnh (`volume_drop > 20%` -> cảnh báo anomaly trước khi swap Gold). | dbt / Great Expectations | Chặn auto-swap sang PostGIS nếu sụt giảm dữ liệu bất thường vượt ngưỡng cấu hình. |
| `BRL-API-001` | Serving & Sync | Đồng bộ từ Gold Iceberg sang PostgreSQL/PostGIS phải thực thi nguyên tử (atomic upsert/transaction) kèm xóa/làm mới cache Redis liên quan. | Airflow / PostGIS | Rollback transaction PostGIS nếu lỗi giữa chừng, giữ nguyên dữ liệu phục vụ cũ. |
| `BRL-API-002` | Security & Auth | Gold Data API B2B yêu cầu `X-API-Key` (hoặc JWT hợp lệ), áp dụng rate-limit Redis theo tier; dữ liệu telemetry gửi Kafka và prompt gửi External LLM tuyệt đối không chứa PII (`email`, `password_hash`, `api_key`, `ip_raw`). | FastAPI / Redis | Trả `401`/`403`/`429` theo chuẩn RFC 7807; PII redaction trước log/Kafka/LLM. |
| `BRL-DEMO-001` | Thin AI Demo | Thin AI Travel Agent chỉ được gọi 7 tool qua Backend/Gold API, cấm tự bịa địa điểm/giá vé/giờ mở cửa/khoảng cách; mỗi lượt chạy giới hạn tối đa `8` vòng lặp tool và trần chi phí LLM ngày/tháng; lịch trình demo chỉ lưu dạng `DRAFT`/`PROPOSED` (tối đa 2 bản nháp demo) và `ShareLink` chỉ read-only. | FastAPI / AI Service | Hậu kiểm `validate_itinerary` mọi `destination_id` với Gold DB; trả `409` nếu vượt giới hạn nháp demo. |
