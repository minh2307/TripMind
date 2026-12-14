# BUSINESS ANALYSIS — TripMind Data Platform (`v2.2.0-draft`)

- **Project:** TripMind — National-Scale Tourism Data Lakehouse, Local Guide Hub & Affiliate Travel Platform
- **Document ID:** `BA-TRIPMIND-001`
- **Version:** `0.6.0` *(aligned with SRS `v2.2.0-draft`)*
- **Status:** `READY FOR APPROVAL`
- **Phase:** Phase B — Business Analysis (Data Lakehouse, Local Guide Hub & Affiliate Alignment)
- **Single Source of Truth:** [SRS.md](file:///home/nguyen-son-minh/Downloads/TripMind%20AI/docs/SRS.md)
- **Last Updated:** `2026-12-10`

> [!NOTE]
> Tài liệu này được cập nhật lên phiên bản `0.5.0` đồng bộ hoàn toàn với **SRS `v2.1.0-draft`**: giữ vững lõi **Tourism Data Lakehouse** (`34` tỉnh/thành, `2` cấp theo Nghị quyết `202/2025/QH15`, SCD Type 2) và **AI Planner 0% hallucination**; chốt **5 điểm nóng Golden Seed (`OQ-026`)**, chốt cơ chế chia sẻ hoa hồng **Affiliate 4 nhóm dịch vụ (`OQ-024`: 35% HDV Thường / 45% Thổ địa xác thực trên Net Commission, 7 ngày Last-Click, T+45, tối thiểu 200.000 VND, loại 100% self-click)** và hoàn thiện hệ sinh thái **Local Guide Hub** (`Lịch trình thổ địa`, `Lịch trình sống` Plan B, ghim cổng đón, Micro-tour Non-OTA). Thương mại hóa B2B Gold Data API cùng `M6/M7/M8/M9` và OTA booking nằm ngoài MVP (Future Scope).

---

## 1. Product Vision & Positioning

### 1.1. Product Vision

**TripMind** là nền tảng **Tourism Data Lakehouse, Local Guide Hub & Affiliate Travel Platform** phủ toàn quốc Việt Nam (`34` đơn vị hành chính cấp tỉnh, mô hình `2` cấp theo Nghị quyết `202/2025/QH15`), ưu tiên dữ liệu sâu giàu thuộc tính tại **5 điểm nóng du lịch trọng điểm (`OQ-026`, ~670–870 POI)**:

1. **TP. Đà Nẵng (cụm Đà Nẵng – Hội An):** 150–200 POI *(Flagship, kiểm chứng ánh xạ tên cũ Quảng Nam/Hội An, di tích và bãi biển)*.
2. **TP. Hà Nội:** 150–200 POI *(Mật độ quán ăn/di tích dày, kiểm chứng spatial dedup `<= 150m` và kết nối Micro-tour phố cổ)*.
3. **Tỉnh Lâm Đồng (trọng tâm Đà Lạt):** 120–150 POI *(Địa hình đồi núi kiểm chứng `Valhalla` và nút "Chữa cháy" Plan B khi trời mưa)*.
4. **TP. Hồ Chí Minh (mở rộng):** 150–200 POI *(Biến động điểm ăn uống/giải trí nhanh, kiểm chứng Kafka feedback thời gian thực và cờ `STALE`)*.
5. **Đảo Phú Quốc (thuộc tỉnh An Giang mới):** 100–120 POI *(Đặc khu/hải đảo kiểm chứng lưu xem lịch trình khi yếu sóng và vé vui chơi giải trí giá trị cao)*.

Kiến trúc lõi gồm 4 tầng:
- **Ingestion & Event Streaming (`Python Extractors` + `Apache Kafka KRaft`):** Kiểm duyệt `tos_approved = true` & `redistribution_policy`, nạp tăng cường theo `watermark` & checksum, thu nhận sự kiện thời gian thực (`poi_feedback_events`, `search_telemetry_events`, `affiliate_click_events`, `pipeline_trigger_events`) kèm `dlq_events`.
- **Medallion Lakehouse & Analytical DWH (`MinIO S3 + Apache Iceberg + PyIceberg + DuckDB + Great Expectations + dbt`):** Lưu trữ bất biến (`Bronze`), làm sạch/Spatial Join 2 cấp/khử trùng đa nguồn/DQ Gate & Quarantine (`Silver`), mô hình hóa Star Schema + Affiliate Attribution Marts (`Gold` với Iceberg Time Travel).
- **Operational Serving & Affiliate Attribution (`PostgreSQL/PostGIS + Redis + FastAPI`):** Đồng bộ nguyên tử Gold -> PostGIS (P95 CRUD/Search `< 300 ms`, Spatial `< 500 ms`), RBAC 3 vai trò (`TRAVELER`, `TOUR_GUIDE`, `ADMIN`), chuyển hướng Affiliate 4 nhóm kèm tracking `sub_id` và chống self-click.
- **Traveler, Tour Guide & Observability App (`Next.js + MapLibre GL JS + Valhalla + External LLM`):** Landing Page (`/`) -> Đăng nhập/Đăng ký (`/login`, `/register`), Giao diện Khách du lịch (Discovery Map `/explore`, Trình tự tạo & chỉnh sửa tuyến đi `/trips` & `/trips/[id]`, AI Planner 0% hallucination, nút Plan B, gợi ý giờ tự do, liên kết Affiliate 4 nhóm, xem offline cơ bản, xem chia sẻ `/shared/[shareToken]`), Guide Studio (`/guide/studio`), và Data Coverage Portal (`/data-portal`).

### 1.2. Product Positioning & Architectural Boundary (Non-OTA)

- **Định vị cốt lõi:** `Enterprise Tourism Data Lakehouse + Geospatial ETL/ELT + Traveler & Local Guide Hub + Non-OTA Affiliate TravelTech`.
- **Ranh giới Non-OTA & Future Scope (Hard Boundary):**
  - Tuyệt đối không đặt phòng/vé trực tiếp, không thu tiền/thanh toán trực tuyến, không quản lý tồn kho, không hoàn hủy booking.
  - Thương mại hóa B2B Gold Data API (Multi-Tenant Billing, Commercial API Key Tiering & Data Marketplace), quản lý ngân sách VND chi tiết (`M6`), cộng tác 4 vai trò phức tạp (`M7`), chia tiền nhóm $\sum \text{Balance} = 0$ (`M8`), AI Knowledge Assistant RAG (`M9`), xuất PDF thuộc **Downstream Application / Future Scope**.

---

## 2. Business Goals & High-Level Business Requirements

### 2.1. Business Goals (`BG-001`..`BG-007`)

| Goal ID | Business Goal | Mô tả mục tiêu | Thước đo định hướng |
|---|---|---|---|
| `BG-001` | Tourism Data Lakehouse chuẩn Enterprise | Lưu trữ ACID 3 tầng trên MinIO + Apache Iceberg, truy vết lineage 100% và hỗ trợ Time Travel/Replay. | `100%` dữ liệu Gold truy vết được về Bronze (`lineage`) và tái chạy idempotent. |
| `BG-002` | Tự động hóa Data Contracts & Quality Gates | Kiểm định chất lượng bằng Great Expectations, khử trùng đa nguồn `< 2%` và cách ly lỗi vào Quarantine/DLQ. | Tỷ lệ trùng lặp `< 2%`; `0` bản ghi lỗi tọa độ/thiếu `source` vào Gold. |
| `BG-003` | Thích ứng địa giới hành chính Việt Nam (`202/2025/QH15`) | Mô hình hóa `dim_administrative_unit` SCD Type 2 (`34` tỉnh/thành + `2` cấp) kèm ánh xạ tên cũ (`63` tỉnh/huyện). | `0` sửa code khi cập nhật địa giới; `100%` alias cũ ánh xạ đúng. |
| `BG-004` | Thu thập tăng cường, Event Streaming & Ghi nhận Click Affiliate | Giảm tải nạp dữ liệu bằng `watermark` và tiếp nhận feedback/telemetry/chuyển hướng Affiliate (`affiliate_click_events`) qua Kafka. | Giảm `>= 60%` thời gian incremental load; độ trễ ingest Kafka `< 10 s`. |
| `BG-005` | Gold Analytical Warehouse (`dbt` Star Schema), Coverage & Affiliate Marts | Xây dựng `dim_*`/`fct_*`, báo cáo độ phủ 34 tỉnh, cờ `STALE` và bảng đối soát hoa hồng `fct_affiliate_attribution_daily`. | Báo cáo 34 tỉnh & Affiliate attribution cập nhật sau mỗi DAG run. |
| `BG-006` | Trải nghiệm Khách du lịch & Local Guide Hub | API CRUD/Search P95 `< 300 ms`, Spatial P95 `< 500 ms`; AI Planner 0% hallucination, nút Plan B, gợi ý giờ tự do, Lịch trình thổ địa & Lịch trình sống. | `0%` AI hallucination; đồng bộ Plan B tức thì cho khách theo dõi. |
| `BG-007` | Mô hình Affiliate 4 nhóm dịch vụ (Non-OTA) & Chia sẻ hoa hồng HDV | Liên kết Affiliate 4 nhóm (`HOTEL`, `FOOD`, `ACTIVITY`, `TRANSPORT`), chia sẻ **35% HDV Thường / 45% Thổ địa xác thực** trên Net Commission (Last-Click 7 ngày, T+45, tối thiểu 200.000 VND) và tối ưu chi phí LLM. | `0` self-click lọt đối soát; kiểm soát chi phí LLM bằng cache + spend cap. |

### 2.2. High-Level Business Requirements (8 Core MVP Modules)

| BR ID | Module | Mô tả yêu cầu nghiệp vụ cấp cao | Phân loại phạm vi | Ghi chú phạm vi |
|---|---|---|---|---|
| `BR-001` | `DE-1` — Ingestion & Incremental Watermark | Nạp danh mục hành chính 34 tỉnh/2 cấp SCD2 (`FR-ING-001`) và thu thập đa nguồn theo watermark + kiểm duyệt ToS/bản quyền (`FR-ING-002`), ưu tiên sâu 5 điểm nóng Golden Seed. | **MVP (Core DE)** | Hỗ trợ replay/backfill theo `(source, province_code, date_range)`. |
| `BR-002` | `DE-2` — Kafka Event Streaming & DLQ | Thu nhận `poi_feedback_events`, `search_telemetry_events`, `affiliate_click_events`, `pipeline_trigger_events` qua Kafka, micro-batch vào Bronze Iceberg và đẩy lỗi sang `dlq_events`. | **MVP (Core DE)** | Phục vụ cả cập nhật thực địa POI lẫn đối soát click Affiliate. |
| `BR-003` | `DE-3` — Silver Spatial Dedup & DQ Contracts | DuckDB + Python + Great Expectations chuẩn hóa UTF-8/WGS84, spatial join 2 cấp, khử trùng `<= 150m`, chấm DQ Score (`0–100`), chặn Breaking Schema Change và đẩy lỗi vào Quarantine. | **MVP (Core DE)** | Bảo vệ Gold khỏi schema drift & tọa độ ngoài biên giới VN. |
| `BR-004` | `DE-4` — Gold dbt Star Schema & Iceberg | Xây dựng `dim_*`, `fct_*` (kèm `dim_affiliate_partner`, `fct_affiliate_attribution_daily`), SCD Type 2 hành chính 34 tỉnh, Time Travel via PyIceberg. | **MVP (Core DE)** | `100%` dbt tests pass; sẵn sàng cho BI & đối soát T+45. |
| `BR-005` | `DE-5` — Airflow Orchestration & Observability | Điều phối 6 DAGs tự động/backfill, OpenLineage-compatible `DataLineageRecord`, gắn cờ `STALE` theo SLA và Volume Anomaly Gate (`> 20%` drop). | **MVP (Core DE)** | Ngăn chặn sự cố xóa nhầm dữ liệu tràn sang PostGIS. |
| `BR-006` | `APP-1` — Gold Serving API, Auth/RBAC & Affiliate Tracking | Đồng bộ nguyên tử Gold -> PostGIS + Redis flush; REST API tìm kiếm không gian 34 tỉnh, RBAC 3 vai trò (`TRAVELER`, `TOUR_GUIDE`, `ADMIN`), chuyển hướng Affiliate tracking & chống self-click. | **MVP (Serving Layer)** | Hợp nhất toàn bộ trên Python/FastAPI. |
| `BR-007` | `APP-2` — Traveler Discovery, Trip Builder, AI Planner & Plan B | Landing Page (`/`), Đăng nhập/Đăng ký (`/login`, `/register`), Bản đồ MapLibre GL JS (`/explore`), Trình tự tạo & chỉnh sửa tuyến đi cá nhân (`/trips`, `/trips/[id]`), AI Planner 0% hallucination (7 tools + Valhalla + cache tuyến phổ biến), nút Chữa cháy Plan B, gợi ý giờ tự do, liên kết Affiliate 4 nhóm, xem chia sẻ (`/shared/[shareToken]`) và xem offline cơ bản. | **MVP (Thin Consumer)** | Giữ tối đa 2 nháp AI/trip & `ShareLink` read-only. |
| `BR-008` | `APP-3` — Tour Guide Hub & Affiliate Revenue Share | Huy hiệu Thổ địa xác thực, Lịch trình thổ địa (clone kế thừa `creator_guide_id`), Live Itinerary Plan B một chạm + ghim cổng đón + nhắc giờ, Micro-tour inquiry Non-OTA, Dashboard hoa hồng 35%/45%. | **MVP (Guide & Affiliate)** | Đối soát Net Commission T+45, ngưỡng rút 200.000 VND. |
| `BR-009` | Downstream App & B2B Commercial Extensions | Thương mại hóa B2B Gold Data API (Multi-Tenant Billing, API Key Tiering), `M6` Budget chi tiết, `M7` Cộng tác 4 vai trò, `M8` Chia tiền nhóm, `M9` RAG, xuất PDF, OTA booking. | **Downstream / Future Scope** | Tách khỏi MVP để giữ trọng tâm Lakehouse, Traveler/Guide & Affiliate. |

---

## 3. Stakeholder & Actor Analysis

### 3.1. Stakeholders (`STK-001`..`STK-007`)

| Stakeholder ID | Stakeholder | Vai trò / Mối quan tâm chính | Kỳ vọng đối với TripMind |
|---|---|---|---|
| `STK-001` | Data Engineer / Platform Owner | Thiết kế, vận hành Lakehouse, đảm bảo tính đúng đắn, idempotency và lineage. | Pipeline có Data Contracts, Great Expectations gate, dbt tests, Airflow DAG rõ ràng và lineage 100%. |
| `STK-002` | Khách du lịch (`Traveler / End-User`) | Tìm điểm đến sạch không bịa đặt, lập lịch trình nhanh, xử lý sự cố Plan B và xem offline khi yếu sóng. | Bản đồ minh bạch nguồn/DQ, AI Planner 0% hallucination, nút Plan B hữu ích, liên kết Affiliate rõ ràng. |
| `STK-003` | Người dẫn tour / Thổ địa (`Tour Guide / Local Guide`) | Xuất bản lịch trình chuẩn, điều phối đoàn theo Lịch trình sống, nhận yêu cầu Micro-tour và kiếm hoa hồng chia sẻ minh bạch. | Công cụ Guide Studio mượt mà, huy hiệu Thổ địa xác thực (45%), đối soát click & hoa hồng 35%/45% minh bạch. |
| `STK-004` | Đối tác mạng lưới Affiliate (`Booking`, `Agoda`, `Klook`, `KKday`, `Vexere`...) | Nhận traffic chất lượng đúng ngữ cảnh qua liên kết `sub_id` minh bạch, không gian lận click. | Chuyển hướng tuân thủ điều khoản đối tác, loại bỏ self-click/spam, đối soát chuẩn xác. |
| `STK-005` | Product Owner | Giám sát tiến độ, chất lượng dữ liệu 5 điểm nóng Golden Seed và hiệu quả chuyển đổi Affiliate vs chi phí LLM. | Dashboard độ phủ 34 tỉnh, Unit Economics rõ ràng, kiểm thử E2E đạt 100%. |
| `STK-006` | Data Steward / System Admin | Quản trị `DataSource`, duyệt Quarantine, xử lý feedback thực địa từ Kafka và kích hoạt cập nhật hành chính. | Có giao diện `/data-portal`, Quarantine queue, SystemAlert và Audit Log đầy đủ. |
| `STK-007` | Khách hàng B2B tương lai (`Future Scope`) | Khai thác Gold Data API thương mại hóa ở giai đoạn sau MVP. | Kiến trúc Gold Data & `redistribution_policy` sẵn sàng mở rộng đa tenant sau MVP. |

### 3.2. Actors (`ACT-001`..`ACT-004`)

| Actor ID | Actor | Loại | Mô tả & Phạm vi tương tác |
|---|---|---|---|
| `ACT-001` | **Data Engineer / Admin** | Human (Privileged) | Vận hành Airflow DAGs, quản trị `DataSource`, duyệt Quarantine/DLQ, giám sát `/data-portal`, kích hoạt cập nhật hành chính và đối soát hệ thống. |
| `ACT-002` | **Khách du lịch (`Traveler / End-User`)** | Human | Tìm kiếm POI (tên mới/cũ), gửi feedback sai sót POI vào Kafka, dùng AI Planner, bấm Plan B, nhân bản Lịch trình thổ địa, bấm Affiliate link và gửi yêu cầu Micro-tour. |
| `ACT-003` | **Người dẫn tour / Thổ địa (`Tour Guide / Local Guide`)** | Human | Tạo/xuất bản Lịch trình thổ địa, điều phối Live Itinerary (đổi Plan B một chạm, ghim cổng đón), nhận yêu cầu Micro-tour, theo dõi hoa hồng chia sẻ (35%/45%). |
| `ACT-004` | **External Data & Affiliate/Routing Providers** | External Systems | Nguồn dữ liệu (`OSM`, `Wikidata`, `GSO/GADM`, `Tourism Portals`), đối tác mạng lưới Affiliate (4 nhóm), `Valhalla` Routing Engine và `External LLM API`. |

---

## 4. End-to-End Data Platform & Application Flow

```mermaid
flowchart LR
    subgraph Sources["1. Sources & Live Events"]
        S1["Authorized Batch/API Sources\n(GSO/GADM, OSM, Wikidata, Portals)\n5 Golden Seed Hotspots"]
        S2["User Feedback, Search Telemetry & Affiliate Clicks"]
    end

    subgraph Ingest["2. Ingestion & Streaming"]
        CONN["Python Extractors\n(License/ToS Gate + Watermark)"]
        KFK["Apache Kafka KRaft\n(poi_feedback, search_telemetry, affiliate_click, trigger, dlq)"]
    end

    subgraph Lakehouse["3. MinIO + Apache Iceberg Lakehouse (Airflow Orchestrated)"]
        BR["Bronze Iceberg\n(Raw Immutable + Streaming)"]
        SV["Silver Layer (DuckDB + Python)\nUTF-8, WGS84, Spatial Dedup, Alias"]
        GE["Great Expectations\nData Contracts & DQ Gate"]
        QR["Quarantine Iceberg / DLQ"]
        GLD["Gold Iceberg (PyIceberg) + dbt Star Schema\n(dim_*, fct_*, dim_affiliate_partner, fct_affiliate_attribution_daily)"]
    end

    subgraph Serving["4. Serving, Traveler & Tour Guide Apps"]
        PG["PostgreSQL + PostGIS\n(Gold Store, Guide Templates, Live Trips, Affiliate Logs)"]
        API["FastAPI\n(Gold Places API, RBAC, Affiliate Redirect, AI Planner + Plan B + Valhalla)"]
        UI["Next.js\n(Landing/Auth + Explore + Trip Builder + Guide Studio + Data Portal)"]
    end

    S1 --> CONN --> BR
    S2 --> KFK --> BR
    BR --> SV --> GE
    GE -- "Invalid / Schema Drift" --> QR
    GE -- "Passed DQ" --> GLD
    GLD -->|"Atomic Upsert + Anomaly Gate"| PG
    PG <--> API <--> UI
    UI -.->|"Feedback, Telemetry & Affiliate Events"| KFK
```
