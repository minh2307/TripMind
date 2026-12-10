# SOFTWARE REQUIREMENTS SPECIFICATION (SRS)
## TripMind Data Platform — National-Scale Tourism Data Lakehouse, Gold Data API & Thin AI Consumer

| Metadata Field | Value |
|---|---|
| **Document Title** | Software Requirements Specification (SRS) — TripMind Data Platform |
| **Product Name** | TripMind Data Platform — Tourism Data Lakehouse & Thin AI Travel Consumer |
| **Document ID** | `SRS-TRIPMIND-001` |
| **Version** | `2.0.0-draft` |
| **Status** | `READY FOR APPROVAL` *(Not Approved — Pending Final User Sign-off)* |
| **Author / Owner** | TripMind Data Engineering & Architecture Team |
| **Approval Status** | `Pending User Approval` *(Maximum allowed status prior to formal sign-off: `READY FOR APPROVAL`)* |
| **Created Date** | `2026-12-09` |
| **Last Updated** | `2026-12-10` |
| **Intended Audience** | Product Owner, Data Engineers (`Python / Airflow / Kafka / DuckDB / dbt / Iceberg`), Analytics Engineers, Database/GIS Architects (`PostgreSQL / PostGIS`), Backend/AI Engineers (`FastAPI`), Frontend Engineers (`Next.js`), QA & Data Governance Analysts |

### Revision History

| Version | Date | Author | Summary of Changes |
|---|---|---|---|
| `0.1.0` | `2026-12-09` | Requirements Team | Initial Phase C draft aligned with pilot-only scope (`TP. Đà Nẵng`). |
| `1.0.0-draft`..`1.0.3-draft` | `2026-12-09` | Requirements Team | National-scale Vietnam (`34` provinces, 2-tier model per NQ `202/2025/QH15`) travel planner & data platform baseline. |
| `1.0.4-draft` | `2026-12-10` | Product & Business Alignment | B2B2C positioning & TravelTech monetization alignment. |
| `2.0.0-draft` | `2026-12-10` | Data Engineering Pivot Team | **Data Engineering-First Rewrite:** Xoay trục sản phẩm lõi thành **Enterprise Tourism Data Lakehouse & Gold Data Platform** (`MinIO S3 + Apache Iceberg + Apache Kafka + Apache Airflow + DuckDB + dbt + Great Expectations + PostgreSQL/PostGIS`); hợp nhất tầng API phục vụ trên `FastAPI` (Gold Data API + Thin AI Travel Demo với `Valhalla` & `Next.js` Data Coverage Portal); chuyển các nghiệp vụ ứng dụng nặng (`M6` Budget chi tiết, `M7` Cộng tác 4 vai trò phức tạp, `M8` Chia tiền nhóm, `Spring Boot` monolith) sang **Downstream Application / Future Scope**. |

---

## 1. Introduction

### 1.1 Purpose
Tài liệu Đặc tả Yêu cầu Phần mềm (SRS) này quy định đầy đủ, nhất quán và có thể kiểm chứng toàn bộ yêu cầu nghiệp vụ, kỹ thuật dữ liệu, hợp đồng dữ liệu (Data Contracts), chất lượng dữ liệu, chức năng, phi chức năng, giao diện API, ca sử dụng, bảo mật, rủi ro, tiêu chí nghiệm thu và ma trận truy vết cho hệ thống **TripMind Data Platform**. Tài liệu này là **tài liệu độc lập, tự chứa đầy đủ (self-contained) và là nguồn sự thật chính thức duy nhất (Single Source of Truth)** cho thiết kế và triển khai nền tảng Data Engineering cùng lớp tiêu thụ mỏng.

### 1.2 Scope
- **Tên sản phẩm:** TripMind Data Platform — National-Scale Tourism Data Lakehouse, Gold Data API & Thin AI Consumer.
- **Định vị sản phẩm (Data Engineering-First):** Nền tảng Kỹ thuật Dữ liệu Du lịch kiến trúc **Medallion Lakehouse (`Bronze -> Silver -> Gold`)** phủ toàn lãnh thổ Việt Nam (`34` đơn vị hành chính cấp tỉnh, mô hình `2` cấp theo Nghị quyết `202/2025/QH15`), cung cấp **Gold Analytical Warehouse (Star Schema)** và **Gold Data API** chuẩn hóa cho doanh nghiệp du lịch/B2B và các ứng dụng AI. Giao diện Web (`Next.js`) và AI Travel Planner (`FastAPI` + `Valhalla`) đóng vai trò **lớp tiêu thụ mỏng (Thin Consumer)** để trình diễn dữ liệu sạch, không hallucination và giám sát độ phủ/chất lượng dữ liệu.
- **Phạm vi địa lý MVP (Toàn quốc):** Phủ toàn bộ `34` đơn vị hành chính cấp tỉnh (`6` thành phố trực thuộc Trung ương và `28` tỉnh) cùng các đơn vị cấp xã trực thuộc (xã, phường, đặc khu), hỗ trợ lưu trữ phiên bản địa giới hành chính dạng **SCD Type 2** và ánh xạ tên cũ (`63` tỉnh/huyện trước `01/07/2025`). Không hardcode bất kỳ địa phương nào.
- **Phạm vi chức năng MVP (5 nhóm năng lực cốt lõi):**
  1. **`DE-1` Source Ingestion & Streaming (`Airflow` + `Python` + `Kafka`):** Thu thập tăng cường (`watermark` + checksum) từ nguồn hợp pháp vào Bronze Iceberg và tiếp nhận sự kiện thời gian thực (`poi_feedback_events`, `search_telemetry_events`) qua Kafka + DLQ.
  2. **`DE-2` Silver Transformation, Spatial Dedup & Data Contracts (`DuckDB` + `Great Expectations`):** Chuẩn hóa UTF-8/WGS84, ánh xạ địa giới 2 cấp, khử trùng lặp không gian + chuỗi đa nguồn, chấm điểm chất lượng (`0–100`), kiểm soát Schema Evolution và cách ly lỗi vào Quarantine Iceberg.
  3. **`DE-3` Gold Analytical Warehouse (`MinIO/Iceberg` + `dbt`):** Xây dựng Star Schema (`dim_administrative_unit` SCD2, `dim_destination`, `dim_data_source`, `dim_date`, `fct_poi_snapshot_daily`, `fct_provincial_coverage`, `fct_data_quality_run`, `fct_search_demand_daily`) và hỗ trợ Time Travel / Idempotent Replay.
  4. **`DE-4` Orchestration, Lineage & Observability (`Airflow` + Metadata Store):** Điều phối DAG tự động/backfill, truy vết lineage End-to-End, gắn cờ `STALE` theo SLA freshness và cảnh báo bất thường khối lượng dữ liệu (`volume anomaly`).
  5. **`APP` Gold Data Serving & Thin Consumer (`FastAPI` + `PostGIS` + `Next.js` + `Valhalla`):** Đồng bộ nguyên tử Gold -> PostGIS, cung cấp Gold Data REST API (Spatial Search, B2B API Key, Provenance/DQ, Coverage Reports), Data Coverage Portal và Thin AI Travel Planner Demo.
- **Phạm vi hạ nguồn & tương lai (Downstream App / Future Scope — Ngoài MVP DE):**
  - Nghiệp vụ ứng dụng tiêu dùng nặng: Quản lý ngân sách VND chi tiết (`M6`), Cộng tác 4 vai trò phức tạp & comment threads (`M7`), Chia tiền nhóm & bù trừ công nợ (`M8`), AI Knowledge Assistant RAG (`M9`), xuất PDF, Affiliate outbound links, đặt chỗ OTA (Non-OTA boundary).

### 1.3 Product Overview
Hệ thống vận hành theo 4 tầng kiến trúc tách bạch rõ trách nhiệm:
1. **Ingestion & Event Streaming Layer (`Python Extractors` + `Apache Kafka`):** Thực thi kiểm duyệt license, nạp tăng cường theo `watermark`, và thu nhận sự kiện phản hồi/telemetry thời gian thực có Dead-Letter Queue (`DLQ`).
2. **Medallion Lakehouse & Transformation Layer (`MinIO S3` + `Apache Iceberg` + `Apache Airflow` + `DuckDB` + `Great Expectations` + `dbt`):** Lưu trữ dữ liệu thô bất biến (`Bronze`), làm sạch/khử trùng/kiểm định Data Contracts (`Silver`), mô hình hóa Star Schema (`Gold Analytical Marts`), và lưu vết lineage/time-travel.
3. **Operational Serving Layer (`PostgreSQL/PostGIS` + `Redis` + `FastAPI`):** Đồng bộ nguyên tử dữ liệu Gold phục vụ truy vấn không gian P95 `< 300 ms`, cấp **Gold Data API** cho B2B/Frontend, và thu phát sự kiện telemetry sang Kafka.
4. **Thin Consumption & Demo Layer (`Next.js` + `MapLibre GL JS` + `Valhalla` + `External LLM`):** Giao diện Data Coverage & Lineage Portal (34 tỉnh) cùng Thin AI Travel Planner Demo dùng 100% dữ liệu xác thực từ Gold Data API.

### 1.4 Definitions, Acronyms and Abbreviations
| Thuật ngữ / Viết tắt | Định nghĩa |
|---|---|
| **Lakehouse (Medallion)** | Kiến trúc dữ liệu hợp nhất Data Lake (MinIO/Iceberg) và Data Warehouse (`dbt` Star Schema) qua 3 tầng **Bronze** (raw), **Silver** (cleaned/deduped/DQ-checked), **Gold** (serving & analytical marts). |
| **Apache Iceberg** | Định dạng bảng mở trên Object Storage (`MinIO S3`) hỗ trợ giao dịch ACID, Schema Evolution, Partition Evolution và Time Travel/Snapshot Replay. |
| **Watermark** | Mốc thời gian/ID xử lý thành công gần nhất giúp pipeline chỉ nạp dữ liệu mới hoặc thay đổi (Incremental Ingestion). |
| **Data Contract & DQ Gate** | Hợp đồng schema và tập quy tắc kiểm định chất lượng tự động (`Great Expectations`) chặn dữ liệu bẩn hoặc breaking schema change trước khi vào Silver/Gold. |
| **Quarantine / DLQ** | Vùng lưu trữ riêng (Iceberg Quarantine table / Kafka Dead-Letter Queue) chứa bản ghi lỗi/hỏng schema để điều tra và replay mà không làm sập pipeline. |
| **SCD Type 2** | Slowly Changing Dimension Type 2 — lưu lịch sử thay đổi đơn vị hành chính theo `effective_from`, `effective_to`, `is_current` và `version`. |
| **Star Schema** | Mô hình kho dữ liệu phân tích gồm các bảng chiều (`dim_*`) và bảng sự kiện/đo lường (`fct_*`) xây dựng bởi `dbt`. |
| **Zero-Hallucination Grounding** | Nguyên tắc AI Travel Demo chỉ sử dụng POI có thật từ Gold Data API và khoảng cách/thời gian từ `Valhalla`. |

### 1.5 References and Applicable Standards
- **ISO/IEC/IEEE 29148:2018:** Tham chiếu cấu trúc biên soạn đặc tả yêu cầu phần mềm.
- **Nghị quyết số 202/2025/QH15 (có hiệu lực từ `01/07/2025`):** Căn cứ pháp lý sắp xếp đơn vị hành chính Việt Nam còn **34 đơn vị cấp tỉnh** (`6` thành phố trực thuộc Trung ương + `28` tỉnh) và mô hình **2 cấp** (`Cấp tỉnh`, `Cấp xã`).
- **Nghị định `13/2023/NĐ-CP`:** Quy định bảo vệ dữ liệu cá nhân (PII redaction trước LLM & ẩn danh hóa telemetry).
- **WGS84 / EPSG:4326 & GeoJSON (RFC 7946) & RFC 7807:** Chuẩn dữ liệu không gian địa lý và chuẩn thông báo lỗi HTTP JSON.

