# API & EXTERNAL INTERFACE REQUIREMENTS — TripMind Data Platform

- **Project:** TripMind Data Platform — Tourism Data Lakehouse, Gold Data API & Thin AI Consumer
- **Document ID:** `API-TRIPMIND-001`
- **Version:** `2.0.0-draft`
- **Status:** `READY FOR APPROVAL`
- **Phase:** Phase C — Data Engineering-First Architecture
- **Single Source of Truth:** [SRS.md](file:///home/nguyen-son-minh/Downloads/TripMind%20AI/docs/SRS.md)
- **Last Updated:** `2026-12-10`

---

## 1. Gold Data & Observability API (`Python / FastAPI` — `/api/v1`)

Hợp nhất toàn bộ tầng API trên **Python / FastAPI** kết nối **PostgreSQL/PostGIS**, **Redis**, **Apache Kafka**, **Valhalla** và **MinIO/DuckDB** (loại bỏ Java Spring Boot).

### 1.1. Authentication & Rate Limiting
- **Admin / Demo User:** Bearer JWT (`POST /api/v1/auth/login`), lưu phiên trong Redis.
- **B2B Data Consumers:** Header `X-API-Key` lưu dạng hash (`api_clients`), áp dụng rate-limit theo tier trên Redis (`429 Too Many Requests` khi vượt ngưỡng).

### 1.2. Endpoint Contract Matrix

| Domain | Endpoint | Method | Allowed Actors | Key Behavior & Guards |
|---|---|---|---|---|
| **Health** | `/health`, `/ready` | `GET` | Public | Kiểm tra kết nối PostGIS, Redis, Kafka, MinIO/DuckDB. |
| **Gold POI** | `/api/v1/destinations` | `GET` | Public / B2B (`X-API-Key`) | Tìm kiếm toàn quốc (`34` tỉnh), hỗ trợ tên mới & alias tên cũ, lọc 5 loại hình & `min_dq_score`, trả provenance + `UNVERIFIED` minh bạch, đẩy `search_telemetry_events` (no PII) vào Kafka. |
| **Spatial** | `/api/v1/destinations/nearby` | `GET` | Public / B2B (`X-API-Key`) | Truy vấn bán kính (`lat`, `lng`, `radius_km`) hoặc `bbox` bằng PostGIS `ST_DWithin`/`ST_Intersects` (P95 `< 500 ms`). |
| **Detail** | `/api/v1/destinations/{id}` | `GET` | Public / B2B | Chi tiết POI, `destination_aliases`, `destination_source_mappings`, `is_stale`. |
| **Lineage** | `/api/v1/destinations/{id}/lineage` | `GET` | Data Engineer / B2B | Truy vết chuỗi `bronze_object_uri -> silver_record_id -> gold_destination_id`. |
| **Feedback** | `/api/v1/destinations/{id}/feedback` | `POST` | Demo User / B2B | Validate payload -> redact PII -> produce event lên Kafka `poi_feedback_events` (`202 Accepted`). |
| **Admin Unit** | `/api/v1/admin-units` | `GET` | Public / B2B | Danh mục 34 tỉnh/2 cấp (SCD2 `is_current=true`) và resolve tên 63 tỉnh/huyện cũ. |
| **Analytics** | `/api/v1/analytics/coverage` | `GET` | Data Engineer / B2B / Analyst | Trả `fct_provincial_coverage` cho đủ 34 tỉnh (`total_pois`, `% hours`, `% price`, `% stale`, `avg_dq_score`). |
| **Quarantine** | `/api/v1/quarantine`, `/api/v1/pipeline-runs` | `GET`, `POST` | Data Engineer (`JWT Admin`) | Xem danh sách bản ghi lỗi DQ Gate, lịch sử Airflow `PipelineRun` và `DataQualityRun`. |
| **B2B Keys** | `/api/v1/b2b/api-keys` | `GET`, `POST`, `DELETE` | Data Engineer (`JWT Admin`) | Tạo và thu hồi tức thì `X-API-Key` trên DB + Redis. |
| **Thin AI** | `/api/v1/demo/agent/plan` | `POST` | Demo User (`JWT`) | Thin AI Travel Demo (7 tools gọi Gold PostGIS + `Valhalla`, max 8 loops, spend cap, lưu tối đa 2 nháp demo). |
| **Share Demo** | `/api/v1/demo/shared-trips/{shareToken}` | `GET` | Public (`ShareLink`) | Xem lịch trình demo read-only (`410 Gone` nếu hết hạn/thu hồi). |

---

## 2. Apache Kafka Event Contracts (`specs/kafka/*.schema.json`)

- `poi_feedback_events`: `{ event_id, event_time, schema_version, destination_id, issue_type, suggested_fields, note_redacted }`.
- `search_telemetry_events`: `{ event_id, event_time, schema_version, query_normalized, admin_unit_id, category, result_count, zero_result }`.
- `pipeline_trigger_events`: `{ event_id, event_time, schema_version, source_name, province_code, trigger_reason }`.
- `dlq_events`: `{ original_topic, failed_at, retry_count, error_reason, raw_payload }`.

---

## 3. Thin Web Portal (`Next.js`)

1. **Data Coverage & Lineage Portal (`/data-portal`):** Scorecard 34 tỉnh/thành, biểu đồ nhu cầu tìm kiếm, bảng `PipelineRun` / `DataQualityRun`, cây `DataLineage` và hàng đợi Quarantine.
2. **Gold POI Explorer & Thin AI Demo (`/`):** Bản đồ `MapLibre GL JS` tra cứu điểm đến toàn quốc, gửi feedback vào Kafka và khung chat AI Travel Demo hiển thị tuyến đường `Valhalla`.

---

## 4. Standard Error Envelope (`RFC 7807`)

Mọi lỗi API trả về chuẩn JSON kèm `trace_id`:
`{ "type": "...", "title": "...", "status": 429, "error_code": "RATE_LIMIT_EXCEEDED", "detail": "...", "trace_id": "..." }`.

*(Chi tiết OpenAPI 3.0.3 đầy đủ xem tại [gold-data-api.v1.yaml](file:///home/nguyen-son-minh/Downloads/TripMind%20AI/specs/openapi/gold-data-api.v1.yaml)).*
