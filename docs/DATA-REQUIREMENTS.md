# DATA REQUIREMENTS — TripMind Data Platform

- **Project:** TripMind Data Platform — Tourism Data Lakehouse, Gold Data API & Thin AI Consumer
- **Document ID:** `DATA-TRIPMIND-001`
- **Version:** `2.0.0-draft`
- **Status:** `READY FOR APPROVAL`
- **Phase:** Phase C — Data Engineering-First Architecture
- **Single Source of Truth:** [SRS.md](file:///home/nguyen-son-minh/Downloads/TripMind%20AI/docs/SRS.md)
- **Last Updated:** `2026-12-10`

---

## 1. Lakehouse Storage & Medallion Ownership (`MinIO S3` + `Apache Iceberg`)

Hệ thống tách bạch rõ trách nhiệm giữa **Lakehouse (`MinIO S3 + Apache Iceberg`)**, **Analytical Warehouse (`dbt + DuckDB`)**, **Operational Serving DB (`PostgreSQL + PostGIS`)** và **Cache/Rate-Limit (`Redis`)**:

| Layer / Table | Format / Storage | Partitioning | Description |
|---|---|---|---|
| `bronze.raw_poi_events` | Apache Iceberg (MinIO) | `source_name`, `province_code`, `days(collected_at)` | Dữ liệu thô nguyên bản, bất biến (`append/merge` idempotent theo `payload_checksum`). |
| `bronze.stream_poi_feedback` | Apache Iceberg (MinIO) | `days(event_time)` | Sự kiện phản hồi sai sót POI từ Kafka `poi_feedback_events`. |
| `bronze.stream_search_telemetry` | Apache Iceberg (MinIO) | `days(event_time)` | Sự kiện tìm kiếm (đã redact PII) từ Kafka `search_telemetry_events`. |
| `silver.destinations` | Apache Iceberg (MinIO) | `province_code` | Golden POI đã chuẩn hóa UTF-8/WGS84, gắn đơn vị hành chính 2 cấp, khử trùng đa nguồn. |
| `silver.destination_aliases` | Apache Iceberg (MinIO) | `province_code` | Toàn bộ tên gọi phụ, biệt danh và tên không dấu của POI. |
| `silver.destination_source_mappings` | Apache Iceberg (MinIO) | `source_name` | Ánh xạ mọi nguồn Bronze đóng góp vào 1 Golden Record kèm `license_type`. |
| `quarantine.poi_quarantine` | Apache Iceberg (MinIO) | `source_name`, `days(failed_at)` | Bản ghi vi phạm tọa độ VN, thiếu trường bắt buộc hoặc breaking schema change. |
| `gold.dim_*` & `gold.fct_*` | Apache Iceberg + DuckDB (`dbt`) | `date_key` / `province_code` | Gold Star Schema phục vụ BI, độ phủ 34 tỉnh và Iceberg Time Travel. |

---

## 2. Gold Star Schema (`dbt`) & Operational PostGIS Entities

### 2.1. `dim_administrative_unit` *(SCD Type 2 — 34 Provinces, 2-Tier Model)*
- Phản ánh **Nghị quyết `202/2025/QH15`** (`34` đơn vị cấp tỉnh: `6` thành phố trực thuộc Trung ương + `28` tỉnh; mô hình `2` cấp `PROVINCE_CITY` và `COMMUNE_WARD_SPECIAL`).
- Thuộc tính chính: `admin_unit_sk` (PK), `admin_unit_id`, `unit_code`, `name`, `level_type`, `parent_code`, `version`, `effective_from`, `effective_to`, `is_current`, `legal_reference`.
- Bảng đi kèm `administrative_unit_aliases`: ánh xạ tên 63 tỉnh/huyện cũ sang `admin_unit_id` hiện hành.

### 2.2. `dim_destination` & `destinations` (PostgreSQL + PostGIS)
- Thuộc tính chính: `destination_id` (`UUID` PK), `canonical_name`, `normalized_name`, `category` (`BEACH`, `MOUNTAIN`, `CULTURE`, `FOOD`, `ENTERTAINMENT`), `location` (`GEOGRAPHY(Point, 4326)` + GiST index), `admin_unit_id`, `opening_hours_json` (`NULLABLE`), `estimated_ticket_price_vnd` (`BIGINT NULLABLE >= 0`), `verification_status` (`VERIFIED`, `UNVERIFIED`, `STALE`), `data_quality_score` (`0..100`), `primary_source`, `is_stale`, `pipeline_run_id`, `updated_at`.

### 2.3. Gold Fact Tables (`dbt`)
- `fct_poi_snapshot_daily`: `(date_key, destination_sk, admin_unit_sk, source_sk, dq_score, has_opening_hours, has_ticket_price, is_stale)`.
- `fct_provincial_coverage`: `(date_key, province_unit_sk, total_pois, pct_has_hours, pct_has_price, pct_stale, avg_dq_score, quarantine_count)`.
- `fct_data_quality_run`: `(run_id, date_key, layer, records_in, records_passed, records_quarantined, schema_drift_detected)`.
- `fct_search_demand_daily`: `(date_key, admin_unit_sk, category, search_count, zero_result_count)`.

### 2.4. Metadata, Governance & Thin Consumer Tables (PostgreSQL)
- `data_sources`, `ingestion_watermarks`, `pipeline_runs`, `data_quality_runs`, `data_lineage_records`, `api_clients` (`key_hash`, `tier`, `rate_limit`), `users`, `demo_trips`, `demo_itinerary_drafts` (max 2/trip), `demo_share_links` (128-bit `token_hash`), `agent_conversations`, `llm_usage_metrics`, `audit_logs`.

---

## 3. Data Quality Gates, Retention & Privacy

- **Great Expectations Gate (`BRL-TRN-002`, `BRL-TRN-003`):** Kiểm tra Schema Compatibility (chặn breaking schema change), biên tọa độ Việt Nam (`lat ∈ [8.0, 23.5]`, `lng ∈ [102.0, 110.0]`), non-null khóa (`canonical_name`, `location`, `primary_source`, `updated_at`). Thuộc tính phụ thiếu giữ `NULL` kèm `UNVERIFIED`.
- **Deduplication (`BRL-TRN-004`):** `ST_DWithin <= 150m` + độ tương đồng tên chuẩn hóa `>= 0.82`; tỷ lệ trùng sau Silver `< 2%`.
- **Volume Anomaly Gate (`BRL-OBS-001`):** Chặn auto-swap sang PostGIS nếu số lượng POI hợp lệ của 1 tỉnh sụt giảm `> 20%` bất thường.
- **PII Compliance (`Nghị định 13/2023/NĐ-CP`):** Tuyệt đối không đưa `email`, `api_key`, `ip_raw` vào Kafka telemetry hoặc External LLM payload.