### 1.6 Document Conventions
- Động từ **"phải"** (*shall*) là yêu cầu bắt buộc; **"nên"** (*should*) là khuyến nghị; **"có thể"** (*may*) là tùy chọn.
- Quy ước định danh: `BG-001`..`BG-007`, `STK-001`..`STK-007`, `ACT-001`..`ACT-004`, `BRL-*`, `FR-ING-*`, `FR-TRN-*`, `FR-OBS-*`, `FR-API-*`, `FR-UI-*`, `NFR-*`, `UC-001`..`UC-010`, `RSK-001`..`RSK-012`, `TC-DE-001`..`TC-DE-008`, `TC-NAT-001`..`TC-NAT-006`, `OQ-*`.

---

## 2. Overall Description

### 2.1 Product Perspective & System Architecture

```mermaid
flowchart TB
    subgraph Sources["External Sources & Live Events"]
        SRCS["Authorized Batch/API Sources\n(GSO + OSM/GADM, OSM Extract, Wikidata, Tourism Portals)"]
        EVENTS["User / API Telemetry & POI Feedback"]
    end

    subgraph Streaming["Event Bus (Apache Kafka)"]
        KFK["Kafka Topics\n(poi_feedback_events, search_telemetry_events, pipeline_trigger, dlq_events)"]
    end

    subgraph Orchestration["Orchestration & Quality"]
        AF["Apache Airflow\n(DAGs: Admin SCD2, Incremental Ingest, Micro-batch, Silver/DQ, Gold Sync, dbt Marts)"]
        GE["Great Expectations\n(Schema & DQ Gates)"]
    end

    subgraph Lakehouse["Lakehouse Storage (MinIO S3 + Apache Iceberg)"]
        BR["Bronze Iceberg\n(Raw Immutable + Watermark)"]
        SV["Silver Iceberg + DuckDB\n(UTF-8, WGS84, Spatial Dedup, Alias)"]
        QR["Quarantine Iceberg\n(Invalid / Breaking Schema)"]
        GLD["Gold Iceberg + dbt Star Schema\n(dim_*, fct_* Marts, Time Travel)"]
    end

    subgraph Serving["Operational Serving & Thin Consumer"]
        PG["PostgreSQL + PostGIS\n(Gold Operational Store)"]
        REDIS["Redis\n(Spatial/Search Cache, Rate Limit)"]
        API["FastAPI Service\n(Gold Data API, B2B Auth, Thin AI Agent + Valhalla)"]
        WEB["Next.js Web Portal\n(34-Province Coverage & Lineage Dashboard + MapLibre + Thin AI Demo)"]
    end

    SRCS -->|"License Gate + Watermark"| BR
    EVENTS --> KFK
    KFK -->|"Micro-batch"| BR
    AF -.->|"Orchestrates"| BR & SV & GLD & PG
    BR --> SV --> GE
    GE -- "Fail" --> QR
    GE -- "Pass" --> GLD
    GLD -->|"Atomic Upsert"| PG
    PG <--> API
    REDIS <--> API
    API <--> WEB
    API -.->|"Produce Events"| KFK
```

### 2.2 Operating Environment (Enterprise Data Engineering Stack)

| Tầng công nghệ | Công nghệ chuẩn | Vai trò trong kiến trúc |
|---|---|---|
| **Orchestration** | `Apache Airflow` | Điều phối DAGs theo lịch, theo sự kiện và backfill/replay có dependency & retry. |
| **Event Streaming** | `Apache Kafka` | Thu nhận `poi_feedback_events`, `search_telemetry_events`, `pipeline_trigger` và `dlq_events`. |
| **Object Storage & Table Format** | `MinIO (S3)` + `Apache Iceberg` | Lưu trữ 3 tầng Medallion + Quarantine hỗ trợ ACID merge, partitioning, schema evolution, time travel. |
| **Compute & Geospatial Processing** | `Python (Pandas/Polars)` + `DuckDB` | Biến đổi dữ liệu, Spatial Join (`ST_DWithin`), fuzzy deduplication và OLAP truy vấn Iceberg. |
| **Data Modeling & Warehouse** | `dbt (dbt-duckdb / dbt-postgres)` | Xây dựng Gold Star Schema (`dim_*`, `fct_*`), SCD Type 2, dbt tests và lineage docs. |
| **Data Quality & Contracts** | `Great Expectations` | Kiểm định Data Contracts, tọa độ, tỷ lệ null, schema drift và volume anomaly tự động. |
| **Operational Serving DB** | `PostgreSQL` + `PostGIS` | Lưu trữ bảng Gold phục vụ API không gian (GiST + trigram index), metadata `PipelineRun` & `AuditLog`. |
| **Cache & Rate Limiting** | `Redis` | Cache kết quả truy vấn Gold Data API, distance matrix `Valhalla` và rate limit API Key. |
| **Serving API & Thin AI** | `Python` + `FastAPI` | Cung cấp Gold Data REST API (B2B/UI), B2B API Key/JWT auth và Thin AI Travel Demo (7 tools). |
| **Routing & Maps** | `Valhalla` (OSM VN) + `MapLibre GL JS` | Định tuyến xác định (`CAR`, `MOTORCYCLE`, `WALKING`) và bản đồ tương tác. |
| **Web Portal (Thin UI)** | `Next.js` | Data Coverage/Lineage Portal (34 tỉnh), bản đồ khám phá POI và Thin AI Planner Demo. |
| **Container & Testing** | `Docker Compose`, `Pytest`, `Testcontainers` | Đóng gói toàn bộ cụm DE (`MinIO`, `Kafka`, `Airflow`, `PostGIS`, `Redis`, `FastAPI`, `Next.js`) và kiểm thử tự động. |

### 2.3 System Boundaries & Constraints
1. **Data Engineering Core First:** Mọi dữ liệu phục vụ API, bản đồ, báo cáo độ phủ và AI Demo **bắt buộc** đi qua pipeline `Bronze -> Silver -> Gold`; cấm ghi trực tiếp từ nguồn thô vào Operational DB bỏ qua tầng Silver/DQ Gate.
2. **Idempotency & Replayability:** Mọi DAG Airflow từ Bronze -> Silver -> Gold phải thiết kế **idempotent** theo khóa tự nhiên / `pipeline_run_id` / snapshot Iceberg để tái chạy không sinh bản ghi trùng.
3. **No Hardcoding Geographic Units:** Tuyệt đối không hardcode danh sách 34 tỉnh hoặc 63 tỉnh cũ trong SQL, Python hay Frontend; toàn bộ tra cứu thông qua `dim_administrative_unit` (SCD2) và `administrative_unit_aliases`.
4. **Non-OTA & Downstream Separation:** Không triển khai đặt phòng/vé, thanh toán, tồn kho, quản lý ngân sách chi tiết (`M6`), cộng tác 4 vai trò phức tạp (`M7`), hay chia tiền nhóm (`M8`) trong MVP DE.
5. **Legal & PII Compliance:** Chỉ ingest nguồn có `tos_approved = true`; tách PII khỏi Kafka telemetry và External LLM payload (`Nghị định 13/2023/NĐ-CP`).

---

## 3. Business Context & Normative Business Rules

### 3.1 Business Goals (`BG-001`..`BG-007`)
| Goal ID | Business Goal | Mô tả & Giá trị mang lại |
|---|---|---|
| `BG-001` | Tourism Data Lakehouse chuẩn Enterprise | Lưu trữ ACID 3 tầng trên MinIO + Iceberg, truy vết lineage 100% và hỗ trợ Time Travel/Replay. |
| `BG-002` | Tự động hóa Data Contracts & Quality Gates | Kiểm định chất lượng bằng Great Expectations, khử trùng đa nguồn `< 2%` và cách ly lỗi vào Quarantine/DLQ. |
| `BG-003` | Thích ứng địa giới hành chính Việt Nam (`202/2025/QH15`) | Mô hình hóa SCD Type 2 cho 34 tỉnh/thành + 2 cấp và ánh xạ tên cũ 63 tỉnh/huyện mà không sửa code. |
| `BG-004` | Thu thập tăng cường & Event Streaming thời gian thực | Giảm tải nạp dữ liệu bằng `watermark` và tiếp nhận feedback/telemetry qua Apache Kafka độ trễ thấp. |
| `BG-005` | Gold Analytical Warehouse (`dbt` Star Schema) & Coverage BI | Cung cấp số liệu độ phủ, độ đầy đủ thuộc tính và độ tươi `STALE` tự động trên 34 tỉnh/thành. |
| `BG-006` | Phục vụ Gold Data API & Thin AI Consumer chống Hallucination | Cung cấp API không gian P95 `< 300 ms` và AI Planner demo chỉ dùng dữ liệu xác thực từ Gold + `Valhalla`. |
| `BG-007` | Sẵn sàng thương mại hóa B2B Data Platform & kiểm soát chi phí | Phân quyền B2B API Key, theo dõi usage/cost LLM và sẵn sàng gói dữ liệu thương mại. |

### 3.2 Stakeholders & Actors
- **Stakeholders (`STK-001`..`STK-007`):** `STK-001` Data Engineer / Platform Owner; `STK-002` Data Analyst / BI Consumer; `STK-003` Khách hàng B2B (OTA, Công ty Lữ hành, TravelTech); `STK-004` AI / App Developer; `STK-005` Product Owner / End-User Demo; `STK-006` Data Steward / Admin; `STK-007` Nhà cung cấp dữ liệu & Pháp lý.
- **Actors (`ACT-001`..`ACT-004`):** `ACT-001` Data Engineer / Admin; `ACT-002` B2B API Consumer / Analyst; `ACT-003` Demo End-User / Travel Advisor; `ACT-004` External Data & Service Providers.

### 3.3 Normative Business Rules (`BRL-*`)

