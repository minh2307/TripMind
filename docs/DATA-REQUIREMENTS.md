# DATA REQUIREMENTS — TripMind Data Platform

- **Project:** TripMind — National-Scale Tourism Data Lakehouse, Local Guide Hub & Affiliate Travel Platform
- **Document ID:** `DATA-TRIPMIND-001`
- **Version:** `2.1.0-draft`
- **Status:** `READY FOR APPROVAL`
- **Phase:** Phase C — Data Lakehouse, Local Guide Hub & Affiliate Architecture
- **Single Source of Truth:** [SRS.md](file:///home/nguyen-son-minh/Downloads/TripMind%20AI/docs/SRS.md)
- **Last Updated:** `2026-12-10`

---

## 1. Lakehouse Storage & Medallion Ownership (`MinIO S3` + `Apache Iceberg`)

Hệ thống tách bạch rõ trách nhiệm giữa **Lakehouse (`MinIO S3 + Apache Iceberg + PyIceberg`)**, **Analytical Warehouse (`dbt + DuckDB`)**, **Operational Serving DB (`PostgreSQL + PostGIS`)** và **Cache/Rate-Limit (`Redis`)**:

| Layer / Table | Format / Storage | Partitioning | Description |
|---|---|---|---|
| `bronze.raw_poi_events` | Apache Iceberg (MinIO) | `source_name`, `province_code`, `days(collected_at)` | Dữ liệu thô nguyên bản, bất biến (`append/merge` idempotent theo `payload_checksum`), ưu tiên sâu 5 điểm nóng Golden Seed (`OQ-026`). |
| `bronze.stream_poi_feedback` | Apache Iceberg (MinIO) | `days(event_time)` | Sự kiện phản hồi sai sót/cập nhật thực địa POI từ Kafka `poi_feedback_events`. |
| `bronze.stream_search_telemetry` | Apache Iceberg (MinIO) | `days(event_time)` | Sự kiện tìm kiếm (đã redact PII) từ Kafka `search_telemetry_events`. |
| `bronze.stream_affiliate_clicks` | Apache Iceberg (MinIO) | `days(event_time)` | Sự kiện click chuyển hướng Affiliate 4 nhóm (`sub_id`, `attribution_type`, `creator_guide_id`, không PII) từ Kafka `affiliate_click_events`. |
| `silver.destinations` | Apache Iceberg (MinIO) | `province_code` | Golden POI đã chuẩn hóa UTF-8/WGS84, gắn đơn vị hành chính 2 cấp, khử trùng đa nguồn (`<= 150m`). |
| `silver.destination_aliases` | Apache Iceberg (MinIO) | `province_code` | Toàn bộ tên gọi phụ, biệt danh và tên không dấu của POI. |
| `silver.destination_source_mappings` | Apache Iceberg (MinIO) | `source_name` | Ánh xạ mọi nguồn Bronze đóng góp vào 1 Golden Record kèm `license_type` và `redistribution_policy`. |
| `quarantine.poi_quarantine` | Apache Iceberg (MinIO) | `source_name`, `days(failed_at)` | Bản ghi vi phạm tọa độ VN, thiếu trường bắt buộc hoặc breaking schema change. |
| `gold.dim_*` & `gold.fct_*` | Apache Iceberg + DuckDB (`dbt`) | `date_key` / `province_code` | Gold Star Schema (bao gồm Affiliate Attribution Marts) phục vụ BI, độ phủ 34 tỉnh và Iceberg Time Travel. |

---

## 2. Gold Star Schema (`dbt`) & Operational PostGIS Entities

### 2.1. `dim_administrative_unit` *(SCD Type 2 — 34 Provinces, 2-Tier Model)*
- Phản ánh **Nghị quyết `202/2025/QH15`** (`34` đơn vị cấp tỉnh: `6` thành phố trực thuộc Trung ương + `28` tỉnh; mô hình `2` cấp `PROVINCE_CITY` và `COMMUNE_WARD_SPECIAL`).
- Thuộc tính chính: `admin_unit_sk` (PK), `admin_unit_id`, `unit_code`, `name`, `level_type`, `parent_code`, `version`, `effective_from`, `effective_to`, `is_current`, `legal_reference`.
- Bảng đi kèm `administrative_unit_aliases`: ánh xạ tên 63 tỉnh/huyện cũ sang `admin_unit_id` hiện hành.

### 2.2. `dim_destination` & `dim_data_source`
- `dim_destination`: `destination_sk`, `destination_id` (`UUID`), `canonical_name`, `category` (`BEACH`, `MOUNTAIN`, `CULTURE`, `FOOD`, `ENTERTAINMENT`), `latitude`, `longitude`, `admin_unit_sk`, `opening_hours_json` (`NULLABLE`), `ticket_price_vnd` (`BIGINT NULLABLE >= 0`), `verification_status` (`VERIFIED`, `UNVERIFIED`, `STALE`), `data_quality_score` (`0..100`), `primary_source`, `redistribution_policy` (`OPEN_SHARE_ALIKE`, `INTERNAL_ONLY`, `COMMERCIAL_CLEARED`), `attribution_required`, `is_stale`, `updated_at`.
- `dim_data_source`: `source_sk`, `source_name`, `license_type`, `redistribution_policy`, `attribution_required`, `tos_approved`.
- `dim_date`: `date_key`, `full_date`, `year`, `month`, `quarter`, `day_of_week`.
- `dim_affiliate_partner`: `partner_sk`, `partner_name`, `service_group` (`HOTEL`, `FOOD`, `ACTIVITY`, `TRANSPORT`), `tracking_template`, `is_active`.

### 2.3. Gold Fact Tables (`dbt`)
- `fct_poi_snapshot_daily`: `(date_key, destination_sk, admin_unit_sk, source_sk, dq_score, has_opening_hours, has_ticket_price, is_stale)`.
- `fct_provincial_coverage`: `(date_key, province_unit_sk, total_pois, pct_has_hours, pct_has_price, pct_stale, avg_dq_score, quarantine_count)`.
- `fct_data_quality_run`: `(run_id, date_key, layer, records_in, records_passed, records_quarantined, schema_drift_detected)`.
- `fct_search_demand_daily`: `(date_key, admin_unit_sk, category, search_count, zero_result_count)`.
- `fct_affiliate_attribution_daily`: `(date_key, admin_unit_sk, partner_sk, service_group, attribution_type, creator_guide_id, click_count, unique_session_count, estimated_commission_vnd, guide_share_vnd)` — đối soát `PLATFORM_DIRECT` (100% Nền tảng) vs `GUIDE_SHARED` (35% HDV Thường / 45% Thổ địa xác thực trên Net Commission, Last-Click 7 ngày, T+45, tối thiểu 200.000 VND, loại 100% self-click).

### 2.4. Operational PostGIS, Guide Hub, Affiliate & Governance Tables (PostgreSQL)
- **Serving & Lineage:** `destinations` (`GEOGRAPHY(Point, 4326)` + GiST index + GIN trigram), `destination_aliases`, `destination_source_mappings`, `administrative_units`, `administrative_unit_aliases`, `data_sources`, `ingestion_watermarks`, `pipeline_runs`, `data_quality_runs`, `data_lineage_records`, `audit_logs`.
- **Auth & RBAC:** `users` (`role`: `TRAVELER`, `TOUR_GUIDE`, `ADMIN`). *(Thương mại hóa `api_clients` B2B tách sang Future Scope)*.
- **Tour Guide Hub & Live Itinerary:** `guide_profiles` (`user_id`, `verified_badge`, `verified_feedback_count`, `service_provinces`), `guide_itinerary_templates` (`template_id`, `creator_guide_id`, `title`, `target_province_id`, `is_published`, `clone_count`), `itinerary_clones_and_live` (`trip_id`, `source_template_id`, `creator_guide_id`, `is_live_tour`, `version`, `pickup_point_geo`, `checklist_json`), `micro_tour_inquiries` (`inquiry_id`, `traveler_id`, `guide_id`, `desired_date`, `status`).
- **Affiliate Tracking (Non-OTA):** `affiliate_links` (`link_id`, `service_group`, `partner_id`, `target_url_template`), `affiliate_click_logs` (`click_id`, `service_group`, `attribution_type`, `source_template_id`, `creator_guide_id`).
- **Thin AI Demo:** `demo_trips`, `demo_itinerary_drafts` (tối đa 2 nháp/trip), `demo_share_links` (128-bit `token_hash`), `agent_conversations`, `llm_usage_metrics`.

---

## 3. Data Quality Gates, Freshness & Privacy

- **Great Expectations Gate (`BRL-TRN-002`, `BRL-TRN-003`):** Kiểm tra Schema Compatibility (chặn breaking schema change), biên tọa độ Việt Nam (`lat ∈ [8.0, 23.5]`, `lng ∈ [102.0, 110.0]`), non-null khóa (`canonical_name`, `location`, `primary_source`, `updated_at`). Thuộc tính phụ thiếu giữ `NULL` kèm `UNVERIFIED`.
- **Deduplication (`BRL-TRN-004`):** `ST_DWithin <= 150m` + độ tương đồng tên chuẩn hóa `>= 0.82`; tỷ lệ trùng sau Silver `< 2%`.
- **Volume Anomaly Gate (`BRL-OBS-001`):** Chặn auto-swap sang PostGIS nếu số lượng POI hợp lệ của 1 tỉnh sụt giảm `> 20%` bất thường.
- **PII Compliance (`Nghị định 13/2023/NĐ-CP`):** Tuyệt đối không đưa `email`, `password_hash`, `ip_raw`, `token` vào Kafka telemetry, Affiliate events hoặc External LLM payload.
