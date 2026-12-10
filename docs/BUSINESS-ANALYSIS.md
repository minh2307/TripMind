# BUSINESS ANALYSIS — TripMind Data Platform (Data Engineering-First)

- **Project:** TripMind Data Platform — National-Scale Tourism Data Lakehouse, Gold Data API & Thin AI Consumer
- **Document ID:** `BA-TRIPMIND-001`
- **Version:** `0.4.0`
- **Status:** `UNDER REVIEW`
- **Phase:** Phase B — Business Analysis (Data Engineering-First Pivot)
- **Reference:** [SRS.md](file:///home/nguyen-son-minh/Downloads/TripMind%20AI/docs/SRS.md)
- **Last Updated:** `2026-12-10`

> [!NOTE]
> Tài liệu này được cập nhật lên phiên bản `0.4.0` theo định hướng **Data Engineering-First**: **Tourism Data Lakehouse & Gold Data Platform** là sản phẩm lõi; **Gold Data API (`FastAPI`)** và **Thin Web / AI Travel Demo (`Next.js`)** chỉ là lớp tiêu thụ mỏng (Thin Consumption Layer) để chứng minh dữ liệu sạch, không hallucination và phục vụ quan sát độ phủ/chất lượng dữ liệu. Các nghiệp vụ ứng dụng tiêu dùng nặng (`M6` Budget chi tiết, `M7` Cộng tác 4 vai trò phức tạp, `M8` Chia tiền nhóm) được chuyển sang **Downstream Application / Future Scope**.

---

## 1. Product Vision & Positioning

### 1.1. Product Vision

**TripMind Data Platform** là nền tảng **Kỹ thuật Dữ liệu Du lịch (Tourism Data Engineering Platform)** kiến trúc **Lakehouse Medallion (`Bronze -> Silver -> Gold`)** trên quy mô toàn quốc Việt Nam (`34` đơn vị hành chính cấp tỉnh, mô hình `2` cấp theo Nghị quyết `202/2025/QH15`), giải quyết trực diện bài toán dữ liệu du lịch phân mảnh, trùng lặp, thiếu kiểm chứng và biến động địa giới hành chính cho doanh nghiệp TravelTech, công ty lữ hành (B2B) và các ứng dụng AI du lịch:

- **Thu thập đa nguồn hợp pháp & Streaming sự kiện:** Kết hợp Batch/Incremental Connectors (theo `watermark` & checksum) từ OpenStreetMap, Wikidata/Wikipedia, GSO/GADM, cổng du lịch công khai và luồng sự kiện thời gian thực qua **Apache Kafka** (phản hồi sai sót POI, telemetry tìm kiếm, trigger làm mới theo vùng).
- **Lưu trữ Lakehouse ACID chuẩn Enterprise:** Lưu trữ 3 tầng `Bronze -> Silver -> Gold` trên **MinIO (S3-compatible)** với định dạng bảng **Apache Iceberg** (hỗ trợ ACID merge/upsert, Schema Evolution, Partitioning theo `source`/`province_code`/`event_date`, và Time Travel/Replay).
- **Chuẩn hóa không gian, Khử trùng & Data Contracts:** Sử dụng **DuckDB + Python (Pandas/Polars)** và **Great Expectations** để chuẩn hóa tọa độ WGS84, ánh xạ địa giới 2 cấp (kèm alias tên cũ 63 tỉnh/huyện), khử trùng đa nguồn, chấm điểm chất lượng (`0–100`) và cách ly bản ghi vi phạm vào **Quarantine / Dead-Letter Queue (DLQ)**.
- **Analytical Data Warehouse (Star Schema):** Mô hình hóa tầng **Gold Analytical Marts** bằng **dbt** (`dim_administrative_unit` SCD Type 2, `dim_destination`, `dim_data_source`, `fct_poi_coverage_daily`, `fct_data_quality_run`, `fct_search_demand_daily`) phục vụ BI, báo cáo độ phủ 34 tỉnh/thành và phân tích nhu cầu du lịch.
- **Data Orchestration & Observability:** Điều phối toàn bộ pipeline bằng **Apache Airflow**, theo dõi `Data Lineage` đầu-cuối, `Freshness SLA` (`STALE` alerting) và bất thường khối lượng dữ liệu.
- **Lớp tiêu thụ mỏng (Thin Serving & Demo Consumer):** Cung cấp **Gold Data API (`FastAPI` + `PostgreSQL/PostGIS`)** và giao diện **Data Coverage Portal + Thin AI Travel Planner Demo (`Next.js` + `Valhalla`)** để chứng minh dữ liệu Gold vận hành thực tế và chống AI hallucination.

### 1.2. Product Positioning, Enterprise Value & Architectural Boundary

- **Định vị cốt lõi:** `Enterprise Tourism Data Lakehouse + Geospatial ETL/ELT + Gold Data API` (kèm Thin AI & Web Consumer).
- **Giải quyết nỗi đau doanh nghiệp (B2B Data Value & Monetization):**
  1. **Single Source of Truth dữ liệu du lịch Việt Nam (B2B Gold Data API):** Các công ty lữ hành, OTA, và startup AI Travel không cần tự cào/làm sạch lại dữ liệu OSM/Wiki rời rạc hay lo gãy hệ thống khi sáp nhập địa giới hành chính (`202/2025/QH15`); có thể tiêu thụ trực tiếp Gold Data API chuẩn hóa kèm `source`, `license_type`, `updated_at`, `data_quality_score` và `Data Lineage`.
  2. **BI & Data Marts cho điều hành du lịch:** Cung cấp báo cáo độ phủ POI, mức độ thiếu thuộc tính (giờ mở cửa, giá vé) và xu hướng tìm kiếm theo từng tỉnh/thành phố thông qua Star Schema (`dbt` + `DuckDB`).
  3. **Hỗ trợ gián tiếp cho Sale Tour / AI Travel App (Thin Consumer):** Cho phép Sale Tour hoặc người dùng cuối tìm kiếm điểm đến, xem kiểm chứng độ tin cậy dữ liệu và chạy AI lập lịch trình mẫu dựa 100% trên Gold Data API + Routing xác định (`Valhalla`), gắn **Affiliate Outbound Links** (Future Scope) thay vì ôm nghiệp vụ OTA.
- **Không phải OTA & Không phải Super-App CRUD (Hard Boundary):**
  - Không triển khai đặt phòng/vé, thanh toán trực tuyến, tồn kho, hủy/hoàn tiền (Non-OTA).
  - Không triển khai các module nghiệp vụ tiêu dùng nặng trong MVP lõi DE: quản lý ngân sách chi tiết 4 loại chi phí (`M6`), cộng tác 4 vai trò phức tạp/comment threads (`M7`), chia tiền nhóm & tất toán công nợ $\sum \text{Balance} = 0$ (`M8`). Các năng lực này thuộc **Downstream Application / Future Scope**.

---

## 2. Business Goals & High-Level Business Requirements

### 2.1. Business Goals

| Goal ID | Business Goal | Mô tả mục tiêu | Thước đo định hướng |
|---|---|---|---|
| `BG-001` | Xây dựng Tourism Data Lakehouse chuẩn Enterprise (Bronze/Silver/Gold) | Lưu trữ dữ liệu du lịch toàn quốc trên MinIO (S3) + Apache Iceberg hỗ trợ ACID upsert, partitioning, time travel và idempotent replay. | `100%` dữ liệu Gold truy vết được về Bronze (`lineage`) và tái chạy idempotent không trùng lặp. |
| `BG-002` | Đảm bảo chất lượng, Data Contracts & cách ly lỗi tự động | Áp dụng Great Expectations kiểm định schema, tọa độ WGS84 trong lãnh thổ VN, khử trùng đa nguồn và đẩy bản ghi lỗi sang Quarantine/DLQ. | Tỷ lệ trùng lặp sau Silver `< 2%`; `0` bản ghi lỗi tọa độ/thiếu `source` lọt vào Gold. |
| `BG-003` | Thích ứng biến động địa giới hành chính Việt Nam (`202/2025/QH15`) | Mô hình hóa `dim_administrative_unit` dạng SCD Type 2 (`34` đơn vị cấp tỉnh, `2` cấp) kèm `AdministrativeUnitAlias` ánh xạ tên cũ (63 tỉnh/huyện trước sáp nhập). | `0` thay đổi code khi cập nhật phiên bản hành chính mới; `100%` alias cũ ánh xạ đúng. |
| `BG-004` | Thu thập tăng cường (Incremental/Watermark) & Event Streaming thời gian thực | Giảm chi phí thu thập lại toàn bộ bằng `watermark` incremental loading; kết hợp Apache Kafka tiếp nhận phản hồi sai sót POI và telemetry tìm kiếm. | Giảm `>= 60%` thời gian nạp tăng cường so với full load; độ trễ ingest sự kiện Kafka `< 10 s`. |
| `BG-005` | Cung cấp Gold Analytical Marts (dbt Star Schema) & Coverage Observability | Xây dựng mô hình Star Schema (`dim_*`, `fct_*`) trên DuckDB/Iceberg xuất báo cáo độ phủ, độ đầy đủ thuộc tính và độ tươi (`STALE`) theo 34 tỉnh/thành. | Báo cáo độ phủ 34 tỉnh cập nhật tự động sau mỗi DAG Airflow chạy thành công. |
| `BG-006` | Phục vụ Gold Data API & Thin AI Consumer chống Hallucination | Xuất bản Gold Data API (`FastAPI` + `PostgreSQL/PostGIS`) và giao diện demo mỏng (Data Portal + AI Travel Planner) chỉ dùng dữ liệu xác thực từ Gold + `Valhalla`. | `0%` AI hallucination tên địa điểm; search/spatial query P95 `< 300 ms`. |
| `BG-007` | Sẵn sàng thương mại hóa B2B Data Platform & kiểm soát chi phí vận hành | Đóng gói các lớp truy cập cho đối tác B2B (Commercial Gold Data API, Data Marts export) và theo dõi Unit Economics / LLM spend cap qua metrics. | Có sẵn phân quyền API Key/Tier cho B2B Consumer và thống kê chi phí vận hành/pipeline. |

### 2.2. High-Level Business Requirements (DE-First Modules)

| BR ID | Module | Mô tả yêu cầu nghiệp vụ cấp cao | Phân loại phạm vi | Ghi chú phạm vi |
|---|---|---|---|---|
| `BR-001` | `DE-1` — Source Ingestion & Incremental Watermark | Kết nối hợp pháp 3+ nguồn (OSM, Wikidata/Wiki, Cổng du lịch, GSO/GADM); kiểm duyệt ToS/license; nạp tăng cường theo `watermark` & checksum vào Bronze Iceberg. | **MVP (Core DE)** | Hỗ trợ replay/backfill theo nguồn, tỉnh và ngày. |
| `BR-002` | `DE-2` — Kafka Event Streaming & Micro-Batch Ingestion | Thu nhận sự kiện `poi_feedback_events`, `search_telemetry_events`, `pipeline_trigger_events` qua Kafka, xử lý micro-batch vào Bronze và đẩy lỗi sang Kafka DLQ. | **MVP (Core DE)** | Bảo đảm phản hồi sai sót POI từ người dùng/đối tác đi thẳng vào luồng làm giàu dữ liệu. |
| `BR-003` | `DE-3` — Silver Normalization, Spatial Dedup & Data Contracts | Dùng Python/DuckDB + Great Expectations kiểm tra Schema Evolution, chuẩn hóa UTF-8/WGS84, ánh xạ địa giới 2 cấp, khử trùng đa nguồn (`ST_DWithin` + fuzzy match), chấm DQ Score và cách ly Quarantine. | **MVP (Core DE)** | Chặn breaking schema change trước khi ảnh hưởng Gold. |
| `BR-004` | `DE-4` — Gold Analytical Warehouse (dbt Star Schema) & Iceberg Serving | Xây dựng các bảng `dim_*`, `fct_*` (bao gồm `dim_administrative_unit` SCD Type 2), tính chỉ số phủ 34 tỉnh, `STALE` flags và đồng bộ nguyên tử vào PostgreSQL/PostGIS. | **MVP (Core DE)** | Hỗ trợ Iceberg Time Travel & dbt docs/lineage. |
| `BR-005` | `DE-5` — Airflow Orchestration & Data Observability | Điều phối toàn bộ DAG (`ingest -> streaming -> silver/DQ -> gold sync -> dbt marts`), cảnh báo SLA freshness, anomaly volume drop, lưu `PipelineRun` & `DataLineageRecord`. | **MVP (Core DE)** | Giám sát tập trung qua Airflow UI + Data Portal. |
| `BR-006` | `APP-1` — Gold Data API & B2B/Auth Gateway (`FastAPI`) | Cung cấp REST API truy vấn POI toàn quốc (`34` tỉnh, `ST_DWithin`/BBox, alias tên cũ), provenance/DQ metadata, báo cáo độ phủ tỉnh và xác thực cơ bản (JWT / API Key). | **MVP (Serving Layer)** | Hợp nhất API trên Python/FastAPI (loại bỏ Spring Boot). |
| `BR-007` | `APP-2` — Thin Data Portal & AI Travel Demo (`Next.js` + `Valhalla`) | Giao diện mỏng gồm: (a) Data Coverage & Lineage Dashboard (34 tỉnh), (b) Bản đồ khám phá POI (`MapLibre`), (c) Thin AI Travel Planner + Routing demo chứng minh dữ liệu Gold. | **MVP (Thin Consumer)** | Giữ tối đa 1–2 nháp demo & `ShareLink` read-only cơ bản; không làm app cộng tác/tài chính nặng. |
| `BR-008` | Downstream Travel App & Monetization Extensions (`M6/M7/M8/M9`) | Quản lý ngân sách VND chi tiết (`M6`), cộng tác 4 vai trò phức tạp (`M7`), chia tiền nhóm $\sum \text{Balance} = 0$ (`M8`), RAG (`M9`), Affiliate outbound links, đặt chỗ OTA, xuất PDF. | **Downstream / Future Scope** | Tách khỏi lõi DE MVP để tập trung nguồn lực cho Data Platform. |

---

## 3. Stakeholder & Actor Analysis

### 3.1. Stakeholder Analysis

| Stakeholder ID | Stakeholder | Vai trò / Mối quan tâm chính | Kỳ vọng đối với TripMind Data Platform |
|---|---|---|---|
| `STK-001` | Data Engineer / Data Platform Owner | Thiết kế, vận hành Lakehouse, đảm bảo tính đúng đắn, khả năng mở rộng và tái chạy pipeline. | Pipeline idempotent, có Data Contracts, Great Expectations gate, dbt tests, Airflow DAG rõ ràng và lineage 100%. |
| `STK-002` | Data Analyst / BI Consumer | Khai thác dữ liệu độ phủ, chất lượng POI và nhu cầu tìm kiếm du lịch theo 34 tỉnh/thành. | Star Schema sạch trên Gold (`dim_*`, `fct_*`), truy vấn nhanh bằng DuckDB/SQL, số liệu nhất quán. |
| `STK-003` | Khách hàng Doanh nghiệp B2B (OTA, Công ty Lữ hành, TravelTech) | Mua hoặc tích hợp dữ liệu điểm đến Việt Nam chuẩn hóa, hợp pháp bản quyền và cập nhật theo địa giới mới. | Gold Data API ổn định, rõ `source`/`license_type`/`updated_at`/`data_quality_score`, không trùng lặp. |
| `STK-004` | AI / Application Engineer (Downstream Consumer) | Tiêu thụ dữ liệu POI xác thực để dựng AI Travel Agent không bịa thông tin. | API tìm kiếm không gian nhanh, gắn cờ thuộc tính thiếu (`UNVERIFIED`) minh bạch. |
| `STK-005` | Product Owner / Người du lịch thử nghiệm | Kiểm chứng giá trị thực tế của dữ liệu Gold thông qua bản đồ khám phá và AI planner demo. | Giao diện Data Portal & Thin Demo chạy thông suốt từ nguồn -> Gold -> UI. |
| `STK-006` | Data Steward / System Admin | Quản trị nguồn dữ liệu (`DataSource`), duyệt bản ghi Quarantine, xử lý feedback sai sót từ Kafka và kích hoạt cập nhật hành chính. | Có công cụ giám sát Airflow, DQ report, Quarantine queue và Audit Log. |
| `STK-007` | Nhà cung cấp dữ liệu & Pháp lý (`OSM`, `Wikidata`, `GSO`, `Cổng du lịch`) | Tuân thủ bản quyền (ODbL, CC0/CC BY-SA), rate limit, attribution và bảo vệ dữ liệu cá nhân (`13/2023/NĐ-CP`). | Chỉ ingest nguồn đã duyệt `tos_approved = true`, lưu đủ attribution trong `DestinationSourceMapping`. |

### 3.2. Actor Analysis (MVP DE-First)

| Actor ID | Actor | Loại | Mô tả & Phạm vi tương tác |
|---|---|---|---|
| `ACT-001` | **Data Engineer / Admin** | Human (Privileged) | Vận hành Airflow DAGs, cấu hình `DataSource`, kiểm tra Quarantine/DLQ, xem Data Coverage & Lineage Dashboard, kích hoạt cập nhật danh mục hành chính. |
| `ACT-002` | **B2B API Consumer / Analyst** | Human / System | Truy vấn Gold Data API (qua API Key/JWT) và khai thác Analytical Marts (`fct_provincial_coverage`, `fct_search_demand_daily`) trên DuckDB/SQL. |
| `ACT-003` | **Demo End-User / Travel Advisor** | Human | Sử dụng Thin Web Consumer để tìm kiếm địa điểm toàn quốc, gửi phản hồi sai sót POI (đẩy sự kiện vào Kafka), và chạy thử AI Travel Planner + ShareLink demo. |
| `ACT-004` | **External Data & Service Providers** | External Systems | Nguồn dữ liệu (`OSM`, `Wikidata`, `GSO/GADM`, `Public Tourism Portals`), `External LLM API` (`Gemini 2.5 Flash`/`GPT-4o-mini`), và `Valhalla` Routing Engine. |

---

## 4. System Boundary & Scope Separation

### 4.1. End-to-End DE-First MVP Scope

MVP tập trung **80%+ năng lực vào Data Engineering Platform** theo luồng khép kín từ thu thập -> chuẩn hóa -> mô hình hóa -> phục vụ -> tiêu thụ mỏng:

1. **Quản trị Địa giới Hành chính SCD Type 2:** Nạp và quản lý `34` đơn vị cấp tỉnh và cấp xã trực thuộc (`Nghị quyết 202/2025/QH15`) cùng alias tên cũ (`63` tỉnh/huyện) trên Iceberg + PostGIS.
2. **Batch/Incremental Ingestion (`Bronze`):** Airflow kích hoạt Python connectors nạp dữ liệu từ 3+ nguồn hợp pháp theo `watermark` & checksum vào **MinIO (`Bronze Iceberg`)**.
3. **Event Streaming (`Kafka`):** Tiếp nhận sự kiện `poi_feedback_events` (báo sai giờ mở cửa/đóng cửa) và `search_telemetry_events` qua **Apache Kafka** vào Bronze streaming & kích hoạt làm giàu/cập nhật dữ liệu.
4. **Silver Transformation, Spatial Dedup & DQ Gate:** **DuckDB + Python** chuẩn hóa UTF-8/WGS84, khử trùng lặp không gian + chuỗi, tính `data_quality_score`; **Great Expectations** kiểm tra Data Contracts & Schema Evolution; bản ghi lỗi đẩy vào **Quarantine Iceberg / Kafka DLQ**.
5. **Gold Warehouse & Analytical Marts (`dbt`):** **dbt** xây dựng Star Schema (`dim_*`, `fct_*`) trên tầng Gold Iceberg/DuckDB và tính báo cáo độ phủ 34 tỉnh/thành + đánh dấu `STALE`.
6. **Gold Serving Sync (`PostgreSQL/PostGIS`):** Đồng bộ nguyên tử (atomic upsert) bảng Gold phục vụ (`destinations`, `destination_aliases`, `destination_source_mappings`, `administrative_units`) sang PostGIS.
7. **Gold Data API (`FastAPI`):** Xuất bản REST API tìm kiếm không gian, tra cứu lineage/DQ score, báo cáo độ phủ 34 tỉnh và thu nhận feedback event đẩy vào Kafka.
8. **Thin Consumption Layer (`Next.js` + AI Demo + `Valhalla`):** Hiển thị Data Coverage & Lineage Portal, bản đồ khám phá POI (`MapLibre GL JS`) và AI Travel Planner demo mỏng (gọi Gold API + Valhalla, giữ tối đa 2 nháp demo & `ShareLink` read-only).

### 4.2. Downstream App & Future Scope (Ngoài phạm vi MVP DE)

- **Downstream Consumer Apps:** Quản lý ngân sách VND chi tiết (`M6`), Cộng tác nhóm 4 vai trò/bình luận (`M7`), Chia tiền nhóm & bù trừ $\sum \text{Balance} = 0$ (`M8`), AI Travel Knowledge Assistant RAG (`M9`), xuất PDF/báo giá tour.
- **TravelTech Monetization mở rộng:** Billing Portal cho gói Pro/B2B SaaS, Affiliate Outbound Links (Booking/Agoda/Klook), Thương mại hóa đa tầng cho Commercial Gold Data API.
- **Explicitly Excluded (Non-OTA):** Không đặt phòng/vé, không thanh toán trực tuyến, không quản lý tồn kho, không hủy/hoàn tiền booking.

---

## 5. End-to-End Data Platform Architecture Flow

```mermaid
flowchart LR
    subgraph Sources["1. Sources & Events"]
        S1["Batch/API Sources\n(OSM, Wikidata, GSO/GADM, Portals)"]
        S2["App / User Feedback & Search Telemetry"]
    end

    subgraph Ingest["2. Ingestion & Streaming"]
        CONN["Python Incremental Extractors\n(Watermark + License Gate)"]
        KFK["Apache Kafka\n(Feedback, Telemetry, DLQ)"]
    end

    subgraph Lakehouse["3. MinIO S3 + Apache Iceberg Lakehouse (Airflow Orchestrated)"]
        BR["Bronze Iceberg\n(Raw Immutable + Streaming)"]
        SV["Silver Layer (DuckDB + Python)\nUTF-8, WGS84, Spatial Dedup, Alias"]
        GE["Great Expectations\nData Contracts & DQ Gate"]
        QR["Quarantine Iceberg / DLQ"]
        GLD["Gold Iceberg + dbt Star Schema\n(dim_*, fct_* Marts, Lineage)"]
    end

    subgraph Serving["4. Serving & Thin Consumer"]
        PG["PostgreSQL + PostGIS\n(Gold Operational Store)"]
        API["FastAPI\n(Gold Data API + Thin AI Demo + Valhalla)"]
        UI["Next.js\n(Data Coverage Portal + Map + Thin AI Planner)"]
    end

    S1 --> CONN --> BR
    S2 --> KFK --> BR
    BR --> SV --> GE
    GE -- "Invalid / Schema Drift" --> QR
    GE -- "Passed DQ" --> GLD
    GLD -->|"Atomic Upsert"| PG
    PG <--> API <--> UI
    UI -.->|"Feedback & Search Events"| KFK
```