| Rule ID | Domain | Quy tắc nghiệp vụ bắt buộc (Normative Statement) | Lớp thực thi | Xử lý vi phạm |
|---|---|---|---|---|
| `BRL-ING-001` | Ingestion | Mọi nguồn dữ liệu trong `DataSource` phải có `license_type`, `tos_approved = true` và cấu hình rate-limit trước khi chạy bất kỳ DAG thu thập nào. | Airflow / Extractor | Chặn chạy DAG với nguồn chưa duyệt và ghi `AuditLog`. |
| `BRL-ING-002` | Ingestion | Các nguồn hỗ trợ thay đổi tăng cường phải lưu và cập nhật `IngestionWatermark` nguyên tử chỉ sau khi batch Bronze commit thành công vào Iceberg; hỗ trợ chế độ backfill/replay theo `(source, province_code, date_range)`. | Airflow / Iceberg | Nếu commit Bronze thất bại, giữ nguyên watermark cũ để lần sau chạy lại an toàn. |
| `BRL-ING-003` | Streaming | Sự kiện đẩy vào Kafka (`poi_feedback_events`, `search_telemetry_events`) phải hợp lệ theo JSON Schema đăng ký; bản ghi sai định dạng hoặc xử lý lỗi quá ngưỡng retry phải đẩy sang `dlq_events`. | FastAPI / Kafka Consumer | Không làm kẹt consumer group; lưu payload gốc + lý do lỗi vào DLQ. |
| `BRL-TRN-001` | Lakehouse | Dữ liệu phải đi tuần tự `Bronze (Immutable) -> Silver (Cleaned/Deduped) -> Gold (Serving & Marts)`; bảng Bronze Iceberg chỉ cho phép append/merge idempotent, không ghi đè mất lịch sử gốc. | Iceberg / Airflow | Từ chối publish Gold nếu không có `pipeline_run_id` hợp lệ từ Silver. |
| `BRL-TRN-002` | Schema / DQ | Mọi thay đổi schema ở đầu vào Silver phải kiểm tra tương thích với Data Contract; **breaking schema change** (mất cột bắt buộc, đổi kiểu dữ liệu không tương thích) phải dừng luồng nạp Gold và giữ nguyên snapshot Gold đang phục vụ. | Great Expectations / Airflow | Chuyển batch lỗi sang Quarantine, phát cảnh báo `CRITICAL` cho Data Engineer. |
| `BRL-TRN-003` | Silver DQ | Mỗi POI hợp lệ phải có tọa độ WGS84 nằm trong vùng địa lý hợp lệ của Việt Nam, tên chuẩn UTF-8, ít nhất 1 danh mục, `source` và `updated_at`; thuộc tính phụ thiếu (giờ mở cửa, giá vé, ảnh) phải để `NULL` kèm `verification_status = UNVERIFIED` (cấm bịa/điền 0 giả). | DuckDB / Great Expectations | Bản ghi vi phạm trường bắt buộc đẩy sang `quarantine_records`; bản ghi thiếu trường phụ đi qua kèm điểm `data_quality_score` tương ứng. |
| `BRL-TRN-004` | Dedup & Lineage | Khử trùng đa nguồn ở Silver kết hợp khoảng cách không gian (`ST_DWithin <= 150m` tùy loại hình) và độ tương đồng tên chuẩn hóa; khi hợp nhất thành 1 Golden Record, phải bảo toàn mọi tên phụ vào `DestinationAlias` và mọi nguồn đóng góp vào `DestinationSourceMapping`. | DuckDB / dbt | Bảo đảm `100%` Golden Record truy vết được về toàn bộ nguồn Bronze gốc. |
| `BRL-TRN-005` | Admin SCD2 | Danh mục đơn vị hành chính Việt Nam lưu theo **SCD Type 2** (`effective_from`, `effective_to`, `is_current`, `version`) cho `34` tỉnh/thành + `2` cấp (Nghị quyết `202/2025/QH15`), kèm `AdministrativeUnitAlias` cho 63 tỉnh/huyện cũ; cập nhật danh mục mới chỉ tạo phiên bản mới, không phá vỡ khóa lịch sử. | dbt / PostGIS | Mọi truy vấn theo tên cũ hay tên mới đều resolve đúng về `administrative_unit_sk` hiện hành. |
| `BRL-OBS-001` | Freshness & Anomaly | Tầng Gold đánh dấu cờ `is_stale = true` khi `NOW() - updated_at > freshness_sla_days` (`OQ-010`); mỗi lần chạy Silver/Gold phải kiểm tra độ sụt giảm khối lượng bản ghi theo tỉnh (`volume_drop > threshold` -> cảnh báo anomaly trước khi swap Gold). | dbt / Great Expectations | Chặn auto-swap sang PostGIS nếu sụt giảm dữ liệu bất thường vượt ngưỡng cấu hình. |
| `BRL-API-001` | Serving & Sync | Đồng bộ từ Gold Iceberg sang PostgreSQL/PostGIS phải thực thi nguyên tử (atomic upsert/transaction) kèm xóa/làm mới cache Redis liên quan. | Airflow / PostGIS | Rollback transaction PostGIS nếu lỗi giữa chừng, giữ nguyên dữ liệu phục vụ cũ. |
| `BRL-API-002` | Security & Auth | Gold Data API B2B yêu cầu `X-API-Key` (hoặc JWT hợp lệ), áp dụng rate-limit Redis theo tier; dữ liệu telemetry gửi Kafka và prompt gửi External LLM tuyệt đối không chứa PII (`email`, `password_hash`, `api_key`, `ip_raw`). | FastAPI / Redis | Trả `401`/`403`/`429` theo chuẩn RFC 7807; PII redaction trước log/Kafka/LLM. |
| `BRL-DEMO-001` | Thin AI Demo | Thin AI Travel Agent chỉ được gọi 7 tool qua Backend/Gold API, cấm tự bịa địa điểm/giá vé/giờ mở cửa/khoảng cách; mỗi lượt chạy giới hạn tối đa `8` vòng lặp tool và trần chi phí LLM ngày/tháng; lịch trình demo chỉ lưu dạng `DRAFT`/`PROPOSED` (tối đa 2 bản nháp demo) và `ShareLink` chỉ read-only. | FastAPI / AI Service | Hậu kiểm `validate_itinerary` mọi `destination_id` với Gold DB; trả `409` nếu vượt giới hạn nháp demo. |

---

## 4. Functional Requirements (15 Core DE & Thin Consumer Requirements)

> Mọi yêu cầu chức năng dưới đây đều định nghĩa đầy đủ 17 thuộc tính chuẩn kiểm thử (`ID`, `Name`, `Description`, `Priority`, `Scope`, `Primary Actor`, `Preconditions`, `Trigger`, `Main Flow`, `Alternative Flow`, `Exception Flow`, `Business Rules`, `Input`, `Output`, `Postconditions`, `Acceptance Criteria`, `Verification Method`).

### 4.1. Ingestion & Event Streaming (`FR-ING`)

#### `FR-ING-001` — Quản lý Danh mục Hành chính Việt Nam SCD Type 2 (`34` tỉnh/thành, `2` cấp)
- **Requirement ID:** `FR-ING-001`
- **Requirement Name:** Nạp và cập nhật phiên bản cây đơn vị hành chính Việt Nam SCD Type 2 + Alias tên cũ
- **Description:** Hệ thống phải nạp, lưu trữ và cập nhật danh mục `34` đơn vị hành chính cấp tỉnh và các đơn vị cấp xã trực thuộc (Nghị quyết `202/2025/QH15`, hiệu lực `01/07/2025`) theo chuẩn SCD Type 2 cùng bảng ánh xạ tên cũ (`63` tỉnh/huyện trước sáp nhập).
- **Priority:** `Must-Have` | **Scope:** `MVP`
- **Primary Actor:** `Data Engineer / Admin` (`ACT-001`)
- **Preconditions:** Có nguồn dữ liệu GSO / OSM / GADM được duyệt (`OQ-021`).
- **Trigger:** Chạy Airflow DAG `dag_admin_units_sync` khi khởi tạo hoặc khi Admin kích hoạt thủ công bản cập nhật địa giới mới.
- **Main Flow:**
  1. Đọc dữ liệu hành chính mới vào Bronze Iceberg.
  2. Kiểm tra tính toàn vẹn cây 2 cấp (`PROVINCE_CITY` -> `COMMUNE_WARD_SPECIAL`).
  3. Chạy mô hình dbt SCD Type 2 đóng `effective_to` bản cũ (`is_current = false`), mở bản mới (`is_current = true`), và sinh/cập nhật `AdministrativeUnitAlias`.
  4. Đồng bộ bảng hiện hành sang PostgreSQL/PostGIS.
- **Alternative Flow:** Cập nhật cục bộ danh sách alias khi phát hiện biến thể cách viết tên địa phương.
- **Exception Flow:** Thiếu mã cấp tỉnh hoặc cây cha-con gãy -> dừng DAG, giữ nguyên phiên bản hiện hành và cảnh báo Admin.
- **Business Rules:** `BRL-TRN-005`
- **Input:** Dataset GSO/GADM (`unit_code`, `name`, `level_type`, `parent_code`, `geometry`, `effective_from`, `legal_reference`).
- **Output:** Bảng `dim_administrative_unit` (Iceberg + PostGIS) và `administrative_unit_aliases`.
- **Postconditions:** Mọi truy vấn tên mới lẫn tên cũ đều ánh xạ chính xác về đơn vị hiện hành mà không sửa code.
- **Acceptance Criteria:** *Given* bản cập nhật giả lập đổi tên 1 phường/xã thuộc tỉnh mới, *When* kích hoạt `dag_admin_units_sync`, *Then* `dim_administrative_unit` giữ 2 dòng lịch sử (`is_current=false` cho bản cũ, `true` cho bản mới) và tìm theo tên cũ vẫn trả đúng `administrative_unit_id`.
- **Verification Method:** Pytest + dbt test + DuckDB/PostGIS integration test.

#### `FR-ING-002` — Thu thập Đa nguồn Tăng cường theo Watermark vào Bronze Iceberg
- **Requirement ID:** `FR-ING-002`
- **Requirement Name:** Incremental & Idempotent Multi-Source Ingestion vào MinIO Bronze Iceberg
- **Description:** Pipeline phải thu thập dữ liệu POI hợp pháp từ tối thiểu 3 nguồn (`OSM`, `Wikidata/Wikipedia`, `Cổng du lịch công khai`) dựa trên `IngestionWatermark` (chỉ nạp phần mới/thay đổi), ghi nguyên bản vào MinIO dưới định dạng **Apache Iceberg** phân vùng theo `source_name`, `province_code`, `ingestion_date`.
- **Priority:** `Must-Have` | **Scope:** `MVP`
- **Primary Actor:** `Data Engineer / Admin` (`ACT-001`), `External Data Providers` (`ACT-004`)
- **Preconditions:** `DataSource` có `tos_approved = true` và `is_active = true`.
- **Trigger:** Airflow DAG `dag_bronze_ingestion_incremental` chạy theo lịch hoặc chạy backfill theo tham số `(source, province_code, date_range)`.
- **Main Flow:**
  1. Kiểm tra `tos_approved` và đọc `last_watermark` từ bảng `IngestionWatermark`.
  2. Gọi API/Extract dữ liệu mới hơn `last_watermark` kèm rate-limiter và checksum nội dung.
  3. Merge/Append vào bảng `bronze.raw_poi_events` trên MinIO Iceberg kèm `ingestion_id`, `collected_at`, `payload_checksum`.
  4. Chỉ cập nhật `last_watermark` và trạng thái `PipelineRun = SUCCESS` sau khi commit Iceberg thành công.
- **Alternative Flow:** Chế độ `backfill` theo `province_code` đọc lại snapshot lịch sử mà không tạo bản ghi trùng nhờ khóa `(source_name, source_record_id, payload_checksum)`.
- **Exception Flow:** Nguồn chưa duyệt ToS -> chặn thực thi (`BRL-ING-001`); API timeout -> retry exponential backoff, ghi `PARTIAL`/`FAILED` và giữ nguyên watermark cũ.
- **Business Rules:** `BRL-ING-001`, `BRL-ING-002`, `BRL-TRN-001`
- **Input:** `DataSource` config + `last_watermark` + dữ liệu nguồn ngoài.
- **Output:** Bảng `bronze.raw_poi_events` (Iceberg trên MinIO) + `PipelineRun` + `IngestionWatermark` mới.
- **Postconditions:** Bronze lưu trữ nguyên bản bất biến, phân vùng chuẩn, sẵn sàng replay bất kỳ lúc nào.
- **Acceptance Criteria:** *Given* batch lần 1 nạp 100 POI và cập nhật watermark T1, *When* chạy lần 2 chỉ có 5 POI mới/sửa sau T1 (và chạy lại lần 2 bị replay), *Then* chỉ 5 bản ghi thay đổi được nạp mới và tổng số bản ghi không bị nhân đôi.
- **Verification Method:** Pytest + MinIO/Iceberg Testcontainers integration test.

