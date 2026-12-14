# API & EXTERNAL INTERFACE REQUIREMENTS — TripMind Data Platform

- **Project:** TripMind — National-Scale Tourism Data Lakehouse, Local Guide Hub & Affiliate Travel Platform
- **Document ID:** `API-TRIPMIND-001`
- **Version:** `2.2.0-draft`
- **Status:** `READY FOR APPROVAL`
- **Phase:** Phase C — Data Lakehouse, Local Guide Hub & Affiliate Architecture
- **Single Source of Truth:** [SRS.md](file:///home/nguyen-son-minh/Downloads/TripMind%20AI/docs/SRS.md)
- **Last Updated:** `2026-12-10`

---

## 1. Gold Data, Affiliate & Tour Guide API (`Python / FastAPI` — `/api/v1`)

Hợp nhất toàn bộ tầng API trên **Python / FastAPI** kết nối **PostgreSQL/PostGIS**, **Redis**, **Apache Kafka**, **Valhalla** và **MinIO/DuckDB**.

### 1.1. Authentication, RBAC & Rate Limiting
- **JWT Auth & RBAC 3 vai trò (`BRL-API-002`):** Đăng ký/đăng nhập (`POST /api/v1/auth/register`, `POST /api/v1/auth/login`), lưu phiên trong Redis, phân quyền theo 3 vai trò: `TRAVELER`, `TOUR_GUIDE`, `ADMIN`.
- **Rate Limiting (`Redis`):** Áp dụng sliding-window rate-limit trên Redis (`429 Too Many Requests` khi vượt ngưỡng).
- **Redistribution & Attribution (`BRL-ING-001`, `BRL-API-002`):** Dữ liệu Gold duy trì quản trị `redistribution_policy` và `attribution_required` nội bộ. *(Thương mại hóa B2B API Key tiering tách sang Future Scope)*.

### 1.2. Endpoint Contract Matrix

| Domain | Endpoint | Method | Allowed Actors | Key Behavior & Guards |
|---|---|---|---|---|
| **Health** | `/health`, `/ready` | `GET` | Public | Kiểm tra kết nối PostGIS, Redis, Kafka, MinIO/DuckDB. |
| **Auth / RBAC** | `/api/v1/auth/register`, `/api/v1/auth/login` | `POST` | Public / Authenticated | Cấp JWT kèm role (`TRAVELER`, `TOUR_GUIDE`, `ADMIN`), lưu session Redis. |
| **Gold POI** | `/api/v1/destinations` | `GET` | Public / Traveler / Guide | Tìm kiếm toàn quốc (`34` tỉnh), hỗ trợ tên mới & alias 63 tỉnh/huyện cũ, lọc 5 loại hình & `min_dq_score`, trả provenance + `UNVERIFIED` + `redistribution_policy`, đẩy `search_telemetry_events` (no PII) vào Kafka (P95 `< 300 ms`). |
| **Spatial** | `/api/v1/destinations/nearby` | `GET` | Public / Traveler / Guide | Truy vấn bán kính (`lat`, `lng`, `radius_km`) hoặc `bbox` bằng PostGIS `ST_DWithin`/`ST_Intersects` (P95 `< 500 ms`). |
| **Detail** | `/api/v1/destinations/{id}` | `GET` | Public / Traveler / Guide | Chi tiết POI, `destination_aliases`, `destination_source_mappings`, `is_stale`, liên kết Affiliate 4 nhóm đúng ngữ cảnh. |
| **Lineage** | `/api/v1/destinations/{id}/lineage` | `GET` | Admin / Authenticated | Truy vết chuỗi `bronze_object_uri -> silver_record_id -> gold_destination_id`. |
| **Feedback** | `/api/v1/destinations/{id}/feedback` | `POST` | Traveler / Guide / Admin | Validate payload -> redact PII -> produce event lên Kafka `poi_feedback_events` (`202 Accepted`); đóng góp chính xác tích điểm huy hiệu "Thổ địa xác thực". |
| **Admin Unit** | `/api/v1/admin-units` | `GET` | Public / Traveler / Guide | Danh mục 34 tỉnh/2 cấp (SCD2 `is_current=true`) và resolve tên 63 tỉnh/huyện cũ. |
| **Analytics** | `/api/v1/analytics/coverage` | `GET` | Admin / Product Owner | Trả `fct_provincial_coverage` cho đủ 34 tỉnh (`total_pois`, `% hours`, `% price`, `% stale`, `avg_dq_score`). |
| **Quarantine** | `/api/v1/quarantine`, `/api/v1/pipeline-runs` | `GET`, `POST` | Data Engineer (`ADMIN`) | Xem & duyệt bản ghi lỗi DQ Gate, xem lịch sử Airflow `PipelineRun` và `DataQualityRun`. |
| **User Trips & Route** | `/api/v1/trips`, `/api/v1/trips/{id}`, `/api/v1/trips/{id}/stops` | `GET`, `POST`, `PATCH`, `PUT`, `DELETE` | Traveler / Guide (`JWT`) | Tự tạo mới chuyến đi/tuyến đi cá nhân, tìm & thêm/xóa/sắp xếp thứ tự điểm dừng từ Gold DB, tính lộ trình qua `Valhalla` (`CAR`, `MOTORCYCLE`, `WALKING`). |
| **AI Planner** | `/api/v1/demo/agent/plan`, `/api/v1/trips/{id}/plan-b` | `POST` | Traveler / Guide (`JWT`) | AI Planner (7 tools gọi Gold PostGIS + `Valhalla`, max 8 loops, spend cap, cache tuyến phổ biến, max 2 nháp/trip), nút "Chữa cháy" đổi điểm Plan B và gợi ý giờ tự do quanh khách sạn. |
| **Share & Live View** | `/api/v1/demo/shared-trips/{shareToken}`, `/api/v1/guide/live-shared/{shareToken}` | `GET` | Public (`ShareLink`) | Xem lịch trình cá nhân / demo / Lịch trình sống read-only (`410 Gone` nếu hết hạn/thu hồi). |
| **Affiliate (4 Nhóm)** | `/api/v1/affiliate/links`, `/api/v1/affiliate/redirect` | `GET` | Traveler / Guide | Lấy link Affiliate 4 nhóm (`HOTEL`, `FOOD`, `ACTIVITY`, `TRANSPORT`) nhãn *"Liên kết đối tác"*; redirect `302/307` gắn `sub_id` & `creator_guide_id`, loại 100% self-click, produce `affiliate_click_events` lên Kafka. |
| **Guide Hub** | `/api/v1/guide/templates`, `/api/v1/guide/templates/{id}/clone`, `/api/v1/guide/live-trips/{id}`, `/api/v1/guide/micro-tours`, `/api/v1/guide/commissions` | `GET`, `POST`, `PATCH` | Tour Guide / Traveler | Tạo/xuất bản "Lịch trình thổ địa"; clone kế thừa `creator_guide_id`; cập nhật Live Itinerary (Plan B một chạm + ghim cổng đón + nhắc giờ); gửi/quản lý yêu cầu Micro-tour Non-OTA; xem Dashboard hoa hồng (35%/45%, T+45, min 200.000 VND). |

---

## 2. Apache Kafka Event Contracts (`specs/kafka/*.schema.json`)

- `poi_feedback_events`: `{ event_id, event_time, schema_version, destination_id, issue_type, suggested_fields, note_redacted }`.
- `search_telemetry_events`: `{ event_id, event_time, schema_version, query_normalized, admin_unit_id, category, result_count, zero_result }`.
- `affiliate_click_events`: `{ event_id, event_time, schema_version, click_id, service_group, partner_id, destination_id, attribution_type, source_template_id, creator_guide_id, session_hash, is_self_click }`.
- `pipeline_trigger_events`: `{ event_id, event_time, schema_version, source_name, province_code, trigger_reason }`.
- `dlq_events`: `{ original_topic, failed_at, retry_count, error_reason, raw_payload }`.

---

## 3. Web Application (`Next.js`)

1. **Landing Page (`/`):** Trang giới thiệu công khai giá trị TripMind (dữ liệu 34 tỉnh xác minh, AI Planner 0% hallucination, Lịch trình thổ địa & Affiliate 4 nhóm minh bạch) cùng CTA điều hướng tới Đăng nhập/Đăng ký hoặc xem thử bản đồ khám phá.
2. **Auth Flow (`/login`, `/register`):** Đăng nhập / đăng ký tài khoản cấp JWT và phân luồng theo 3 vai trò (`TRAVELER` -> `/explore`, `TOUR_GUIDE` -> `/guide/studio`, `ADMIN` -> `/data-portal`).
3. **Traveler Discovery Map, AI Planner & Plan B (`/explore`):** Bản đồ `MapLibre GL JS` tra cứu điểm đến toàn quốc (5 điểm nóng Golden Seed + 34 tỉnh), gửi feedback vào Kafka, khung chat AI Planner 0% hallucination, nút Chữa cháy Plan B, gợi ý giờ tự do, liên kết Affiliate 4 nhóm minh bạch và lưu xem offline cơ bản khi yếu sóng.
4. **User Trip & Route Builder (`/trips`, `/trips/[id]`):** Cho phép Khách du lịch / HDV tự tạo chuyến đi mới, chọn/thêm/xóa/sắp xếp lại thứ tự điểm dừng từ Gold DB, tính tuyến đường `Valhalla`, đổi điểm Plan B, lưu offline cơ bản và tạo `ShareLink`.
5. **Guide Studio & Commission Dashboard (`/guide/studio`):** Tạo/xuất bản Lịch trình thổ địa, điều phối Live Itinerary (đổi Plan B một chạm, ghim cổng đón, nhắc giờ tập trung), quản lý yêu cầu Micro-tour Non-OTA, huy hiệu Thổ địa xác thực và bảng thống kê click/hoa hồng chia sẻ (35%/45%, T+45, tối thiểu 200.000 VND).
6. **Data Coverage & Lineage Portal (`/data-portal`):** Scorecard 34 tỉnh/thành, biểu đồ nhu cầu tìm kiếm, thống kê Affiliate attribution theo 4 nhóm dịch vụ/tỉnh, bảng `PipelineRun` / `DataQualityRun`, cây `DataLineage` và hàng đợi Quarantine.
7. **Shared Trip / Live View (`/shared/[shareToken]`):** Trang công khai read-only để du khách mở link chia sẻ tuyến đi hoặc theo dõi cập nhật Live Itinerary từ HDV theo thời gian thực.

---

## 4. Standard Error Envelope (`RFC 7807`)

Mọi lỗi API trả về chuẩn JSON kèm `trace_id`:
`{ "type": "...", "title": "...", "status": 429, "error_code": "RATE_LIMIT_EXCEEDED", "detail": "...", "trace_id": "..." }`.

*(Chi tiết OpenAPI 3.0.3 đầy đủ xem tại [gold-data-api.v1.yaml](file:///home/nguyen-son-minh/Downloads/TripMind%20AI/specs/openapi/gold-data-api.v1.yaml)).*