#### `FR-ING-003` — Event Streaming Thời gian thực qua Apache Kafka & Dead-Letter Queue
- **Requirement ID:** `FR-ING-003`
- **Requirement Name:** Thu nhận sự kiện POI Feedback & Search Telemetry qua Apache Kafka kèm DLQ
- **Description:** Hệ thống phải tiếp nhận sự kiện bất đồng bộ qua Apache Kafka trên các topic chuẩn (`poi_feedback_events`, `search_telemetry_events`, `pipeline_trigger_events`), đồng bộ micro-batch vào Bronze Iceberg và định tuyến thông điệp lỗi sang `dlq_events`.
- **Priority:** `Must-Have` | **Scope:** `MVP`
- **Primary Actor:** `Demo End-User` (`ACT-003`), `B2B API Consumer` (`ACT-002`), `Data Engineer` (`ACT-001`)
- **Preconditions:** Cụm Kafka hoạt động và FastAPI Producer/Airflow Consumer đã kết nối.
- **Trigger:** Người dùng/B2B gửi báo cáo sai sót POI (đóng cửa, sai giờ/tọa độ) hoặc thực hiện tìm kiếm trên Gold Data API.
- **Main Flow:**
  1. FastAPI redact PII và publish event có `event_id`, `event_time`, `schema_version` lên Kafka topic tương ứng.
  2. Kafka Consumer / Micro-batch job đọc theo batch offset commit an toàn, kiểm tra JSON Schema.
  3. Ghi sự kiện hợp lệ vào `bronze.stream_poi_feedback` / `bronze.stream_search_telemetry` trên MinIO Iceberg.
- **Alternative Flow:** Event `poi_feedback_events` mức độ nghiêm trọng (báo đóng cửa vĩnh viễn) kích hoạt flag review cho Data Steward.
- **Exception Flow:** Message sai schema hoặc lỗi serialize quá 3 lần retry -> đẩy sang topic `dlq_events` kèm stacktrace/error reason để tránh nghẽn partition.
- **Business Rules:** `BRL-ING-003`, `BRL-API-002`
- **Input:** JSON events từ FastAPI API (`feedback`, `search_telemetry`).
- **Output:** Bronze streaming Iceberg tables + Kafka `dlq_events` (nếu lỗi).
- **Postconditions:** `100%` sự kiện hợp lệ vào Bronze không mất mát; lỗi được cô lập vào DLQ.
- **Acceptance Criteria:** *Given* gửi 10 `poi_feedback_events` hợp lệ và 2 message hỏng schema vào Kafka, *When* consumer chạy micro-batch, *Then* đúng 10 bản ghi vào Bronze Iceberg và đúng 2 bản ghi nằm trong `dlq_events`.
- **Verification Method:** Pytest + Kafka Testcontainers integration test.

---

### 4.2. Transformation, Data Quality & Analytical Warehouse (`FR-TRN`)

#### `FR-TRN-001` — Chuẩn hóa Silver, Không gian & Khử trùng Đa nguồn (`DuckDB`)
- **Requirement ID:** `FR-TRN-001`
- **Requirement Name:** Làm sạch UTF-8, Spatial Join 2 cấp và Khử trùng lặp đa nguồn bằng DuckDB
- **Description:** Tầng Silver (`Python + DuckDB`) phải đọc dữ liệu mới từ Bronze Iceberg, chuẩn hóa tiếng Việt UTF-8, kiểm tra tọa độ WGS84, thực hiện Spatial Join gán `administrative_unit_id` (SCD2), khử trùng đa nguồn bằng khoảng cách không gian + fuzzy string matching, và sinh `DestinationAlias` + `DestinationSourceMapping`.
- **Priority:** `Must-Have` | **Scope:** `MVP`
- **Primary Actor:** `Data Engineer / Admin` (`ACT-001`)
- **Preconditions:** Batch Bronze Iceberg và `dim_administrative_unit` sẵn sàng.
- **Trigger:** Airflow DAG `dag_silver_transform_dq` chạy sau bước Bronze.
- **Main Flow:**
  1. Đọc delta từ Bronze Iceberg theo `pipeline_run_id` bằng DuckDB.
  2. Chuẩn hóa tên có dấu/không dấu, phân loại 5 nhóm du lịch chuẩn (`BEACH`, `MOUNTAIN`, `CULTURE`, `FOOD`, `ENTERTAINMENT`), chuẩn hóa `opening_hours` và giá vé VND (nếu có; thiếu giữ `NULL`).
  3. Dùng DuckDB Spatial Join (`ST_Within` / `ST_DWithin`) gán `administrative_unit_id` theo ranh giới 34 tỉnh/xã.
  4. Gom cụm bản ghi trùng đa nguồn (khoảng cách `<= 150m` + độ tương đồng tên `>= 0.82`), chọn bản ghi đầy đủ nhất làm Golden Record, lưu tên phụ vào `silver.destination_aliases` và ánh xạ mọi nguồn đóng góp vào `silver.destination_source_mappings`.
- **Alternative Flow:** Bản ghi thiếu thuộc tính phụ (`opening_hours`, `ticket_price`) vẫn đi qua với `verification_status = UNVERIFIED` và điểm DQ phản ánh đúng độ thiếu.
- **Exception Flow:** Lỗi parse tọa độ ngoài biên giới VN -> chuyển cho bước DQ Gate đưa vào Quarantine.
- **Business Rules:** `BRL-TRN-001`, `BRL-TRN-003`, `BRL-TRN-004`
- **Input:** `bronze.raw_poi_events` + `dim_administrative_unit`.
- **Output:** `silver.destinations`, `silver.destination_aliases`, `silver.destination_source_mappings` trên Iceberg.
- **Postconditions:** Dữ liệu Silver sạch, hợp nhất đa nguồn, tỷ lệ trùng `< 2%`.
- **Acceptance Criteria:** *Given* 2 bản ghi cùng 1 bãi biển từ OSM và Wikidata lệch tên nhẹ và lệch 45m tọa độ, *When* chạy `dag_silver_transform_dq`, *Then* hợp nhất thành 1 Golden Record trong `silver.destinations`, giữ 2 tên ở `destination_aliases` và 2 dòng nguồn ở `destination_source_mappings`.
- **Verification Method:** Pytest + DuckDB spatial deduplication unit/integration tests.

#### `FR-TRN-002` — Data Contracts, Great Expectations DQ Gates & Quarantine
- **Requirement ID:** `FR-TRN-002`
- **Requirement Name:** Kiểm định tự động Data Contracts & Chất lượng dữ liệu (Great Expectations)
- **Description:** Mọi luồng chuyển từ Bronze -> Silver và Silver -> Gold phải đi qua bộ kiểm định **Great Expectations** kiểm tra Schema Compatibility, tọa độ hợp lệ trong lãnh thổ Việt Nam, không null các trường khóa, tính `data_quality_score (0–100)` và cách ly bản ghi vi phạm sang bảng `quarantine.poi_quarantine` trên Iceberg.
- **Priority:** `Must-Have` | **Scope:** `MVP`
- **Primary Actor:** `Data Engineer / Admin` (`ACT-001`)
- **Preconditions:** Expectation Suites và YAML Data Contracts được định nghĩa cho Bronze/Silver/Gold.
- **Trigger:** Tự động chạy trong DAG `dag_silver_transform_dq` trước khi ghi Gold.
- **Main Flow:**
  1. Kiểm tra Schema Contract đầu vào (tên cột, kiểu dữ liệu, trường bắt buộc).
  2. Chạy Great Expectations suite kiểm tra tọa độ (`lat ∈ [8.0, 23.5]`, `lng ∈ [102.0, 110.0]`), `source IS NOT NULL`, `updated_at IS NOT NULL`, độ phủ hợp lệ.
  3. Tính `data_quality_score` (`0..100`) cho từng bản ghi đạt chuẩn.
  4. Tách bản ghi lỗi mức row sang `quarantine.poi_quarantine` kèm `failure_reason`, `pipeline_run_id`, `raw_payload`.
- **Alternative Flow:** Data Steward sửa/duyệt lại bản ghi từ Quarantine và kích hoạt replay ở lần chạy sau.
- **Exception Flow:** Phát hiện **Breaking Schema Change** hoặc tỷ lệ lỗi batch vượt ngưỡng an toàn (ví dụ `> 30%`) -> dừng DAG (`FAILED`), chặn cập nhật Gold và giữ nguyên Gold hiện hành.
- **Business Rules:** `BRL-TRN-002`, `BRL-TRN-003`
- **Input:** Batch dữ liệu Silver candidate + Expectation Suites.
- **Output:** `DataQualityRun` metrics + bản ghi hợp lệ sang Gold + `quarantine.poi_quarantine` Iceberg table.
- **Postconditions:** `0` bản ghi sai tọa độ hoặc thiếu `source` lọt lên Gold.
- **Acceptance Criteria:** *Given* batch gồm 10 POI sạch, 2 POI thiếu tọa độ và 1 file thử nghiệm đổi tên cột bắt buộc (breaking change), *When* chạy DQ Gate, *Then* 2 POI lỗi vào Quarantine, 10 POI sạch đạt score, và file breaking change kích hoạt dừng DAG bảo vệ Gold.
- **Verification Method:** Pytest + Great Expectations validation tests.

#### `FR-TRN-003` — Gold Analytical Data Warehouse (`dbt` Star Schema) & Iceberg Time Travel
- **Requirement ID:** `FR-TRN-003`
- **Requirement Name:** Mô hình hóa Gold Star Schema bằng dbt & Hỗ trợ Iceberg Time Travel
- **Description:** Tầng Gold phải sử dụng **dbt** xây dựng mô hình kho dữ liệu phân tích dạng **Star Schema** lưu trên MinIO Iceberg / DuckDB (`dim_administrative_unit`, `dim_destination`, `dim_data_source`, `dim_date`, `fct_poi_snapshot_daily`, `fct_provincial_coverage`, `fct_data_quality_run`, `fct_search_demand_daily`), kèm dbt schema tests và hỗ trợ truy vấn/khôi phục theo Iceberg Snapshot (Time Travel).
- **Priority:** `Must-Have` | **Scope:** `MVP`
- **Primary Actor:** `Data Analyst` (`ACT-002`), `Data Engineer` (`ACT-001`)
- **Preconditions:** Tầng Silver Iceberg đã vượt qua DQ Gate.
- **Trigger:** Airflow DAG `dag_dbt_gold_marts` chạy tự động sau `dag_silver_transform_dq`.
- **Main Flow:**
  1. `dbt run` cập nhật incremental các bảng `dim_*` và `fct_*` trên tầng Gold.
  2. `dbt test` kiểm tra `unique`, `not_null`, `relationships` (toàn vẹn khóa ngoại Star Schema) và `accepted_values`.
  3. Ghi snapshot metadata vào Iceberg cho phép truy vấn lịch sử tại bất kỳ `snapshot_id` / `timestamp` nào.
- **Alternative Flow:** Rollback/Time Travel Gold về snapshot trước đó nếu phát hiện sai sót nghiệp vụ sau khi phát hành.
- **Exception Flow:** `dbt test` thất bại -> dừng bước publish báo cáo & PostGIS sync, cảnh báo Data Engineer.
- **Business Rules:** `BRL-TRN-001`, `BRL-TRN-005`, `BRL-OBS-001`
- **Input:** `silver.*` Iceberg tables + `bronze.stream_search_telemetry`.
- **Output:** Gold Star Schema tables (`dim_*`, `fct_*`) + dbt test results + Iceberg snapshots.
- **Postconditions:** Kho dữ liệu phân tích nhất quán 100%, truy vấn BI theo 34 tỉnh tức thì.
- **Acceptance Criteria:** *Given* dữ liệu Silver của 5 tỉnh và 20 sự kiện tìm kiếm từ Kafka, *When* chạy `dbt run && dbt test`, *Then* toàn bộ bảng `dim_*`/`fct_*` cập nhật đúng số liệu, `100%` dbt tests pass và truy vấn Iceberg time travel về snapshot cũ hoạt động chính xác.
- **Verification Method:** `dbt test` + Pytest Iceberg snapshot verification.

---

### 4.3. Orchestration, Data Lineage & Observability (`FR-OBS`)

#### `FR-OBS-001` — Điều phối Pipeline & Backfill với Apache Airflow
- **Requirement ID:** `FR-OBS-001`
- **Requirement Name:** Quản lý DAGs, Phụ thuộc, Retry và Backfill/Replay trên Apache Airflow
- **Description:** Toàn bộ luồng DE (`Admin SCD2`, `Bronze Incremental`, `Kafka Micro-batch`, `Silver/DQ`, `Gold dbt Marts`, `PostGIS Serving Sync`) phải được định nghĩa dưới dạng Airflow DAGs có quản lý dependency, retry có backoff, SLA timeout và hỗ trợ trigger backfill theo ngày/tỉnh.
- **Priority:** `Must-Have` | **Scope:** `MVP`
- **Primary Actor:** `Data Engineer / Admin` (`ACT-001`)
- **Preconditions:** Airflow Scheduler/Worker kết nối được tới MinIO, Kafka, DuckDB và PostGIS.
- **Trigger:** Lịch cron cấu hình hoặc kích hoạt thủ công / backfill qua Airflow UI/API.
- **Main Flow:** Scheduler chạy tuần tự DAG theo dependency, ghi nhận trạng thái từng task vào `PipelineRun`.
- **Alternative Flow:** Backfill lại một khoảng ngày lịch sử hoặc chạy lại từ bước Silver mà không cần crawl lại nguồn ngoài.
- **Exception Flow:** Task lỗi quá số lần retry -> đánh dấu `FAILED`, kích hoạt `on_failure_callback` ghi cảnh báo `SystemAlert`.
- **Business Rules:** `BRL-ING-002`, `BRL-TRN-001`
- **Input:** Airflow DAG definitions + tham số run (`execution_date`, `province_code?`).
- **Output:** Trạng thái `PipelineRun`, logs và `SystemAlert` nếu lỗi.
- **Postconditions:** Vận hành pipeline tự động hóa, minh bạch và tái lập được.
- **Acceptance Criteria:** *Given* 1 DAG hoàn chỉnh từ Bronze -> Silver -> Gold, *When* trigger chạy E2E và thử retry một task giả lập lỗi mạng 1 lần, *Then* task tự retry thành công và ghi đủ lịch sử trong `PipelineRun`.
- **Verification Method:** Airflow DAG integrity test (`Pytest`) + E2E DAG run verification.

#### `FR-OBS-002` — Truy vết Data Lineage Đầu-Cuối & Theo dõi Freshness (`STALE`)
- **Requirement ID:** `FR-OBS-002`
- **Requirement Name:** Ghi nhận Data Lineage đa tầng và gắn cờ Freshness SLA (`STALE`)
- **Description:** Hệ thống phải lưu trữ bản ghi lineage (`DataLineageRecord` / OpenLineage-compatible metadata) cho phép truy vết bất kỳ POI nào ở Gold/PostGIS ngược về các bản ghi Silver, Bronze gốc và nguồn đóng góp (`DestinationSourceMapping`), đồng thời tự động gắn cờ `is_stale = true` khi vượt ngưỡng tuổi dữ liệu (`OQ-010`).
- **Priority:** `Must-Have` | **Scope:** `MVP`
- **Primary Actor:** `Data Engineer` (`ACT-001`), `B2B API Consumer` (`ACT-002`)
- **Preconditions:** Pipeline Bronze -> Silver -> Gold đính kèm `pipeline_run_id`, `source_record_id`, `collected_at`.
- **Trigger:** Mỗi lần hoàn tất `dag_dbt_gold_marts` hoặc job kiểm tra freshness định kỳ.
- **Main Flow:** Ghi bảng lineage kết nối `bronze_object_uri` -> `silver_record_id` -> `gold_destination_id`; quét `updated_at` cập nhật cờ `is_stale`.
- **Alternative Flow:** Truy vấn API lineage theo `destination_id` trả cây nguồn gốc đầy đủ.
- **Exception Flow:** Bản ghi thiếu lineage metadata -> từ chối publish lên Gold (`BRL-TRN-001`).
- **Business Rules:** `BRL-TRN-004`, `BRL-OBS-001`
- **Input:** Metadata từ Bronze/Silver/Gold runs + `freshness_sla_days`.
- **Output:** `DataLineageRecord` + cờ `is_stale` trên Gold/PostGIS.
- **Postconditions:** `100%` bản ghi Gold có lineage đầy đủ và trạng thái freshness chính xác.
- **Acceptance Criteria:** *Given* 1 POI Gold hợp nhất từ 2 nguồn với `updated_at` cũ hơn SLA, *When* chạy bước freshness & truy vấn lineage API, *Then* POI mang cờ `is_stale = true` và trả đủ cả 2 `bronze_object_uri` gốc.
- **Verification Method:** Pytest lineage & freshness integration test.

#### `FR-OBS-003` — Báo cáo Độ phủ 34 Tỉnh/Thành & Cảnh báo Volume Anomaly
- **Requirement ID:** `FR-OBS-003`
- **Requirement Name:** Tổng hợp Coverage Scorecard 34 tỉnh và Phát hiện Bất thường Khối lượng
- **Description:** Từ bảng `fct_provincial_coverage` trên Gold (`dbt`), hệ thống phải xuất báo cáo độ phủ cho đủ 34 tỉnh/thành (tổng POI, % có giờ mở cửa, % có giá vé, % `STALE`, `avg_dq_score`) và kiểm tra biến động bất thường (`volume_drop > ngưỡng`) trước khi đồng bộ PostGIS.
- **Priority:** `Must-Have` | **Scope:** `MVP`
- **Primary Actor:** `Data Engineer` (`ACT-001`), `Data Analyst` (`ACT-002`)
- **Preconditions:** `fct_provincial_coverage` đã cập nhật.
- **Trigger:** Kết thúc `dag_dbt_gold_marts`.
- **Main Flow:** Tính toán chỉ số 34 tỉnh; so sánh tổng số POI hợp lệ với snapshot trước; nếu đạt ngưỡng an toàn mới cho phép bước `dag_gold_serving_sync` chạy.
- **Alternative Flow:** Admin xem báo cáo độ phủ theo từng tỉnh hoặc xuất CSV/Parquet.
- **Exception Flow:** Phát hiện sụt giảm `> 20%` số POI của một tỉnh không rõ lý do -> chặn sync PostGIS và phát `SystemAlert (VOLUME_ANOMALY)`.
- **Business Rules:** `BRL-OBS-001`
- **Input:** `fct_provincial_coverage` snapshot hiện tại vs. snapshot liền trước.
- **Output:** Bảng scorecard 34 tỉnh + `SystemAlert` nếu anomaly.
- **Postconditions:** Ngăn chặn sự cố xóa nhầm dữ liệu hàng loạt tràn sang API phục vụ.
- **Acceptance Criteria:** *Given* một lần chạy Silver giả lập làm mất 50% POI của Đà Nẵng, *When* kiểm tra anomaly gate, *Then* pipeline phát hiện `VOLUME_ANOMALY`, chặn sync đè sang PostGIS và bảo toàn dữ liệu cũ.
- **Verification Method:** Pytest anomaly gate test.

---

### 4.4. Gold Data API Serving & Thin AI Consumer (`FR-API`)

#### `FR-API-001` — Đồng bộ Nguyên tử Gold Iceberg sang PostgreSQL/PostGIS
- **Requirement ID:** `FR-API-001`
- **Requirement Name:** Atomic Upsert Gold Data sang PostgreSQL/PostGIS & Cache Invalidation
- **Description:** DAG `dag_gold_serving_sync` phải đồng bộ nguyên tử các bảng phục vụ (`destinations`, `destination_aliases`, `destination_source_mappings`, `administrative_units`) từ Gold Iceberg sang PostgreSQL/PostGIS có chỉ mục GiST + trigram/FTS và vô hiệu hóa cache Redis liên quan.
- **Priority:** `Must-Have` | **Scope:** `MVP`
- **Primary Actor:** `Data Engineer` (`ACT-001`)
- **Preconditions:** `dbt test` và Anomaly Gate ở Gold đã PASS.
- **Trigger:** Hoàn tất `FR-OBS-003`.
- **Main Flow:** Nạp bảng staging trong PostgreSQL -> thực thi `MERGE/UPSERT` nguyên tử trong 1 transaction -> cập nhật `location GEOGRAPHY(Point, 4326)` -> xóa cache keys liên quan trên Redis.
- **Alternative Flow:** Chỉ đồng bộ delta các bản ghi thay đổi theo `pipeline_run_id`.
- **Exception Flow:** Lỗi DB giữa chừng -> rollback 100%, giữ nguyên trạng thái PostGIS cũ.
- **Business Rules:** `BRL-API-001`
- **Input:** `gold.dim_destination`, `gold.dim_administrative_unit`, aliases & source mappings.
- **Output:** Dữ liệu mới nhất trên PostgreSQL/PostGIS sẵn sàng truy vấn P95 `< 300 ms`.
- **Postconditions:** Zero-downtime serving sync.
- **Acceptance Criteria:** *Given* 500 POI mới/cập nhật ở Gold Iceberg và 1 lỗi giả lập ở cuối transaction, *When* sync chạy, *Then* lần lỗi rollback toàn bộ không nửa vời; lần hợp lệ upsert đủ 500 POI và xóa cache Redis.
- **Verification Method:** Pytest + PostGIS/Redis integration test.

#### `FR-API-002` — Gold Data REST API (Spatial Search, Alias Resolution & Provenance)
- **Requirement ID:** `FR-API-002`
- **Requirement Name:** Cung cấp REST API truy vấn điểm đến toàn quốc, không gian PostGIS & Lineage metadata
- **Description:** Dịch vụ `FastAPI` phải cung cấp các endpoint công khai/B2B để tìm kiếm POI toàn quốc (theo từ khóa có/không dấu, tên tỉnh mới hoặc tên tỉnh/huyện cũ, 5 loại hình), truy vấn bán kính/bounding box (`ST_DWithin`/`ST_Intersects`), xem chi tiết kèm `source`/`updated_at`/`data_quality_score`/`is_stale`/`verification_status`, và xem lịch sử lineage + báo cáo độ phủ 34 tỉnh.
- **Priority:** `Must-Have` | **Scope:** `MVP`
- **Primary Actor:** `B2B API Consumer` (`ACT-002`), `Demo End-User` (`ACT-003`)
- **Preconditions:** PostgreSQL/PostGIS đã có dữ liệu Gold và GiST/trigram index.
- **Trigger:** Request HTTPS `GET /api/v1/destinations...`, `GET /api/v1/analytics/coverage`, `GET /api/v1/destinations/{id}/lineage`.
- **Main Flow:** Kiểm tra xác thực/rate-limit -> kiểm tra cache Redis -> truy vấn PostGIS -> trả JSON chuẩn kèm provenance minh bạch (`NULL` + `UNVERIFIED` cho thuộc tính thiếu) -> phát `search_telemetry_events` bất đồng bộ sang Kafka (đã loại PII).
- **Alternative Flow:** Tìm theo tên tỉnh cũ (ví dụ "Quảng Nam" hoặc tên huyện cũ) tự động resolve qua `administrative_unit_aliases`.
- **Exception Flow:** Tham số tọa độ/bán kính sai -> trả `400 Bad Request` theo RFC 7807.
- **Business Rules:** `BRL-TRN-003`, `BRL-TRN-005`, `BRL-API-002`
- **Input:** Query params (`q`, `admin_unit`, `category`, `lat`, `lng`, `radius_km`, `bbox`, `min_dq_score`).
- **Output:** Paginated JSON DTO kèm provenance, DQ score và metadata hành chính.
- **Postconditions:** API trả kết quả chính xác, minh bạch nguồn và đẩy telemetry vào Kafka.
- **Acceptance Criteria:** *Given* từ khóa "Hội An" hoặc tên tỉnh cũ và truy vấn bán kính `5km`, *When* gọi Gold Data API, *Then* resolve đúng đơn vị hành chính mới sau sáp nhập, trả POI theo khoảng cách tăng dần trong `< 300 ms` (P95) và phát 1 event không chứa PII sang Kafka.
- **Verification Method:** Pytest FastAPI + PostGIS + Redis integration test.

#### `FR-API-003` — B2B API Key, Auth Cơ bản & Thu nhận Feedback Event sang Kafka
- **Requirement ID:** `FR-API-003`
- **Requirement Name:** Quản lý xác thực cơ bản (JWT / B2B API Key) & Endpoint gửi POI Feedback vào Kafka
- **Description:** FastAPI phải hỗ trợ đăng ký/đăng nhập cơ bản (Email/Password -> JWT lưu phiên Redis) cho Demo User/Admin, cấp phát và kiểm tra `X-API-Key` kèm rate-limit cho `B2B API Consumer`, và cung cấp endpoint `POST /api/v1/destinations/{id}/feedback` đẩy sự kiện sai sót vào Kafka `poi_feedback_events`.
- **Priority:** `Must-Have` | **Scope:** `MVP`
- **Primary Actor:** `B2B API Consumer` (`ACT-002`), `Demo End-User` (`ACT-003`), `Data Engineer / Admin` (`ACT-001`)
- **Preconditions:** Redis và Kafka đang hoạt động.
- **Trigger:** Đăng nhập, gọi B2B endpoint bằng API Key, hoặc gửi feedback sai giờ mở cửa/đóng cửa.
- **Main Flow:** Validate JWT/API Key trên Redis -> kiểm tra quota/rate-limit -> thực thi endpoint hoặc redact PII rồi gửi feedback event lên Kafka.
- **Alternative Flow:** Admin thu hồi `X-API-Key` tức thì trên DB + Redis.
- **Exception Flow:** Key sai/thu hồi -> `401/403`; vượt rate limit -> `429 Too Many Requests`.
- **Business Rules:** `BRL-ING-003`, `BRL-API-002`
- **Input:** Credentials / `X-API-Key` / Feedback payload (`destination_id`, `issue_type`, `note`).
- **Output:** Token/Key hợp lệ hoặc `202 Accepted` khi event vào Kafka.
- **Postconditions:** Bảo mật truy cập B2B và khép kín vòng phản hồi dữ liệu từ người dùng về Lakehouse.
- **Acceptance Criteria:** *Given* `X-API-Key` hợp lệ có rate-limit `10 req/min`, *When* gọi lần thứ 11 hoặc gửi feedback POI, *Then* lần 11 trả `429` và feedback trả `202` xuất hiện trên topic `poi_feedback_events`.
- **Verification Method:** Pytest RBAC, rate-limit & Kafka producer test.

#### `FR-API-004` — Thin AI Travel Planner & Routing Demo (`7 Tools` + `Valhalla` + `ShareLink` cơ bản)
- **Requirement ID:** `FR-API-004`
- **Requirement Name:** Trình lập lịch trình AI mỏng tiêu thụ Gold Data API & Valhalla Routing
- **Description:** Cung cấp một lớp tiêu thụ AI mỏng trên `FastAPI` (`Gemini 2.5 Flash` / `GPT-4o-mini`; `Ollama` chỉ cho local/CI) cho phép người dùng nhập yêu cầu tiếng Việt/Anh, gọi 7 tool xác thực lấy dữ liệu trực tiếp từ Gold PostGIS và định tuyến `Valhalla` (`CAR`, `MOTORCYCLE`, `WALKING`), kiểm tra xung đột giờ mở cửa/quá dày, lưu tối đa 2 bản nháp demo và tạo `ShareLink` read-only cơ bản (không có tài chính nhóm).
- **Priority:** `Should-Have` | **Scope:** `MVP (Thin Consumer)`
- **Primary Actor:** `Demo End-User / Travel Advisor` (`ACT-003`)
- **Preconditions:** Gold PostGIS có dữ liệu và `Valhalla` routing engine sẵn sàng; biến môi trường đặt trần chi phí LLM.
- **Trigger:** Người dùng gửi prompt lập lịch trình hoặc mở `ShareLink` demo.
- **Main Flow:**
  1. Redact PII khỏi prompt và ngữ cảnh.
  2. AI Orchestrator gọi chuỗi tool (`search_destinations`, `get_place_details`, `get_route`, `check_opening_hours`, `build_itinerary`, `validate_itinerary`, `estimate_reference_cost`) tối đa `8` vòng lặp.
  3. Hậu kiểm mọi `destination_id` tồn tại trong Gold DB và gắn `source`/`updated_at`/`verification_status`.
  4. Lưu tối đa 2 bản nháp demo hoặc cho phép xem qua `ShareLink` read-only (`128-bit` token hash, có hạn dùng).
- **Alternative Flow:** Nếu External LLM hoặc Valhalla gián đoạn, trả cảnh báo có cấu trúc (`ROUTING_UNAVAILABLE` / `AI_UNAVAILABLE`) mà không crash API Gold Data.
- **Exception Flow:** Vượt quá 8 tool loops hoặc vượt trần chi phí LLM -> ngắt an toàn và ghi `LlmUsageMetric`.
- **Business Rules:** `BRL-API-002`, `BRL-DEMO-001`
- **Input:** Prompt tự nhiên + phương tiện di chuyển + ngày đi.
- **Output:** Lịch trình đề xuất `PROPOSED` có kiểm chứng khả thi + `LlmUsageMetric`.
- **Postconditions:** Chứng minh dữ liệu từ Lakehouse Gold ngăn chặn 100% AI hallucination.
- **Acceptance Criteria:** *Given* prompt lập lịch trình 2 ngày tại 1 tỉnh có dữ liệu Gold, *When* chạy AI Planner, *Then* 100% địa điểm trong kết quả tồn tại ở Gold DB kèm `source`/`updated_at`, khoảng cách do `Valhalla` tính, và có `LlmUsageMetric` không chứa PII.
- **Verification Method:** Pytest mocked & evaluation suite + adversarial hallucination test.

---

### 4.5. Thin Web Portal (`FR-UI`)

#### `FR-UI-001` — Data Observability & 34-Province Coverage Dashboard (`Next.js`)
- **Requirement ID:** `FR-UI-001`
- **Requirement Name:** Giao diện giám sát Pipeline, Độ phủ 34 Tỉnh, Data Quality & Quarantine
- **Description:** Giao diện Web (`Next.js`) cung cấp trang Data Portal hiển thị bản đồ/bảng độ phủ POI của đủ 34 tỉnh/thành Việt Nam (`fct_provincial_coverage`), biểu đồ xu hướng tìm kiếm (`fct_search_demand_daily`), lịch sử chạy Airflow/DQ (`PipelineRun`, `DataQualityRun`), cây Data Lineage của từng POI, và hàng đợi Quarantine/Feedback cho Data Engineer duyệt.
- **Priority:** `Must-Have` | **Scope:** `MVP (Thin UI)`
- **Primary Actor:** `Data Engineer / Admin` (`ACT-001`), `Data Analyst` (`ACT-002`)
- **Preconditions:** FastAPI Gold Data & Observability APIs hoạt động.
- **Trigger:** Truy cập phân hệ `/data-portal` trên Web App.
- **Main Flow:** Gọi API lấy scorecard 34 tỉnh, drill-down từng tỉnh xem thiếu thuộc tính, kiểm tra tỷ lệ `STALE` và xem chi tiết bản ghi Quarantine/Feedback.
- **Alternative Flow:** Lọc theo nguồn dữ liệu (`OSM`, `Wikidata`, `Tourism Portal`).
- **Exception Flow:** API lỗi -> hiển thị thông báo rõ ràng kèm nút tải lại.
- **Business Rules:** `BRL-OBS-001`, `BRL-TRN-004`
- **Input:** Tương tác lọc tỉnh/nguồn/thời gian trên UI.
- **Output:** Biểu đồ độ phủ, bảng lineage và danh sách Quarantine trực quan.
- **Postconditions:** Minh bạch toàn bộ chất lượng và nguồn gốc dữ liệu nền tảng.
- **Acceptance Criteria:** *Given* Gold Marts đã có dữ liệu 34 tỉnh, *When* mở `/data-portal`, *Then* hiển thị đủ bảng xếp hạng 34 tỉnh, tỷ lệ thiếu giờ mở cửa/giá vé và xem được lineage ngược về Bronze của bất kỳ POI nào.
- **Verification Method:** Frontend E2E smoke test.

#### `FR-UI-002` — Thin Discovery Map, AI Travel Demo & Feedback Form (`Next.js`)
- **Requirement ID:** `FR-UI-002`
- **Requirement Name:** Giao diện Bản đồ Khám phá Gold POI, AI Planner Demo & Gửi Feedback
- **Description:** Giao diện người dùng cuối mỏng tích hợp `MapLibre GL JS` cho phép tìm kiếm điểm đến (cả tên mới và tên cũ), xem chi tiết kèm badge `source`/`data_quality_score`/`UNVERIFIED`, gửi báo cáo sai sót POI (đẩy vào Kafka) và trải nghiệm khung chat AI Travel Planner demo hiển thị tuyến đường trên bản đồ.
- **Priority:** `Should-Have` | **Scope:** `MVP (Thin UI)`
- **Primary Actor:** `Demo End-User / Travel Advisor` (`ACT-003`)
- **Preconditions:** Gold Data API và AI Demo API hoạt động.
- **Trigger:** Người dùng tìm kiếm điểm đến hoặc mở khung AI Planner Demo.
- **Main Flow:** Tìm kiếm -> xem marker MapLibre -> mở chi tiết nguồn & điểm chất lượng -> gửi feedback hoặc tạo lịch trình demo -> chia sẻ `ShareLink` read-only.
- **Alternative Flow:** Chỉnh sửa thủ công thứ tự điểm dừng nếu AI đang bảo trì.
- **Exception Flow:** Dữ liệu thiếu giá vé/giờ mở cửa -> hiển thị nhãn *"Chưa có dữ liệu xác minh"* rõ ràng.
- **Business Rules:** `BRL-TRN-003`, `BRL-DEMO-001`
- **Input:** Từ khóa tìm kiếm / Feedback / Prompt AI demo.
- **Output:** Bản đồ tương tác, thẻ POI minh bạch nguồn và lịch trình mẫu.
- **Postconditions:** Chứng minh luồng E2E từ Lakehouse Gold tới trải nghiệm người dùng.
- **Acceptance Criteria:** *Given* người dùng tìm kiếm theo tên tỉnh cũ và gửi 1 báo cáo sai giờ mở cửa, *When* thao tác trên UI, *Then* bản đồ zoom đúng địa phương mới, hiển thị `source`/`data_quality_score` và thông báo feedback đã ghi nhận (`202` vào Kafka).
- **Verification Method:** Frontend E2E smoke test.

---

## 5. Data Requirements & Lakehouse Architecture

### 5.1 Lakehouse Storage Layout (`MinIO S3` + `Apache Iceberg`)
- **Bucket `tripmind-lakehouse`:**
  - `iceberg/bronze/raw_poi_events` (Partition: `source_name`, `province_code`, `days(collected_at)`)
  - `iceberg/bronze/stream_poi_feedback` (Partition: `days(event_time)`)
  - `iceberg/bronze/stream_search_telemetry` (Partition: `days(event_time)`)
  - `iceberg/silver/destinations` (Partition: `province_code`)
  - `iceberg/silver/destination_aliases` & `iceberg/silver/destination_source_mappings`
  - `iceberg/quarantine/poi_quarantine` (Partition: `source_name`, `days(failed_at)`)
  - `iceberg/gold/dim_*` & `iceberg/gold/fct_*` (dbt Star Schema Marts + Iceberg Time Travel snapshots)

### 5.2 Logical Data Model — Domain 1: Lakehouse Metadata, Geospatial & Lineage

```mermaid
erDiagram
    DATA_SOURCE ||--o{ INGESTION_WATERMARK : tracks
    DATA_SOURCE ||--o{ PIPELINE_RUN : triggers
    DATA_SOURCE ||--o{ DESTINATION_SOURCE_MAPPING : contributes
    PIPELINE_RUN ||--o{ DATA_QUALITY_RUN : validates
    PIPELINE_RUN ||--o{ DATA_LINEAGE_RECORD : records
    PIPELINE_RUN ||--o{ QUARANTINE_RECORD : isolates
    ADMINISTRATIVE_UNIT ||--o{ ADMINISTRATIVE_UNIT : parent_of
    ADMINISTRATIVE_UNIT ||--o{ ADMINISTRATIVE_UNIT_ALIAS : has_alias
    ADMINISTRATIVE_UNIT ||--o{ DESTINATION : locates
    DESTINATION ||--o{ DESTINATION_ALIAS : has_alias
    DESTINATION ||--o{ DESTINATION_SOURCE_MAPPING : traced_to
    DESTINATION ||--o{ DATA_LINEAGE_RECORD : lineage_of
```

### 5.3 Logical Data Model — Domain 2: Gold Star Schema (`dbt`) & Thin Consumer

```mermaid
erDiagram
    DIM_ADMINISTRATIVE_UNIT ||--o{ FCT_POI_SNAPSHOT_DAILY : aggregates_by
    DIM_ADMINISTRATIVE_UNIT ||--o{ FCT_PROVINCIAL_COVERAGE : measures
    DIM_ADMINISTRATIVE_UNIT ||--o{ FCT_SEARCH_DEMAND_DAILY : searches_in
    DIM_DESTINATION ||--o{ FCT_POI_SNAPSHOT_DAILY : tracks
    DIM_DATA_SOURCE ||--o{ FCT_POI_SNAPSHOT_DAILY : supplies
    DIM_DATE ||--o{ FCT_POI_SNAPSHOT_DAILY : on_date
    DIM_DATE ||--o{ FCT_PROVINCIAL_COVERAGE : on_date
    DIM_DATE ||--o{ FCT_DATA_QUALITY_RUN : on_date
    DIM_DATE ||--o{ FCT_SEARCH_DEMAND_DAILY : on_date

    USER ||--o{ DEMO_TRIP : creates
    DEMO_TRIP ||--o{ DEMO_ITINERARY_DRAFT : has
    DEMO_TRIP ||--o{ DEMO_SHARE_LINK : shares
    DEMO_TRIP ||--o{ AGENT_CONVERSATION : discusses
    API_CLIENT ||--o{ AUDIT_LOG : logged_in
    USER ||--o{ LLM_USAGE_METRIC : consumes
```

### 5.4 Core Star Schema & Operational Entities Summary
- **Gold Star Schema (`dbt`):**
  - `dim_administrative_unit` *(SCD Type 2)*: `admin_unit_sk`, `admin_unit_id`, `unit_code`, `name`, `level_type` (`PROVINCE_CITY`/`COMMUNE_WARD_SPECIAL`), `parent_code`, `version`, `effective_from`, `effective_to`, `is_current`, `legal_reference`.
  - `dim_destination`: `destination_sk`, `destination_id`, `canonical_name`, `category`, `latitude`, `longitude`, `admin_unit_sk`, `opening_hours_json`, `ticket_price_vnd`, `verification_status`, `data_quality_score`, `primary_source`, `is_stale`, `updated_at`.
  - `dim_data_source`: `source_sk`, `source_name`, `license_type`, `tos_approved`.
  - `dim_date`: `date_key`, `full_date`, `year`, `month`, `quarter`, `day_of_week`.
  - `fct_poi_snapshot_daily`: `date_key`, `destination_sk`, `admin_unit_sk`, `source_sk`, `dq_score`, `has_opening_hours`, `has_ticket_price`, `is_stale`.
  - `fct_provincial_coverage`: `date_key`, `province_unit_sk`, `total_pois`, `pct_has_hours`, `pct_has_price`, `pct_stale`, `avg_dq_score`, `quarantine_count`.
  - `fct_data_quality_run`: `run_id`, `date_key`, `layer`, `records_in`, `records_passed`, `records_quarantined`, `schema_drift_detected`.
  - `fct_search_demand_daily`: `date_key`, `admin_unit_sk`, `category`, `search_count`, `zero_result_count` *(tổng hợp từ Kafka `search_telemetry_events`)*.
- **Operational PostGIS & Thin Consumer Tables:** `destinations` (`GEOGRAPHY(Point, 4326)` + GiST index + trigram), `destination_aliases`, `destination_source_mappings`, `administrative_units`, `administrative_unit_aliases`, `api_clients` (`key_hash`, `tier`, `rate_limit`), `users`, `demo_trips`, `demo_itinerary_drafts` (max 2/trip), `demo_share_links` (128-bit `token_hash`), `agent_conversations`, `llm_usage_metrics`, `audit_logs`.

---

## 6. Non-Functional Requirements (`NFR-*`)

| NFR ID | Category | Requirement Statement | Target Measurement | Verification Method | Priority |
|---|---|---|---|---|---|
| `NFR-DE-001` | Pipeline Idempotency | Mọi Airflow DAG (`Bronze -> Silver -> Gold -> PostGIS`) phải idempotent khi chạy lại hoặc backfill cùng tham số ngày/tỉnh. | `0` bản ghi trùng khi replay 2 lần liên tiếp | Pytest replay test trên MinIO Iceberg + PostGIS | `Must-Have` |
| `NFR-DE-002` | Data Quality & Contracts | Great Expectations & dbt tests phải chặn 100% breaking schema change và bản ghi sai tọa độ VN trước khi chạm Gold. | `100%` lỗi schema/tọa độ bị chặn sang Quarantine | Pytest fault-injection schema drift test | `Must-Have` |
| `NFR-DE-003` | Streaming Throughput | Kafka consumer xử lý micro-batch sự kiện `poi_feedback_events` & `search_telemetry_events` và cô lập message hỏng sang DLQ. | Độ trễ ingest Bronze `< 10 s`; `0` message drop | Kafka Testcontainers integration test | `Must-Have` |
| `NFR-DE-004` | Lineage & Freshness | `100%` bản ghi Gold truy vết ngược được về Bronze (`DataLineageRecord`) và cập nhật cờ `is_stale` theo SLA (`OQ-010`). | `100%` lineage completeness | DuckDB/PostGIS lineage verification test | `Must-Have` |
| `NFR-PERF-001` | Serving Performance | Gold Data REST API (`FastAPI` + PostGIS GiST/trigram + Redis) đáp ứng tìm kiếm không gian toàn quốc 34 tỉnh với độ trễ thấp. | CRUD/Search P95 `< 300 ms`; Spatial BBox/Radius P95 `< 500 ms` | `k6` load test trên dữ liệu mô phỏng toàn quốc | `Must-Have` |
| `NFR-PERF-002` | AI Demo Latency | Thin AI Travel Demo hoàn thành chuỗi tool-calling trong ngưỡng an toàn, không làm ảnh hưởng Gold Data API khi AI/LLM chậm. | AI E2E P95 `< 25 s`; hard timeout `60 s`; max `8` tool loops | Pytest latency & fault-isolation test | `Should-Have` |
| `NFR-SEC-001` | Security & PII | API Key B2B lưu dạng hash; PII (`email`, `api_key`, `ip_raw`) bị redact trước khi đẩy vào Kafka, application logs và External LLM (`Nghị định 13/2023/NĐ-CP`). | `0` rò rỉ PII; `100%` key thu hồi bị chặn `401/403` | Log/Kafka payload audit & RBAC security tests | `Must-Have` |
| `NFR-AI-001` | AI Grounding | Thin AI Travel Demo chỉ dùng `destination_id` từ Gold DB và khoảng cách/thời gian từ `Valhalla`. | `0%` hallucination trên bộ test kiểm định | Automated Pytest tool-trace verification | `Must-Have` |
| `NFR-AVAIL-001` | Graceful Degradation | Khi External LLM hoặc Valhalla gián đoạn, Data Pipeline (`Airflow/Kafka/Iceberg`) và Gold Data API vẫn hoạt động bình thường `100%`. | `0` lỗi 500 trên Gold Data API khi tắt AI Service | Fault-injection test tắt AI/Valhalla | `Must-Have` |

---

## 7. Use Cases (`UC-001`..`UC-010`)

| UC ID | Use Case Name | Primary Actor | Summary |
|---|---|---|---|
| `UC-001` | Quản lý & cập nhật Địa giới hành chính SCD Type 2 (`34` tỉnh) | Data Engineer (`ACT-001`) | Kích hoạt `dag_admin_units_sync` nạp dữ liệu GSO/GADM, đóng phiên bản cũ, cập nhật alias 63 tỉnh/huyện cũ. |
| `UC-002` | Thu thập đa nguồn tăng cường theo Watermark vào Bronze Iceberg | Data Engineer (`ACT-001`) | Chạy `dag_bronze_ingestion_incremental` kiểm tra `tos_approved`, đọc `watermark`, ghi Bronze Iceberg và cập nhật watermark. |
| `UC-003` | Xử lý Sự kiện Feedback & Telemetry thời gian thực qua Kafka | Demo User / System (`ACT-003`) | Gửi feedback POI/tìm kiếm -> FastAPI redact PII -> Kafka topic -> micro-batch vào Bronze hoặc lỗi sang `dlq_events`. |
| `UC-004` | Chuẩn hóa Silver, Khử trùng không gian & DQ Gate (`Great Expectations`) | Data Engineer (`ACT-001`) | DuckDB làm sạch UTF-8/WGS84, spatial dedup, chấm DQ Score; Great Expectations chặn breaking schema/tọa độ lỗi sang Quarantine. |
| `UC-005` | Xây dựng Gold Star Schema (`dbt`) & Time Travel Replay | Data Analyst / DE (`ACT-001`, `ACT-002`) | Chạy `dbt run && dbt test` cập nhật `dim_*`/`fct_*`, xuất coverage 34 tỉnh và kiểm tra snapshot Iceberg. |
| `UC-006` | Kiểm tra Anomaly Gate & Đồng bộ nguyên tử Gold -> PostGIS | Data Engineer (`ACT-001`) | Kiểm tra sụt giảm khối lượng tỉnh; nếu đạt mới upsert nguyên tử sang PostGIS và xóa cache Redis. |
| `UC-007` | Giám sát Lineage, Freshness & Duyệt Quarantine trên Data Portal | Data Engineer (`ACT-001`) | Mở `/data-portal` xem scorecard 34 tỉnh, truy vết lineage về Bronze và xử lý bản ghi Quarantine/Feedback. |
| `UC-008` | Tiêu thụ Gold Data API & Analytical Marts (B2B Consumer) | B2B API Consumer (`ACT-002`) | Dùng `X-API-Key` truy vấn POI không gian, alias tên cũ, lineage và báo cáo độ phủ tỉnh. |
| `UC-009` | Khám phá Bản đồ POI toàn quốc & Gửi Feedback sai sót | Demo End-User (`ACT-003`) | Tìm điểm đến trên MapLibre GL JS, xem `source`/`data_quality_score`/`UNVERIFIED`, gửi báo cáo sai sót vào Kafka. |
| `UC-010` | Chạy Thin AI Travel Planner Demo & Chia sẻ `ShareLink` read-only | Demo End-User (`ACT-003`) | Nhập yêu cầu ngôn ngữ tự nhiên -> AI gọi 7 tool lấy Gold POI + Valhalla -> tạo nháp demo & `ShareLink` read-only. |

---

## 8. System Constraints and Risks (`RSK-001`..`RSK-012`)

| Risk ID | Category | Mô tả rủi ro | Biện pháp kiểm soát trong SRS |
|---|---|---|---|
| `RSK-001` | Data Source Completeness | Nguồn mở (OSM/Wikidata) thiếu giờ mở cửa, giá vé ở nhiều tỉnh. | Gắn `NULL` + `UNVERIFIED`, chấm DQ Score minh bạch, kết hợp Kafka feedback + Golden Seed dataset trọng điểm. |
| `RSK-002` | Breaking Schema Drift | Nguồn ngoài đổi schema đột ngột làm hỏng pipeline. | Great Expectations Schema Contract gate ở biên Bronze/Silver chặn breaking change và giữ nguyên Gold cũ (`BRL-TRN-002`). |
| `RSK-003` | Data Duplication | Trùng POI giữa OSM, Wikidata và cổng du lịch. | DuckDB spatial + fuzzy string deduplication, giữ `DestinationAlias` & `DestinationSourceMapping` (`FR-TRN-001`). |
| `RSK-004` | Licensing / ToS | Vi phạm bản quyền dữ liệu thương mại. | Bắt buộc kiểm duyệt `tos_approved = true` & `license_type` trước ingestion (`BRL-ING-001`). |
| `RSK-005` | Admin Boundary Drift | Thay đổi địa giới hành chính làm gãy bộ lọc. | SCD Type 2 `dim_administrative_unit` + `AdministrativeUnitAlias` (`FR-ING-001`, NQ `202/2025/QH15`). |
| `RSK-006` | Streaming Poison Pill | Message hỏng schema làm treo Kafka consumer. | Validate schema & đẩy sang `dlq_events` sau tối đa 3 lần retry (`FR-ING-003`). |
| `RSK-007` | Volume Drop Anomaly | Lỗi extract trả về 0 dòng làm xóa nhầm dữ liệu Gold/PostGIS. | Anomaly gate chặn atomic sync sang PostGIS nếu `volume_drop` vượt ngưỡng (`FR-OBS-003`). |
| `RSK-008` | Local Infra Overhead | Cụm Docker (Airflow + Kafka + MinIO + PostGIS + Valhalla) nặng RAM. | Tối ưu cấu hình Docker Compose profile (Kafka KRaft single-broker, Airflow LocalExecutor, MinIO single-node cho dev/demo). |
| `RSK-009` | PII Leakage | Lộ PII vào Kafka telemetry hoặc External LLM. | PII redaction bắt buộc tại FastAPI trước khi produce Kafka hoặc gọi LLM (`BRL-API-002`). |
| `RSK-010` | AI Hallucination | AI Demo tự bịa địa điểm hoặc khoảng cách. | Hậu kiểm 100% `destination_id` với Gold DB + bắt buộc định tuyến qua `Valhalla` (`FR-API-004`). |
| `RSK-011` | LLM Cost Spike | Lặp tool gọi LLM liên tục tăng chi phí. | Giới hạn `8` vòng lặp, cache kết quả, đặt trần ngân sách ngày/tháng qua env (`BRL-DEMO-001`). |
| `RSK-012` | Scope Creep | Kéo nghiệp vụ app nặng (`M6/M7/M8`, OTA booking) quay lại làm loãng trọng tâm DE. | Khóa chặt ranh giới MVP DE-First (`Mục 1.2`) và đẩy `M6/M7/M8`/OTA sang Downstream Future Scope. |

---

## 9. Acceptance Tests & Verification (`TC-DE-*`, `TC-NAT-*`)

| Test ID | Kịch bản kiểm thử trọng yếu | Kết quả mong đợi (Pass Criteria) |
|---|---|---|
| `TC-DE-001` | **Incremental Watermark & Replay Idempotency:** Chạy `dag_bronze_ingestion_incremental` 2 lần với 100 POI ban đầu + 5 POI thay đổi, rồi replay lại batch ngày cũ. | Lần 2 chỉ nạp 5 bản ghi mới; replay không sinh bản ghi trùng trong Iceberg Silver/Gold. |
| `TC-DE-002` | **Kafka Event & DLQ Isolation:** Gửi 10 `poi_feedback_events` hợp lệ + 2 payload hỏng schema vào Kafka. | 10 bản ghi vào `bronze.stream_poi_feedback`; 2 bản ghi vào `dlq_events`; consumer không crash. |
| `TC-DE-003` | **Spatial Deduplication & Multi-Source Lineage:** Nạp 1 POI trùng từ OSM & Wikidata lệch 45m và khác tên nhẹ. | Hợp nhất thành 1 Golden Record; đủ 2 tên ở `DestinationAlias` và đủ 2 nguồn ở `DestinationSourceMapping`. |
| `TC-DE-004` | **Great Expectations Breaking Schema & Quarantine Gate:** Đưa 2 POI tọa độ lỗi + 1 file đổi kiểu cột bắt buộc. | 2 POI lỗi vào `quarantine.poi_quarantine`; file breaking change dừng DAG và Gold PostGIS cũ giữ nguyên `100%`. |
| `TC-DE-005` | **dbt Star Schema & Iceberg Time Travel:** Chạy `dbt run && dbt test` cho Gold Marts, sau đó truy vấn snapshot trước đó. | `100%` dbt tests pass; truy vấn Time Travel trả đúng dữ liệu snapshot cũ. |
| `TC-DE-006` | **Volume Anomaly Protection:** Giả lập batch mới làm hụt 50% số POI của một tỉnh. | Anomaly Gate phát hiện `VOLUME_ANOMALY`, chặn `dag_gold_serving_sync` ghi đè PostGIS. |
| `TC-DE-007` | **B2B API Key, Rate Limit & PII Redaction:** Gọi B2B API vượt rate-limit và kiểm tra message Kafka/LLM prompt. | Trả `429`; `0` PII (`email`, `api_key`) xuất hiện trong Kafka payload hoặc LLM log. |
| `TC-DE-008` | **AI Demo Anti-Hallucination & Graceful Degradation:** Tắt AI Service/Valhalla rồi gọi Gold Data API; sau đó bật lại chạy AI Planner. | Khi tắt AI, Gold Data API vẫn chạy `200 OK`; khi bật lại, AI Planner `0%` bịa địa điểm. |
| `TC-NAT-001`..`003` | **National-Scale 34 Provinces & SCD Type 2:** Nạp dữ liệu 5+ tỉnh Bắc–Trung–Nam, giả lập bản cập nhật hành chính v2, tìm theo tên 63 tỉnh cũ và bán kính `5km` PostGIS. | Resolve đúng tên cũ -> đơn vị mới; SCD Type 2 giữ đủ 2 phiên bản; truy vấn không gian P95 `< 500 ms`. |

---

## 10. Requirement Traceability Matrix (`100%` Coverage)

| Business Goal | Business Rules | Functional Requirement | Use Case | Acceptance / Verification | Scope |
|---|---|---|---|---|---|
| `BG-003` | `BRL-TRN-005` | `FR-ING-001` | `UC-001` | `FR-ING-001` AC, `TC-NAT-001..003` | MVP (Core DE) |
| `BG-001`, `BG-004` | `BRL-ING-001`, `002`, `BRL-TRN-001` | `FR-ING-002` | `UC-002` | `FR-ING-002` AC, `TC-DE-001` | MVP (Core DE) |
| `BG-004` | `BRL-ING-003`, `BRL-API-002` | `FR-ING-003` | `UC-003` | `FR-ING-003` AC, `TC-DE-002` | MVP (Core DE) |
| `BG-001`, `BG-002` | `BRL-TRN-001`, `003`, `004` | `FR-TRN-001` | `UC-004` | `FR-TRN-001` AC, `TC-DE-003` | MVP (Core DE) |
| `BG-002` | `BRL-TRN-002`, `003` | `FR-TRN-002` | `UC-004` | `FR-TRN-002` AC, `TC-DE-004` | MVP (Core DE) |
| `BG-001`, `BG-003`, `BG-005` | `BRL-TRN-001`, `005`, `BRL-OBS-001` | `FR-TRN-003` | `UC-005` | `FR-TRN-003` AC, `TC-DE-005` | MVP (Core DE) |
| `BG-001`, `BG-004` | `BRL-ING-002`, `BRL-TRN-001` | `FR-OBS-001` | `UC-001..006` | `FR-OBS-001` AC (Airflow E2E) | MVP (Core DE) |
| `BG-001`, `BG-005` | `BRL-TRN-004`, `BRL-OBS-001` | `FR-OBS-002` | `UC-007` | `FR-OBS-002` AC (Lineage/Freshness) | MVP (Core DE) |
| `BG-002`, `BG-005` | `BRL-OBS-001` | `FR-OBS-003` | `UC-006`, `UC-007` | `FR-OBS-003` AC, `TC-DE-006` | MVP (Core DE) |
| `BG-006` | `BRL-API-001` | `FR-API-001` | `UC-006` | `FR-API-001` AC (PostGIS/Redis) | MVP (Serving) |
| `BG-003`, `BG-006`, `BG-007` | `BRL-TRN-003`, `005`, `BRL-API-002` | `FR-API-002` | `UC-008`, `UC-009` | `FR-API-002` AC, `TC-NAT-001..003` | MVP (Serving) |
| `BG-004`, `BG-007` | `BRL-ING-003`, `BRL-API-002` | `FR-API-003` | `UC-003`, `UC-008` | `FR-API-003` AC, `TC-DE-007` | MVP (Serving) |
| `BG-006`, `BG-007` | `BRL-API-002`, `BRL-DEMO-001` | `FR-API-004` | `UC-010` | `FR-API-004` AC, `TC-DE-008` | MVP (Thin Demo) |
| `BG-005` | `BRL-OBS-001`, `BRL-TRN-004` | `FR-UI-001` | `UC-007` | `FR-UI-001` AC (E2E Smoke) | MVP (Thin UI) |
| `BG-006` | `BRL-TRN-003`, `BRL-DEMO-001` | `FR-UI-002` | `UC-009`, `UC-010` | `FR-UI-002` AC (E2E Smoke) | MVP (Thin UI) |

---

## 11. Open Issues (`Defer to Design / TBD`) & Approval

| ID | Description | Owner | Status |
|---|---|---|---|
| `OQ-010` | Chu kỳ refresh (`refresh cadence`) và ngưỡng `STALE` theo từng nhóm thuộc tính (giờ mở cửa, giá vé, mô tả). | Data Engineer / PO | `Defer to Design / TBD` |
| `OQ-024` | Thông số thương mại hóa Gold Data API & gói B2B Data Marts sau giai đoạn MVP. | Product Owner | `Defer to Design / TBD` |
| `OQ-025` | Chính sách retention chi tiết cho Iceberg snapshots (Time Travel window) và Kafka topic retention. | Data Engineer | `Defer to Design / TBD` |

| Role | Name / Entity | Date | Sign-off / Status |
|---|---|---|---|
| **Prepared By** | TripMind Data Engineering & Architecture Team | `2026-12-10` | Completed Draft `v2.0.0-draft` |
| **Approved By** | Product Owner / Project Sponsor *(User)* | `TBD` | **`READY FOR APPROVAL`** |
