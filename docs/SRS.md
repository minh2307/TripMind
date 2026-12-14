<!-- Source: https://docs.google.com/document/d/1ilCvH9eglAjKQHDAMAtbbllyGNMVm_ZLXU0Iohs6qqE
Synchronized: 2026-12-11 (Asia/Ho_Chi_Minh); source modified: 2026-12-10T14:59:35.136Z
Google Docs revision: AHj4eMT5DBCyMJhU6IIhKx6vvPUycflEHzMxzHbAzNblcWZYv3KPibSBMy5iCfFb1yWvEEkiD6se_rmXUQQhuhgK249RjYxbftU2iuoSre8
Content follows the source; Markdown preserves headings, lists, tables and links. -->

# SOFTWARE REQUIREMENTS SPECIFICATION (SRS)

## TripMind — National-Scale Tourism Data Lakehouse, Local Guide Hub, Trip Finance (M6/M8), AI RAG (M9) & Affiliate Platform

| Metadata Field | Value |
| --- | --- |
| Document Title | Software Requirements Specification (SRS) — TripMind Data Platform |
| Product Name | TripMind — National-Scale Tourism Data Lakehouse, Local Guide Hub, Trip Finance (M6/M8), AI RAG (M9) & Affiliate Platform |
| Document ID | SRS-TRIPMIND-001 |
| Version | 2.2.1-draft |
| Status | READY FOR APPROVAL (Not Approved — Pending Final User Sign-off) |
| Author / Owner | TripMind Data Engineering & Architecture Team |
| Approval Status | Pending User Approval (Maximum allowed status prior to formal sign-off: READY FOR APPROVAL) |
| Created Date | 2026-12-09 |
| Last Updated | 2026-12-10 |
| Intended Audience | Product Owner, Data Engineers (Python / Airflow / Kafka / DuckDB / dbt / Iceberg), Analytics Engineers, Database/GIS Architects (PostgreSQL / PostGIS / pgvector), Backend/AI Engineers (FastAPI \[Single Unified Backend\]), Frontend Engineers (Next.js), QA Analysts, Khách du lịch (Traveler / End-User), Người dẫn tour / Thổ địa (Tour Guide / Local Guide) & Đối tác Affiliate (Non-OTA) |

### Revision History

| Version | Date | Author | Summary of Changes |
| --- | --- | --- | --- |
| 0.1.0 | 2026-12-09 | Requirements Team | Initial Phase C draft aligned with pilot-only scope (TP. Đà Nẵng). |
| 1.0.0-draft..1.0.3-draft | 2026-12-09 | Requirements Team | National-scale Vietnam (34 provinces, 2-tier model per NQ 202/2025/QH15) travel planner & data platform baseline. |
| 1.0.4-draft | 2026-12-10 | Product & Business Alignment | B2B2C positioning & TravelTech monetization alignment. |
| 2.0.0-draft | 2026-12-10 | Data Engineering Pivot Team | Data Engineering-First Rewrite: Xoay trục sản phẩm lõi thành Enterprise Tourism Data Lakehouse & Gold Data Platform; hợp nhất API phục vụ trên FastAPI; chuyển M6, M7, M8 sang Future Scope. |
| 2.1.0-draft | 2026-12-10 | Product & Data Architecture Alignment | Traveler & Tour Guide + Affiliate Pivot: Chốt chính thức OQ-026 (5 điểm nóng Golden Seed) và OQ-024 (cơ chế hoa hồng Affiliate 35%/45%, Last-Click 7 ngày, đối soát T+45, ngưỡng 200.000 VND). |
| 2.2.0-draft | 2026-12-10 | Product & Architecture Sign-off | Khôi phục M6, M8, M9 & Chốt Single FastAPI Backend: Khôi phục M6 (Ngân sách VND 4 loại chi phí), M8 (Chia tiền nhóm Zero-Sum Balance = 0) và M9 (AI Travel Knowledge Assistant — RAG với pgvector) vào MVP; cắt bỏ hoàn toàn M7 (Cộng tác 4 vai trò & comment threads); chốt 1 Backend Python FastAPI duy nhất; cập nhật lộ trình mở rộng tương lai FS-04 (Spark/Flink) và FS-05 (ML & Dynamic Pricing) tại Mục 1.2; cập nhật sơ đồ Blueprint Hình 1, Hình 5, Hình 6b. |
| 2.2.1-draft | 2026-12-10 | Product & Architecture Alignment | Bổ sung Landing Page, Sitemap Web App & Tự tạo Tuyến đi Cá nhân: Mở rộng FR-API-004 thêm nhóm endpoint User Trips & Route (POST/GET /api/v1/trips, GET/PATCH /api/v1/trips/{id}, PUT /api/v1/trips/{id}/stops) tính tuyến qua Valhalla; bổ sung FR-UI-005 chuẩn hóa Sitemap 7 nhóm màn hình Next.js (/, /login, /register điều hướng 3 role, /explore, /trips, /trips/\[id\], /guide/studio, /data-portal, /shared/\[shareToken\]); đồng bộ UC-015, TC-APP-005 và Ma trận truy vết (23/23 FRs, 15/15 UCs). |

## 1\. Introduction

### 1.1 Purpose

Tài liệu Đặc tả Yêu cầu Phần mềm (SRS) này quy định đầy đủ, nhất quán và có thể kiểm chứng toàn bộ yêu cầu nghiệp vụ, kỹ thuật dữ liệu, hợp đồng dữ liệu (Data Contracts), chất lượng dữ liệu, chức năng, phi chức năng, giao diện API, ca sử dụng, bảo mật, rủi ro, tiêu chí nghiệm thu và ma trận truy vết cho hệ thống TripMind Data Platform. Tài liệu này là tài liệu độc lập, tự chứa đầy đủ (self-contained) và là nguồn sự thật chính thức duy nhất (Single Source of Truth) cho thiết kế và triển khai nền tảng Data Engineering cùng lớp tiêu thụ mỏng.

### 1.2 Scope

- Tên sản phẩm: TripMind — National-Scale Tourism Data Lakehouse, Local Guide Hub, Trip Finance (M6/M8), AI RAG (M9) & Affiliate Platform.

- Định vị sản phẩm (Data Lakehouse + Traveler, Guide, Finance & AI RAG): Nền tảng dữ liệu du lịch sạch (Medallion Lakehouse: Bronze -\> Silver -\> Gold) phủ toàn quốc 34 đơn vị hành chính cấp tỉnh (Nghị quyết 202/2025/QH15, mô hình 2 cấp), ưu tiên dữ liệu sâu giàu thuộc tính tại 5 điểm nóng du lịch trọng điểm. Nền tảng phục vụ gợi ý địa điểm & lập lịch trình không ảo giác của Khách du lịch, công cụ điều phối/xuất bản lịch trình của Người dẫn tour, quản lý ngân sách VND (M6) & chia tiền nhóm Zero-Sum (M8), trợ lý hỏi đáp tri thức du lịch RAG với pgvector (M9), và tiếp thị liên kết (Affiliate Non-OTA) 4 nhóm dịch vụ chia sẻ hoa hồng minh bạch.

- Phạm vi địa lý MVP (Toàn quốc & 5 Điểm nóng Golden Seed): Phủ toàn bộ 34 đơn vị hành chính cấp tỉnh (6 thành phố trực thuộc Trung ương và 28 tỉnh) cùng các đơn vị cấp xã trực thuộc theo mô hình 2 cấp (Nghị quyết 202/2025/QH15), lưu trữ phiên bản địa giới dạng SCD Type 2 và ánh xạ tên cũ (63 tỉnh/huyện trước 01/07/2025). Không hardcode bất kỳ địa phương nào. Trong giai đoạn MVP, ưu tiên tập trung làm giàu dữ liệu sâu chuẩn hóa cao (Golden Seed: đủ giờ mở cửa, giá vé tham khảo, liên kết Affiliate 4 nhóm và 2–3 Lịch trình thổ địa mẫu/địa bàn) tại 5 điểm nóng du lịch trọng điểm (~670–870 POI):

1. 1\. TP. Đà Nẵng (cụm Đà Nẵng – Hội An): 150–200 POI (Flagship, kiểm chứng ánh xạ tên cũ Quảng Nam/Hội An, di tích và bãi biển).

2. 2\. TP. Hà Nội: 150–200 POI (Mật độ quán ăn/di tích dày, kiểm chứng spatial dedup \<= 150m và kết nối Micro-tour phố cổ).

3. 3\. Tỉnh Lâm Đồng (trọng tâm Đà Lạt): 120–150 POI (Địa hình đồi núi kiểm chứng Valhalla và tính năng nút "Chữa cháy" Plan B khi trời mưa).

4. 4\. TP. Hồ Chí Minh (mở rộng): 150–200 POI (Biến động điểm ăn uống/giải trí nhanh, kiểm chứng Kafka feedback thời gian thực và cờ STALE).

5. 5\. Đảo Phú Quốc (thuộc tỉnh An Giang mới): 100–120 POI (Đặc khu/hải đảo kiểm chứng lưu xem lịch trình khi yếu sóng và vé vui chơi giải trí giá trị cao).

- Phạm vi chức năng MVP (10 module cốt lõi):

6. DE-1 Ingestion & Incremental Watermark (Airflow + Python): Nạp danh mục hành chính 34 tỉnh/2 cấp SCD Type 2 (FR-ING-001) và thu thập tăng cường theo watermark + kiểm duyệt ToS/bản quyền vào Bronze Iceberg (FR-ING-002).

7. DE-2 Kafka Event Streaming & DLQ (Apache Kafka): Thu nhận sự kiện thời gian thực poi\_feedback\_events, search\_telemetry\_events, affiliate\_click\_events, pipeline\_trigger\_events vào Bronze Iceberg và cô lập lỗi sang dlq\_events (FR-ING-003).

8. DE-3 Silver Spatial Dedup & DQ Contracts (DuckDB + Great Expectations): Chuẩn hóa UTF-8/WGS84, spatial join địa giới 2 cấp, khử trùng lặp đa nguồn, chấm điểm chất lượng (0–100), kiểm soát Breaking Schema Change và cách ly lỗi sang Quarantine Iceberg (FR-TRN-001, FR-TRN-002).

9. DE-4 Gold dbt Star Schema & Iceberg (MinIO/Iceberg + PyIceberg + dbt): Xây dựng kho dữ liệu phân tích Star Schema (dim\_\*, fct\_\*, SCD Type 2 hành chính 34 tỉnh, bổ sung bảng phân tích Affiliate dim\_affiliate\_partner và fct\_affiliate\_attribution\_daily) và hỗ trợ Iceberg Time Travel / Idempotent Replay (FR-TRN-003).

10. DE-5 Airflow Orchestration & Observability (Apache Airflow + Metadata Store): Điều phối 6 DAGs tự động/backfill, truy vết Data Lineage End-to-End, gắn cờ STALE theo SLA freshness và Volume Anomaly Gate (FR-OBS-001, FR-OBS-002, FR-OBS-003).

11. APP-1 Gold Serving API, Auth/RBAC & Affiliate Redirect/Tracking (FastAPI \[Single Unified Backend\] + PostGIS + pgvector + Redis): Đồng bộ nguyên tử Gold -\> PostGIS, cung cấp REST API gợi ý/tìm kiếm địa điểm toàn quốc (Spatial Search, Alias resolution, Provenance/Coverage), phân quyền người dùng (Traveler, Tour Guide, Admin), endpoint chuyển hướng & ghi nhận sự kiện Affiliate (affiliate\_click\_events) và feedback sai sót vào Kafka (FR-API-001, FR-API-002, FR-API-003, FR-API-005).

12. APP-2 Traveler Discovery Map, AI Planner & Plan B (Next.js + MapLibre GL JS + Valhalla): Bản đồ gợi ý địa điểm có nguồn xác minh, AI Travel Planner 0% hallucination (kèm cache lịch trình phổ biến), nút "Chữa cháy" đổi điểm Plan B khi mưa/mệt/quá tải, gợi ý lấp khoảng thời gian tự do quanh khu lưu trú, nút liên kết Affiliate 4 nhóm đúng ngữ cảnh, chế độ lưu xem lịch trình/điểm hẹn cơ bản khi yếu mạng, Landing Page công khai (/), điều hướng xác thực theo 3 vai trò, trình tự tạo & chỉnh sửa tuyến đi cá nhân (/trips, /trips/\[id\]) chọn POI từ Gold DB và tính tuyến qua Valhalla (FR-API-004, FR-UI-001, FR-UI-002, FR-UI-005).

13. APP-3 Tour Guide Hub & Affiliate Revenue Share (FastAPI + Next.js): Hồ sơ & huy hiệu "Thổ địa xác thực" (tích lũy từ đóng góp cập nhật thực địa chính xác), công cụ tạo/xuất bản "Lịch trình thổ địa", chế độ "Lịch trình sống" (Live Itinerary) đổi Plan B một chạm đồng bộ tới khách trong đoàn kèm nhắc giờ tập trung/ghim tọa độ cổng đón xe/checklist, kênh nhận yêu cầu thuê HDV chặng ngắn (Micro-tour inquiry, Non-OTA), và bảng thống kê lượt click/hoa hồng chia sẻ cho Người dẫn tour (FR-API-005, FR-API-006, FR-UI-003).

14. APP-4 (M6 & M8) Trip Budget VND & Group Expense Zero-Sum Settlement (FastAPI + PostgreSQL): Quản lý dự toán và thực chi theo 4 nhóm chi phí VND (Lưu trú, Ăn uống, Tham quan/Vui chơi, Di chuyển) kèm cảnh báo vượt 80%/100%; chia tiền nhóm (chia đều hoặc tùy chỉnh VND) và thuật toán bù trừ công nợ tối thiểu bảo đảm bất biến Zero-Sum Balance = 0 (Non-OTA, không thu hộ, FR-FIN-001, FR-FIN-002).

15. APP-5 (M9) AI Travel Knowledge Assistant — RAG với pgvector (FastAPI + pgvector + External LLM): Tạo và đồng bộ vector embeddings từ dữ liệu Gold sạch vào PostgreSQL pgvector, phục vụ hỏi đáp tri thức địa phương (văn hóa, lịch sử, ẩm thực, mẹo di chuyển) có trích dẫn nguồn xác minh và 0% bịa đặt (FR-AI-005).

- Phạm vi đã cắt bỏ (Cut Scope): Cắt bỏ hoàn toàn M7 (Cộng tác 4 vai trò phức tạp & comment threads) — chỉ giữ ShareLink read-only cơ bản và chế độ Live Itinerary đồng bộ của Người dẫn tour; không triển khai kiến trúc backend kép Java Spring Boot monolith.

- Lộ trình mở rộng Giai đoạn sau (Future Scope — Ngoài 10 tuần MVP):

    - FS-01 Gói Pro / B2B SaaS mở rộng: Tính năng trả phí cao cấp cho tài khoản Guide chuyên nghiệp.

    - FS-02 Commercial Gold Data API: B2B Multi-Tenant Billing, Commercial API Key Tiering & Data Marketplace.

    - FS-03 Đặt phòng / Bán vé trực tiếp (OTA Full): Tuyệt đối giữ ranh giới Non-OTA trong MVP (không thu tiền/hoàn hủy/bán vé hộ).

    - FS-04 Hạ tầng Big Data Đa vùng: Nâng cấp từ DuckDB sang Apache Spark / Flink Streaming trên Apache Iceberg khi quy mô dữ liệu mở rộng quốc tế.

- FS-05 AI / Data Science Nâng cao: Mô hình ML Recommendation cá nhân hóa & Dynamic Pricing Analytics khai thác từ fct\_search\_demand\_daily trên Gold Warehouse.

### 1.3 Product Overview

Hệ thống vận hành theo 4 tầng kiến trúc tách bạch rõ trách nhiệm:

1. Ingestion & Event Streaming Layer (Python Extractors + Apache Kafka): Thực thi kiểm duyệt license, nạp tăng cường theo watermark (ưu tiên sâu 3–5 điểm nóng du lịch trọng điểm), và thu nhận sự kiện phản hồi/telemetry/chuyển hướng Affiliate (affiliate\_click\_events) thời gian thực có Dead-Letter Queue (DLQ).

2. Medallion Lakehouse & Transformation Layer (MinIO S3 + Apache Iceberg + Apache Airflow + DuckDB + Great Expectations + dbt): Lưu trữ dữ liệu thô bất biến (Bronze), làm sạch/khử trùng/kiểm định Data Contracts (Silver), mô hình hóa Star Schema (Gold Analytical Marts), và lưu vết lineage/time-travel.

3. Operational Serving & Single Unified Backend Layer (PostgreSQL/PostGIS/pgvector + Redis + Python FastAPI): 1 Backend Python FastAPI duy nhất đảm nhiệm toàn bộ Gold Serving API, JWT/RBAC, điều hướng Affiliate 4 nhóm, tính toán ngân sách VND (M6) & chia tiền nhóm bù trừ Zero-Sum (M8), Tour Guide Hub và RAG Semantic Search với pgvector (M9).

4. Traveler, Tour Guide & Observability App Layer (Next.js + MapLibre GL JS + Valhalla + External LLM): Giao diện Khách du lịch (Bản đồ gợi ý, AI Planner 0% hallucination, nút Plan B, gợi ý giờ tự do, nút Affiliate 4 nhóm, xem offline cơ bản); Giao diện Người dẫn tour (Guide Studio, Live Itinerary đổi Plan B một chạm, ghim điểm đón, nhận yêu cầu Micro-tour và bảng hoa hồng Affiliate chia sẻ); cùng Data Coverage & Observability Portal cho Data Engineer.

### 1.4 Definitions, Acronyms and Abbreviations

| Thuật ngữ / Viết tắt | Định nghĩa |
| --- | --- |
| Lakehouse (Medallion) | Kiến trúc dữ liệu hợp nhất Data Lake (MinIO/Iceberg) và Data Warehouse (dbt Star Schema) qua 3 tầng Bronze (raw), Silver (cleaned/deduped/DQ-checked), Gold (serving & analytical marts). |
| Apache Iceberg | Định dạng bảng mở trên Object Storage (MinIO S3) hỗ trợ giao dịch ACID, Schema Evolution, Partition Evolution và Time Travel/Snapshot Replay. |
| Watermark | Mốc thời gian/ID xử lý thành công gần nhất giúp pipeline chỉ nạp dữ liệu mới hoặc thay đổi (Incremental Ingestion). |
| Data Contract & DQ Gate | Hợp đồng schema và tập quy tắc kiểm định chất lượng tự động (Great Expectations) chặn dữ liệu bẩn hoặc breaking schema change trước khi vào Silver/Gold. |
| Quarantine / DLQ | Vùng lưu trữ riêng (Iceberg Quarantine table / Kafka Dead-Letter Queue) chứa bản ghi lỗi/hỏng schema để điều tra và replay mà không làm sập pipeline. |
| SCD Type 2 | Slowly Changing Dimension Type 2 — lưu lịch sử thay đổi đơn vị hành chính theo effective\_from, effective\_to, is\_current và version. |
| Star Schema | Mô hình kho dữ liệu phân tích gồm các bảng chiều (dim\_\*) và bảng sự kiện/đo lường (fct\_\*) xây dựng bởi dbt. |
| Zero-Hallucination Grounding | Nguyên tắc AI Travel Planner chỉ sử dụng POI có thật từ Gold Data API và khoảng cách/thời gian từ Valhalla. |
| Affiliate Non-OTA (4 nhóm dịch vụ) | Mô hình liên kết tiếp thị ngoại sàn cho 4 nhóm dịch vụ du lịch (Khách sạn/Lưu trú, Chỗ ăn uống, Chỗ chơi/Vé tham quan, Di chuyển); hệ thống không bán vé, không thu tiền/hoàn hủy trực tiếp mà chuyển hướng kèm mã tracking đối tác minh bạch. |
| Guide Affiliate Revenue Share | Cơ chế phân bổ hoa hồng Affiliate từ Nền tảng cho Người dẫn tour (35% HDV Thường / 45% Thổ địa xác thực trên Net Commission, Last-Click 7 ngày, đối soát T+45) khi khách du lịch bấm link chuyển đổi từ "Lịch trình thổ địa" do HDV đó tạo hoặc clone (đối lập với click tự do do Nền tảng hưởng 100%). |
| Lịch trình thổ địa (Curated Guide Template) | Mẫu lịch trình chuẩn hóa do Người dẫn tour xác thực tạo lập từ dữ liệu sạch của Lakehouse, cho phép du khách nhân bản (clone), tham khảo và đặt các dịch vụ liên kết có chia sẻ hoa hồng. |
| Live Itinerary & Plan B | Chế độ "Lịch trình sống" cho phép Người dẫn tour hoặc du khách chuyển đổi một chạm sang địa điểm dự phòng (Plan B) khi gặp sự cố thời tiết/quá tải, tự động đồng bộ tức thì cho các thành viên trong đoàn kèm ghim điểm hẹn. |
| M6 Budget Management (VND) | Quản trị dự toán và chi phí thực tế chuyến đi lưu số nguyên VND theo 4 nhóm định danh (Lưu trú, Ăn uống, Tham quan, Di chuyển) kèm cảnh báo vượt 80% và 100% hạn mức. |
| M8 Zero-Sum Settlement | Thuật toán bù trừ công nợ tối thiểu trong nhóm du lịch bảo đảm bất biến tổng dư nợ luôn cân bằng bằng 0 VND (sum(balance) == 0 VND); hệ thống không thu tiền hay chuyển khoản hộ. |
| M9 AI RAG (pgvector) | Trợ lý hỏi đáp tri thức du lịch sử dụng kỹ thuật RAG trên kho vector nhúng của PostgreSQL pgvector sinh trực tiếp từ dữ liệu Gold sạch, cam kết 0% bịa đặt và bắt buộc trích dẫn nguồn. |

### 1.5 References and Applicable Standards

- ISO/IEC/IEEE 29148:2018: Tham chiếu cấu trúc biên soạn đặc tả yêu cầu phần mềm.

- Nghị quyết số 202/2025/QH15 (có hiệu lực từ 01/07/2025): Căn cứ pháp lý sắp xếp đơn vị hành chính Việt Nam còn 34 đơn vị cấp tỉnh (6 thành phố trực thuộc Trung ương + 28 tỉnh) và mô hình 2 cấp (Cấp tỉnh, Cấp xã).

- Nghị định 13/2023/NĐ-CP: Quy định bảo vệ dữ liệu cá nhân (PII redaction trước LLM & ẩn danh hóa telemetry).

- WGS84 / EPSG:4326 & GeoJSON (RFC 7946) & RFC 7807: Chuẩn dữ liệu không gian địa lý và chuẩn thông báo lỗi HTTP JSON.

### 1.6 Document Conventions

- Động từ "phải" (shall) là yêu cầu bắt buộc; "nên" (should) là khuyến nghị; "có thể" (may) là tùy chọn.

- Quy ước định danh: BG-001..BG-007, STK-001..STK-007, ACT-001..ACT-004, BRL-\*, FR-ING-\*, FR-TRN-\*, FR-OBS-\*, FR-API-\*, FR-FIN-001..002, FR-AI-005, FR-UI-001..005, NFR-\*, UC-001..UC-015, RSK-001..RSK-016, TC-DE-001..TC-DE-008, TC-APP-001..TC-APP-005, TC-NAT-001..TC-NAT-003, OQ-\*, FS-01..FS-05.

### 1.7 Danh mục Sơ đồ Kiến trúc & Thiết kế (Blueprint v2.2.0)

Toàn bộ 7 sơ đồ kiến trúc, dữ liệu, luồng nghiệp vụ và Use Case bản vẽ chuẩn Blueprint được lưu trữ tại thư mục [TripMind-SRS-Diagrams-v2.1](<https://drive.google.com/drive/folders/1roMmABMuBX63fBsENNMfEYFNfXwh8aJ6>).

| Mã hình | Vị trí SRS | Tên sơ đồ | Liên kết file PNG trên Drive |
| --- | --- | --- | --- |
| Hình 1 | Mục 2.1 | Kiến trúc Medallion Lakehouse, Guide Hub & Affiliate | [01-SRS-2.2-System-Architecture.png](<https://drive.google.com/file/d/1igZ6ArsnAhXlhFN0nv6pFvWPW3CqjRQ2/view?usp=drivesdk>) |
| Hình 2 | Mục 3.3 | Luồng Chuyển hướng Affiliate 4 Nhóm & Chia sẻ Hoa hồng (OQ-024) | [05-SRS-3.3-Affiliate-Revenue-Share-Flow.png](<https://drive.google.com/file/d/1gbIyne99Fah9E1d9UwEofznlPkKM8NN4/view?usp=drivesdk>) |
| Hình 3 | Mục 5.2 | Metadata Pipeline, Địa giới 34 Tỉnh SCD2 & Lineage | [02-SRS-5.2-ER-Domain1-Lakehouse-GIS.png](<https://drive.google.com/file/d/13KbJtj1jIhlhqi6SOrDmR2pZBzM0gX72/view?usp=drivesdk>) |
| Hình 4 | Mục 5.3a | Mô hình Star Schema 34 Tỉnh & Đối soát Affiliate (dbt) | [03-SRS-5.3a-ER-Gold-Star-Schema.png](<https://drive.google.com/file/d/16Lk37cnQ5NiKtJx1Uf2G64p6wxcuTJp_/view?usp=drivesdk>) |
| Hình 5 | Mục 5.3b | Thực thể Khách du lịch, Tour Guide, Tài chính M6/M8 & RAG M9 (PostGIS + pgvector) | [04-SRS-2.2-ER-Operational-Guide-Finance-RAG.png](<https://drive.google.com/file/d/1ylMcwak9UyDf8h-y8kViPymkNOKZE_dt/view?usp=drivesdk>) |
| Hình 6a | Mục 7.1 | Sơ đồ Use Case — Nền tảng Dữ liệu Lakehouse (UC-001..UC-007) | [06a-SRS-7.1-UseCase-Data-Lakehouse.png](<https://drive.google.com/file/d/18pDruSvfYTp9V59K0yXY_CDAQ696_Mlm/view?usp=drivesdk>) |
| Hình 6b | Mục 7.2 | Sơ đồ Use Case — Du khách, Guide Hub, Tài chính M6/M8 & RAG M9 (UC-003, UC-008..UC-014) | [06b-SRS-2.2-UseCase-Traveler-Guide-Finance-RAG.png](<https://drive.google.com/file/d/1MKwvRbQW5eU0dP-V060dy1RI1cUu2o6T/view?usp=drivesdk>) |

## 2\. Overall Description

### 2.1 Product Perspective & System Architecture

Hình 1 — Kiến trúc Medallion Lakehouse, Guide Hub, Finance M6/M8 & RAG M9 (Blueprint v2.2.0): Minh họa kiến trúc hoàn chỉnh hợp nhất trên Single Unified Backend (Python FastAPI + PostGIS + pgvector + Redis) kết nối Lakehouse 3 tầng Medallion trên MinIO + Iceberg, tích hợp các phân hệ M6 (Ngân sách VND 4 nhóm), M8 (Chia tiền nhóm bù trừ Zero-Sum), M9 (AI RAG pgvector) và Tour Guide Hub / Affiliate Non-OTA.Liên kết sơ đồ: [Mở sơ đồ 01-SRS-2.2-System-Architecture.png](<https://drive.google.com/file/d/1igZ6ArsnAhXlhFN0nv6pFvWPW3CqjRQ2/view?usp=drivesdk>)(Vị trí chèn ảnh trực tiếp từ Drive).

### 2.2 Operating Environment (Enterprise Data Engineering Stack)

| Tầng công nghệ | Công nghệ chuẩn | Vai trò trong kiến trúc |
| --- | --- | --- |
| Orchestration | Apache Airflow | Điều phối DAGs theo lịch, theo sự kiện và backfill/replay có dependency & retry. |
| Event Streaming | Apache Kafka | Thu nhận poi\_feedback\_events, search\_telemetry\_events, affiliate\_click\_events, pipeline\_trigger\_events và dlq\_events. |
| Object Storage & Table Format | MinIO (S3) + Apache Iceberg | Lưu trữ 3 tầng Medallion + Quarantine hỗ trợ ACID merge, partitioning, schema evolution, time travel. |
| Compute & Geospatial Processing | Python (Pandas/Polars, PyIceberg) + DuckDB | Quản lý ACID append/merge và snapshot Iceberg qua PyIceberg; DuckDB xử lý không gian (ST\_Within / ST\_DWithin), fuzzy deduplication và truy vấn OLAP. |
| Data Modeling & Warehouse | dbt (dbt-duckdb / dbt-postgres) | Xây dựng Gold Star Schema (dim\_\*, fct\_\*), SCD Type 2, dbt tests và lineage docs, publish snapshot Gold lên Iceberg qua bước PyIceberg tách bạch. |
| Data Quality & Contracts | Great Expectations | Kiểm định Data Contracts, tọa độ, tỷ lệ null, schema drift và volume anomaly tự động. |
| Operational Serving DB | PostgreSQL + PostGIS + pgvector | Lưu trữ bảng Gold phục vụ API không gian (GiST + trigram), kho vector nhúng pgvector phục vụ M9 AI RAG, bảng nghiệp vụ M6/M8 và metadata PipelineRun. |
| Cache & Rate Limiting | Redis | Cache kết quả truy vấn Gold Data API, distance matrix Valhalla và rate limit API Key. |
| Serving API & Thin AI | Python + FastAPI (Single Unified Backend) | 1 Backend duy nhất: Cung cấp Gold Data REST API, JWT/RBAC, M6 Ngân sách, M8 Chia tiền Zero-Sum, Guide Hub, Affiliate, Thin AI Planner (7 tools) và AI RAG M9. |
| Routing & Maps | Valhalla (OSM VN) + MapLibre GL JS | Định tuyến xác định (CAR, MOTORCYCLE, WALKING) và bản đồ tương tác. |
| Web Portal (Thin UI) | Next.js | Data Coverage/Lineage Portal (34 tỉnh), bản đồ khám phá POI + Plan B, Guide Studio, Tài chính M6-M8 và AI RAG M9. |
| Container & Testing | Docker Compose, Pytest, Testcontainers | Đóng gói toàn bộ cụm DE phân theo 3 Docker Compose profiles (lakehouse, streaming, serving-demo) để tối ưu RAM local và kiểm thử tự động. |

### 2.3 System Boundaries & Constraints

1. Data Engineering Core First: Mọi dữ liệu phục vụ API, bản đồ, báo cáo độ phủ và AI Demo bắt buộc đi qua pipeline Bronze -\> Silver -\> Gold; cấm ghi trực tiếp từ nguồn thô vào Operational DB bỏ qua tầng Silver/DQ Gate.

2. Idempotency & Replayability: Mọi DAG Airflow từ Bronze -\> Silver -\> Gold phải thiết kế idempotent theo khóa tự nhiên / pipeline\_run\_id / snapshot Iceberg để tái chạy không sinh bản ghi trùng.

3. No Hardcoding Geographic Units: Tuyệt đối không hardcode danh sách 34 tỉnh hoặc 63 tỉnh cũ trong SQL, Python hay Frontend; toàn bộ tra cứu thông qua dim\_administrative\_unit (SCD2) và administrative\_unit\_aliases.

4. Non-OTA & Downstream Separation: Hệ thống không bán vé, không đặt phòng, không thu tiền/hoàn hủy và không lưu cổng thanh toán trực tiếp; mọi giao dịch dịch vụ thực hiện qua cổng chuyển hướng Affiliate Non-OTA (Khách sạn, Ăn uống, Chỗ chơi/Vé, Di chuyển). Các tính năng M6 (Ngân sách VND), M8 (Chia tiền Zero-Sum) và M9 (AI RAG pgvector) nằm trong phạm vi MVP; M7 (Cộng tác 4 vai trò & comment threads) bị cắt bỏ hoàn toàn; các mục FS-01..FS-05 được tách bạch sang Future Scope.

5. Legal & PII Compliance: Chỉ ingest nguồn có tos\_approved = true; tách PII khỏi Kafka telemetry và External LLM payload (Nghị định 13/2023/NĐ-CP).

## 3\. Business Context & Normative Business Rules

### 3.1 Business Goals (BG-001..BG-007)

| Goal ID | Business Goal | Mô tả & Giá trị mang lại |
| --- | --- | --- |
| BG-001 | Tourism Data Lakehouse chuẩn Enterprise | Lưu trữ ACID 3 tầng trên MinIO + Iceberg, truy vết lineage 100% và hỗ trợ Time Travel/Replay. |
| BG-002 | Tự động hóa Data Contracts & Quality Gates | Kiểm định chất lượng bằng Great Expectations, khử trùng đa nguồn \< 2% và cách ly lỗi vào Quarantine/DLQ. |
| BG-003 | Thích ứng địa giới hành chính Việt Nam (202/2025/QH15) | Mô hình hóa SCD Type 2 cho 34 tỉnh/thành + 2 cấp và ánh xạ tên cũ 63 tỉnh/huyện mà không sửa code. |
| BG-004 | Thu thập tăng cường, Event Streaming & Ghi nhận Click Affiliate | Giảm tải nạp dữ liệu bằng watermark và tiếp nhận feedback/telemetry/chuyển hướng Affiliate (affiliate\_click\_events) qua Apache Kafka độ trễ thấp. |
| BG-005 | Gold Analytical Warehouse (dbt Star Schema), Coverage & Affiliate Marts | Cung cấp số liệu độ phủ 34 tỉnh, độ tươi STALE, hiệu quả chuyển đổi Affiliate 4 nhóm dịch vụ và đối soát chia sẻ hoa hồng cho Người dẫn tour (fct\_affiliate\_attribution\_daily). |
| BG-006 | Trải nghiệm Khách du lịch (Gợi ý sạch, AI Planner 0% Hallucination & Plan B) & Local Guide Hub | Cung cấp API CRUD/Search P95 \< 300 ms, Spatial P95 \< 500 ms; AI Planner kết hợp Plan B, gợi ý giờ tự do quanh khách sạn; M6 quản lý ngân sách VND 4 nhóm; M8 chia tiền nhóm Zero-Sum bù trừ tối thiểu; M9 trợ lý hỏi đáp AI RAG pgvector có trích dẫn nguồn sạch; và Guide Studio cho Người dẫn tour. |
| BG-007 | Mô hình Affiliate 4 nhóm dịch vụ (Non-OTA), Chia sẻ hoa hồng Người dẫn tour & Tối ưu chi phí | Tích hợp liên kết Affiliate 4 nhóm (Khách sạn, Ăn uống, Chỗ chơi/Vé, Di chuyển), cơ chế chia sẻ hoa hồng 2 bậc đã chốt cho Người dẫn tour (35% HDV Thường / 45% Thổ địa xác thực trên Net Commission, Last-Click 7 ngày, đối soát T+45, ngưỡng rút 200.000 VND), và tối ưu chi phí LLM (cache tuyến phổ biến + trần chi phí). |

### 3.2 Stakeholders & Actors

- Stakeholders (STK-001..STK-007):STK-001 Data Engineer / Platform Owner; STK-002 Khách du lịch (Traveler / End-User); STK-003 Người dẫn tour / Thổ địa (Tour Guide / Local Guide); STK-004 Đối tác mạng lưới Affiliate (Booking, Agoda, Klook, KKday, Vexere...); STK-005 Product Owner; STK-006 Data Steward / Admin; STK-007 Khách hàng B2B tương lai (Future Scope).

- Actors (ACT-001..ACT-004):ACT-001 Data Engineer / Admin; ACT-002 Khách du lịch (Traveler / End-User); ACT-003 Người dẫn tour / Thổ địa (Tour Guide / Local Guide); ACT-004 External Data & Affiliate/Routing Providers (Nguồn dữ liệu, Đối tác Affiliate, Định tuyến Valhalla).

### 3.3 Normative Business Rules (BRL-\*)

| Mã & Phân hệ | Quy tắc nghiệp vụ bắt buộc (Normative Statement) | Lớp thực thi & Xử lý vi phạm |
| --- | --- | --- |
| BRL-ING-001 (Ingestion) | Mọi nguồn dữ liệu trong DataSource phải có license\_type, tos\_approved = true, cấu hình redistribution\_policy (OPEN\_SHARE\_ALIKE, INTERNAL\_ONLY, COMMERCIAL\_CLEARED) và cấu hình rate-limit trước khi chạy bất kỳ DAG thu thập nào. | Airflow / Extractor: Chặn chạy DAG với nguồn chưa duyệt và ghi AuditLog. |
| BRL-ING-002 (Ingestion) | Các nguồn hỗ trợ thay đổi tăng cường phải lưu và cập nhật IngestionWatermark nguyên tử chỉ sau khi batch Bronze commit thành công vào Iceberg; hỗ trợ chế độ backfill/replay theo (source, province\_code, date\_range). | Airflow / Iceberg: Nếu commit Bronze thất bại, giữ nguyên watermark cũ để lần sau chạy lại an toàn. |
| BRL-ING-003 (Streaming) | Sự kiện đẩy vào Kafka (poi\_feedback\_events, search\_telemetry\_events, affiliate\_click\_events) phải hợp lệ theo JSON Schema đăng ký; bản ghi sai định dạng hoặc xử lý lỗi quá ngưỡng retry phải đẩy sang dlq\_events. | FastAPI / Kafka Consumer: Không làm kẹt consumer group; lưu payload gốc + lý do lỗi vào DLQ. |
| BRL-TRN-001 (Lakehouse) | Dữ liệu phải đi tuần tự Bronze (Immutable) -\> Silver (Cleaned/Deduped) -\> Gold (Serving & Marts); bảng Bronze Iceberg chỉ cho phép append/merge idempotent, không ghi đè mất lịch sử gốc. | Iceberg / Airflow: Từ chối publish Gold nếu không có pipeline\_run\_id hợp lệ từ Silver. |
| BRL-TRN-002 (Schema / DQ) | Mọi thay đổi schema ở đầu vào Silver phải kiểm tra tương thích với Data Contract; breaking schema change (mất cột bắt buộc, đổi kiểu dữ liệu không tương thích) phải dừng luồng nạp Gold và giữ nguyên snapshot Gold đang phục vụ. | Great Expectations / Airflow: Chuyển batch lỗi sang Quarantine, phát cảnh báo CRITICAL cho Data Engineer. |
| BRL-TRN-003 (Silver DQ) | Mỗi POI hợp lệ phải có tọa độ WGS84 nằm trong vùng địa lý hợp lệ của Việt Nam, tên chuẩn UTF-8, ít nhất 1 danh mục, source và updated\_at; thuộc tính phụ thiếu (giờ mở cửa, giá vé, ảnh) phải để NULL kèm verification\_status = UNVERIFIED (cấm bịa/điền 0 giả). | DuckDB / Great Expectations: Bản ghi vi phạm trường bắt buộc đẩy sang quarantine\_records; bản ghi thiếu trường phụ đi qua kèm điểm data\_quality\_score tương ứng. |
| BRL-TRN-004 (Dedup & Lineage) | Khử trùng đa nguồn ở Silver kết hợp khoảng cách không gian (ST\_DWithin \<= 150m tùy loại hình) và độ tương đồng tên chuẩn hóa; khi hợp nhất thành 1 Golden Record, phải bảo toàn mọi tên phụ vào DestinationAlias và mọi nguồn đóng góp vào DestinationSourceMapping. | DuckDB / dbt: Bảo đảm 100% Golden Record truy vết được về toàn bộ nguồn Bronze gốc. |
| BRL-TRN-005 (Admin SCD2) | Danh mục đơn vị hành chính Việt Nam lưu theo SCD Type 2 (effective\_from, effective\_to, is\_current, version) cho 34 tỉnh/thành + 2 cấp (Nghị quyết 202/2025/QH15), kèm AdministrativeUnitAlias cho 63 tỉnh/huyện cũ; cập nhật danh mục mới chỉ tạo phiên bản mới, không phá vỡ khóa lịch sử. | dbt / PostGIS: Mọi truy vấn theo tên cũ hay tên mới đều resolve đúng về administrative\_unit\_sk hiện hành. |
| BRL-OBS-001 (Freshness & Anomaly) | Tầng Gold đánh dấu cờ is\_stale = true khi NOW() - updated\_at \> freshness\_sla\_days (OQ-010); mỗi lần chạy Silver/Gold phải kiểm tra độ sụt giảm khối lượng bản ghi theo tỉnh (volume\_drop \> threshold -\> cảnh báo anomaly trước khi swap Gold). | dbt / Great Expectations: Chặn auto-swap sang PostGIS nếu sụt giảm dữ liệu bất thường vượt ngưỡng cấu hình. |
| BRL-API-001 (Serving & Sync) | Đồng bộ từ Gold Iceberg sang PostgreSQL/PostGIS phải thực thi nguyên tử (atomic upsert/transaction) kèm xóa/làm mới cache Redis liên quan. | Airflow / PostGIS: Rollback transaction PostGIS nếu lỗi giữa chừng, giữ nguyên dữ liệu phục vụ cũ. |
| BRL-API-002 (Security & Auth) | Hệ thống phục vụ ứng dụng qua JWT auth và RBAC 3 vai trò (TRAVELER, TOUR\_GUIDE, ADMIN), áp dụng rate-limit Redis; dữ liệu Gold duy trì quản trị redistribution\_policy nội bộ; telemetry Kafka và prompt LLM tuyệt đối không chứa PII (email, password\_hash, ip\_raw). | FastAPI / Redis: Trả 401/403/429 theo chuẩn RFC 7807; PII redaction trước log/Kafka/LLM. |
| BRL-APP-001 (AI Grounding & Plan B) | AI Travel Planner chỉ được gọi 7 tool xác thực trên Gold Data DB và Valhalla, cấm tự bịa địa điểm/khoảng cách/thời gian; hỗ trợ đổi điểm Plan B trong bán kính gần; áp dụng cache cho các tuyến phổ biến để giảm chi phí LLM; mỗi lượt chạy giới hạn tối đa 8 vòng lặp tool và trần chi phí LLM ngày/tháng. | FastAPI / AI Service: Hậu kiểm validate\_itinerary mọi destination\_id với Gold DB; trả 409 nếu vượt giới hạn nháp demo. |
| BRL-AFF-001 (Affiliate Non-OTA) | Gắn liên kết Affiliate cho 4 nhóm dịch vụ (Khách sạn/Lưu trú, Chỗ ăn uống, Chỗ chơi/Vé tham quan, Di chuyển) đúng ngữ cảnh trên thẻ POI và khung giờ lịch trình; mọi liên kết phải gắn nhãn rõ "Liên kết đối tác"; cấm AI ưu tiên đề xuất điểm xa/kém chất lượng chỉ vì hoa hồng; cấm tự bịa giá thời gian thực (hiển thị "Xem giá thực tế tại \[Đối tác\]" nếu chưa xác minh); không thu tiền/đặt chỗ hộ. | FastAPI / Next.js: Từ chối hiển thị link Affiliate nếu đối tác chưa kích hoạt; cảnh báo minh bạch người dùng. |
| BRL-AFF-002 (Revenue Share) | Mọi click Affiliate đi qua cổng chuyển hướng có ký nhận (affiliate\_click\_id) đẩy về Kafka affiliate\_click\_events (không PII). Cơ sở tính: Hoa hồng ròng thực nhận (Net Commission) sau khi đối tác quyết toán. Click nguồn chung -\> 100% TripMind (PLATFORM\_DIRECT). Click từ Lịch trình thổ địa / bản clone hợp lệ -\> GUIDE\_SHARED: 35% HDV Thường / 65% TripMind, hoặc 45% Thổ địa xác thực / 55% TripMind. Cửa sổ phân bổ 7 ngày (Last-Click). Đối soát T+45 ngày (chi trả ngày 15 tháng kế tiếp, ngưỡng rút tối thiểu 200.000 VND). Loại bỏ 100% self-click và click spam. | FastAPI / Kafka / dbt: Loại bỏ click gian lận/self-click khỏi bảng tính hoa hồng đối soát. |
| BRL-GUIDE-001 (Tour Guide & Micro-tour) | Người dẫn tour được xét gắn huy hiệu "Thổ địa xác thực" dựa trên lịch sử cập nhật thực địa chính xác; thay đổi Plan B trên "Lịch trình sống" phải ghi nhận phiên bản và đồng bộ tức thì cho khách theo dõi; tính năng thuê HDV chặng ngắn (Micro-tour) trong MVP chỉ dừng ở kết nối yêu cầu/liên hệ (Non-OTA, không thu phí qua sàn). | FastAPI / Next.js: Thu hồi huy hiệu nếu phát hiện spam dữ liệu sai sự thật. |
| BRL-FIN-001 (M6 Budget VND) | Ngân sách chuyến đi lưu số nguyên VND không âm theo 4 nhóm (ACCOMMODATION, FOOD, ACTIVITY, TRANSPORT); tự động tính tổng chi tiêu thực tế và gửi cảnh báo khi thực chi vượt 80% và 100% hạn mức theo từng nhóm chi phí hoặc tổng ngân sách. | FastAPI / PostgreSQL: Validate số nguyên VND \>= 0; kích hoạt cờ cảnh báo trạng thái WARNING\_80 / BUDGET\_EXCEEDED. |
| BRL-FIN-002 (M8 Zero-Sum) | Mỗi khoản chi nhóm phải có đúng 1 người trả (payer) và tổng số tiền phân bổ (equal hoặc custom VND) cho các thành viên phải bằng đúng 100% khoản chi; thuật toán bù trừ công nợ bảo đảm bất biến Zero-Sum (sum(balance) == 0 VND) với số giao dịch chuyển khoản tối thiểu; hệ thống tuyệt đối không thu hộ/chuyển tiền (chỉ cập nhật trạng thái đối soát). | FastAPI / PostgreSQL: Validate ràng buộc toàn vẹn Zero-Sum trong 1 transaction DB; từ chối lưu nếu sai lệch số dư. |
| BRL-RAG-001 (M9 AI RAG) | Chỉ truy xuất ngữ cảnh từ bảng vector pgvector sinh trực tiếp từ dữ liệu Gold sạch; mọi câu trả lời bắt buộc trích dẫn nguồn (source\_name/destination\_id); khi điểm tương đồng ngữ cảnh dưới ngưỡng an toàn, hệ thống phải trả lời minh bạch "Chưa có thông tin xác minh" (0% hallucination); bắt buộc PII redaction trước LLM và tuân thủ trần chi phí. | FastAPI / pgvector / LLM: Chặn câu trả lời không trích dẫn nguồn hoặc vượt trần chi phí LLM token. |

Hình 2 — Luồng Chuyển hướng Affiliate 4 Nhóm & Chia sẻ Hoa hồng (Chính sách OQ-024): Minh họa cổng FastAPI Redirect ký sub\_id & ẩn PII, bước chặn 100% self-click/spam, phân tách nguồn chung (PLATFORM\_DIRECT 100% TripMind) vs. lịch trình Người dẫn tour (GUIDE\_SHARED Last-Click 7 ngày: 35% HDV Thường / 45% Thổ địa xác thực trên Net Commission) đổ về Kafka affiliate\_click\_events và đối soát chu kỳ T+45 (ngưỡng rút 200.000 VND).Liên kết sơ đồ: [Mở sơ đồ 05-SRS-3.3-Affiliate-Revenue-Share-Flow.png](<https://drive.google.com/file/d/1gbIyne99Fah9E1d9UwEofznlPkKM8NN4/view?usp=drivesdk>)(Vị trí chèn ảnh trực tiếp từ Drive).

## 4\. Functional Requirements (23 Core DE, Traveler, Tour Guide, Finance & AI Requirements)

### Mọi yêu cầu chức năng dưới đây đều định nghĩa đầy đủ 17 thuộc tính chuẩn kiểm thử (ID, Name, Description, Priority, Scope, Primary Actor, Preconditions, Trigger, Main Flow, Alternative Flow, Exception Flow, Business Rules, Input, Output, Postconditions, Acceptance Criteria, Verification Method).

### 4.1. Ingestion & Event Streaming (FR-ING)

#### FR-ING-001 — Quản lý Danh mục Hành chính Việt Nam SCD Type 2 (34 tỉnh/thành, 2 cấp)

- Requirement ID: FR-ING-001

- Requirement Name: Nạp và cập nhật phiên bản cây đơn vị hành chính Việt Nam SCD Type 2 + Alias tên cũ

- Description: Hệ thống phải nạp, lưu trữ và cập nhật danh mục 34 đơn vị hành chính cấp tỉnh và các đơn vị cấp xã trực thuộc (Nghị quyết 202/2025/QH15, hiệu lực 01/07/2025) theo chuẩn SCD Type 2 cùng bảng ánh xạ tên cũ (63 tỉnh/huyện trước sáp nhập).

- Priority: Must-Have \| Scope: MVP

- Primary Actor: Data Engineer / Admin (ACT-001)

- Preconditions: Có nguồn dữ liệu GSO / OSM / GADM đã được kiểm duyệt giấy phép (tos\_approved = true theo BRL-ING-001).

- Trigger: Chạy Airflow DAG dag\_admin\_units\_sync khi khởi tạo hoặc khi Admin kích hoạt thủ công bản cập nhật địa giới mới.

- Main Flow:

1. Đọc dữ liệu hành chính mới vào Bronze Iceberg.

2. Kiểm tra tính toàn vẹn cây 2 cấp (PROVINCE\_CITY -\> COMMUNE\_WARD\_SPECIAL).

3. Chạy mô hình dbt SCD Type 2 đóng effective\_to bản cũ (is\_current = false), mở bản mới (is\_current = true), và sinh/cập nhật AdministrativeUnitAlias.

4. Đồng bộ bảng hiện hành sang PostgreSQL/PostGIS.

- Alternative Flow: Cập nhật cục bộ danh sách alias khi phát hiện biến thể cách viết tên địa phương.

- Exception Flow: Thiếu mã cấp tỉnh hoặc cây cha-con gãy -\> dừng DAG, giữ nguyên phiên bản hiện hành và cảnh báo Admin.

- Business Rules: BRL-TRN-005

- Input: Dataset GSO/GADM (unit\_code, name, level\_type, parent\_code, geometry, effective\_from, legal\_reference).

- Output: Bảng dim\_administrative\_unit (Iceberg + PostGIS) và administrative\_unit\_aliases.

- Postconditions: Mọi truy vấn tên mới lẫn tên cũ đều ánh xạ chính xác về đơn vị hiện hành mà không sửa code.

- Acceptance Criteria: Given bản cập nhật giả lập đổi tên 1 phường/xã thuộc tỉnh mới, When kích hoạt dag\_admin\_units\_sync, Then dim\_administrative\_unit giữ 2 dòng lịch sử (is\_current=false cho bản cũ, true cho bản mới) và tìm theo tên cũ vẫn trả đúng administrative\_unit\_id.

- Verification Method: Pytest + dbt test + DuckDB/PostGIS integration test.

#### FR-ING-002 — Thu thập Đa nguồn Tăng cường theo Watermark vào Bronze Iceberg

- Requirement ID: FR-ING-002

- Requirement Name: Incremental & Idempotent Multi-Source Ingestion vào MinIO Bronze Iceberg

- Description: Pipeline phải thu thập dữ liệu POI hợp pháp từ tối thiểu 3 nguồn (OSM, Wikidata/Wikipedia, Cổng du lịch công khai) dựa trên IngestionWatermark (chỉ nạp phần mới/thay đổi), ghi nguyên bản vào MinIO dưới định dạng Apache Iceberg phân vùng theo source\_name, province\_code, ingestion\_date.

- Priority: Must-Have \| Scope: MVP

- Primary Actor: Data Engineer / Admin (ACT-001), External Data Providers (ACT-004)

- Preconditions: DataSource có tos\_approved = true và is\_active = true.

- Trigger: Airflow DAG dag\_bronze\_ingestion\_incremental chạy theo lịch hoặc chạy backfill theo tham số (source, province\_code, date\_range).

- Main Flow:

1. Kiểm tra tos\_approved và đọc last\_watermark từ bảng IngestionWatermark.

2. Gọi API/Extract dữ liệu mới hơn last\_watermark kèm rate-limiter và checksum nội dung.

3. Merge/Append vào bảng bronze.raw\_poi\_events trên MinIO Iceberg kèm ingestion\_id, collected\_at, payload\_checksum.

4. Chỉ cập nhật last\_watermark và trạng thái PipelineRun = SUCCESS sau khi commit Iceberg thành công.

- Alternative Flow: Chế độ backfill theo province\_code đọc lại snapshot lịch sử mà không tạo bản ghi trùng nhờ khóa (source\_name, source\_record\_id, payload\_checksum).

- Exception Flow: Nguồn chưa duyệt ToS -\> chặn thực thi (BRL-ING-001); API timeout -\> retry exponential backoff, ghi PARTIAL/FAILED và giữ nguyên watermark cũ.

- Business Rules: BRL-ING-001, BRL-ING-002, BRL-TRN-001

- Input: DataSource config + last\_watermark + dữ liệu nguồn ngoài.

- Output: Bảng bronze.raw\_poi\_events (Iceberg trên MinIO) + PipelineRun + IngestionWatermark mới.

- Postconditions: Bronze lưu trữ nguyên bản bất biến, phân vùng chuẩn, sẵn sàng replay bất kỳ lúc nào.

- Acceptance Criteria: Given batch lần 1 nạp 100 POI và cập nhật watermark T1, When chạy lần 2 chỉ có 5 POI mới/sửa sau T1 (và chạy lại lần 2 bị replay), Then chỉ 5 bản ghi thay đổi được nạp mới và tổng số bản ghi không bị nhân đôi.

- Verification Method: Pytest + MinIO/Iceberg Testcontainers integration test.

#### FR-ING-003 — Event Streaming Thời gian thực qua Apache Kafka & Dead-Letter Queue

- Requirement ID: FR-ING-003

- Requirement Name: Thu nhận sự kiện POI Feedback & Search Telemetry qua Apache Kafka kèm DLQ

- Description: Hệ thống phải tiếp nhận sự kiện bất đồng bộ qua Apache Kafka trên các topic chuẩn (poi\_feedback\_events, search\_telemetry\_events, affiliate\_click\_events, pipeline\_trigger\_events), đồng bộ micro-batch vào Bronze Iceberg (bronze.stream\_poi\_feedback, bronze.stream\_search\_telemetry, bronze.stream\_affiliate\_clicks) và định tuyến thông điệp lỗi sang dlq\_events.

- Priority: Must-Have \| Scope: MVP

- Primary Actor: Traveler (ACT-002), Tour Guide (ACT-003), Data Engineer (ACT-001)

- Preconditions: Cụm Kafka hoạt động và FastAPI Producer/Airflow Consumer đã kết nối.

- Trigger: Khách du lịch / Người dẫn tour gửi báo cáo sai sót POI (đóng cửa, sai giờ/tọa độ) hoặc thực hiện tìm kiếm trên Gold Data API.

- Main Flow:

1. FastAPI redact PII và publish event có event\_id, event\_time, schema\_version lên Kafka topic tương ứng.

2. Kafka Consumer / Micro-batch job đọc theo batch offset commit an toàn, kiểm tra JSON Schema.

3. Ghi sự kiện hợp lệ vào bronze.stream\_poi\_feedback / bronze.stream\_search\_telemetry trên MinIO Iceberg.

- Alternative Flow: Event poi\_feedback\_events mức độ nghiêm trọng (báo đóng cửa vĩnh viễn) kích hoạt flag review cho Data Steward.

- Exception Flow: Message sai schema hoặc lỗi serialize quá 3 lần retry -\> đẩy sang topic dlq\_events kèm stacktrace/error reason để tránh nghẽn partition.

- Business Rules: BRL-ING-003, BRL-API-002

- Input: JSON events từ FastAPI API (feedback, search\_telemetry).

- Output: Bronze streaming Iceberg tables + Kafka dlq\_events (nếu lỗi).

- Postconditions: 100% sự kiện hợp lệ vào Bronze không mất mát; lỗi được cô lập vào DLQ.

- Acceptance Criteria: Given gửi 10 poi\_feedback\_events hợp lệ và 2 message hỏng schema vào Kafka, When consumer chạy micro-batch, Then đúng 10 bản ghi vào Bronze Iceberg và đúng 2 bản ghi nằm trong dlq\_events.

- Verification Method: Pytest + Kafka Testcontainers integration test.

### 4.2. Transformation, Data Quality & Analytical Warehouse (FR-TRN)

#### FR-TRN-001 — Chuẩn hóa Silver, Không gian & Khử trùng Đa nguồn (DuckDB)

- Requirement ID: FR-TRN-001

- Requirement Name: Làm sạch UTF-8, Spatial Join 2 cấp và Khử trùng lặp đa nguồn bằng DuckDB

- Description: Tầng Silver (Python + DuckDB) phải đọc dữ liệu mới từ Bronze Iceberg, chuẩn hóa tiếng Việt UTF-8, kiểm tra tọa độ WGS84, thực hiện Spatial Join gán administrative\_unit\_id (SCD2), khử trùng đa nguồn bằng khoảng cách không gian + fuzzy string matching, và sinh DestinationAlias + DestinationSourceMapping.

- Priority: Must-Have \| Scope: MVP

- Primary Actor: Data Engineer / Admin (ACT-001)

- Preconditions: Batch Bronze Iceberg và dim\_administrative\_unit sẵn sàng.

- Trigger: Airflow DAG dag\_silver\_transform\_dq chạy sau bước Bronze.

- Main Flow:

1. Đọc delta từ Bronze Iceberg theo pipeline\_run\_id bằng DuckDB.

2. Chuẩn hóa tên có dấu/không dấu, phân loại 5 nhóm du lịch chuẩn (BEACH, MOUNTAIN, CULTURE, FOOD, ENTERTAINMENT), chuẩn hóa opening\_hours và giá vé VND (nếu có; thiếu giữ NULL).

3. Dùng DuckDB Spatial Join (ST\_Within / ST\_DWithin) gán administrative\_unit\_id theo ranh giới 34 tỉnh/xã.

4. Gom cụm bản ghi trùng đa nguồn (khoảng cách \<= 150m + độ tương đồng tên \>= 0.82), chọn bản ghi đầy đủ nhất làm Golden Record, lưu tên phụ vào silver.destination\_aliases và ánh xạ mọi nguồn đóng góp vào silver.destination\_source\_mappings.

- Alternative Flow: Bản ghi thiếu thuộc tính phụ (opening\_hours, ticket\_price) vẫn đi qua với verification\_status = UNVERIFIED và điểm DQ phản ánh đúng độ thiếu.

- Exception Flow: Lỗi parse tọa độ ngoài biên giới VN -\> chuyển cho bước DQ Gate đưa vào Quarantine.

- Business Rules: BRL-TRN-001, BRL-TRN-003, BRL-TRN-004

- Input: bronze.raw\_poi\_events + dim\_administrative\_unit.

- Output: silver.destinations, silver.destination\_aliases, silver.destination\_source\_mappings trên Iceberg.

- Postconditions: Dữ liệu Silver sạch, hợp nhất đa nguồn, tỷ lệ trùng \< 2%.

- Acceptance Criteria: Given 2 bản ghi cùng 1 bãi biển từ OSM và Wikidata lệch tên nhẹ và lệch 45m tọa độ, When chạy dag\_silver\_transform\_dq, Then hợp nhất thành 1 Golden Record trong silver.destinations, giữ 2 tên ở destination\_aliases và 2 dòng nguồn ở destination\_source\_mappings.

- Verification Method: Pytest + DuckDB spatial deduplication unit/integration tests.

#### FR-TRN-002 — Data Contracts, Great Expectations DQ Gates & Quarantine

- Requirement ID: FR-TRN-002

- Requirement Name: Kiểm định tự động Data Contracts & Chất lượng dữ liệu (Great Expectations)

- Description: Mọi luồng chuyển từ Bronze -\> Silver và Silver -\> Gold phải đi qua bộ kiểm định Great Expectations kiểm tra Schema Compatibility, tọa độ hợp lệ trong lãnh thổ Việt Nam, không null các trường khóa, tính data\_quality\_score (0–100) và cách ly bản ghi vi phạm sang bảng quarantine.poi\_quarantine trên Iceberg.

- Priority: Must-Have \| Scope: MVP

- Primary Actor: Data Engineer / Admin (ACT-001)

- Preconditions: Expectation Suites và YAML Data Contracts được định nghĩa cho Bronze/Silver/Gold.

- Trigger: Tự động chạy trong DAG dag\_silver\_transform\_dq trước khi ghi Gold.

- Main Flow:

1. Kiểm tra Schema Contract đầu vào (tên cột, kiểu dữ liệu, trường bắt buộc).

2. Chạy Great Expectations suite kiểm tra tọa độ (lat ∈ \[8.0, 23.5\], lng ∈ \[102.0, 110.0\]), source IS NOT NULL, updated\_at IS NOT NULL, độ phủ hợp lệ.

3. Tính data\_quality\_score (0..100) cho từng bản ghi đạt chuẩn.

4. Tách bản ghi lỗi mức row sang quarantine.poi\_quarantine kèm failure\_reason, pipeline\_run\_id, raw\_payload.

- Alternative Flow: Data Steward sửa/duyệt lại bản ghi từ Quarantine và kích hoạt replay ở lần chạy sau.

- Exception Flow: Phát hiện Breaking Schema Change hoặc tỷ lệ lỗi batch vượt ngưỡng an toàn (ví dụ \> 30%) -\> dừng DAG (FAILED), chặn cập nhật Gold và giữ nguyên Gold hiện hành.

- Business Rules: BRL-TRN-002, BRL-TRN-003

- Input: Batch dữ liệu Silver candidate + Expectation Suites.

- Output: DataQualityRun metrics + bản ghi hợp lệ sang Gold + quarantine.poi\_quarantine Iceberg table.

- Postconditions: 0 bản ghi sai tọa độ hoặc thiếu source lọt lên Gold.

- Acceptance Criteria: Given batch gồm 10 POI sạch, 2 POI thiếu tọa độ và 1 file thử nghiệm đổi tên cột bắt buộc (breaking change), When chạy DQ Gate, Then 2 POI lỗi vào Quarantine, 10 POI sạch đạt score, và file breaking change kích hoạt dừng DAG bảo vệ Gold.

- Verification Method: Pytest + Great Expectations validation tests.

#### FR-TRN-003 — Gold Analytical Data Warehouse (dbt Star Schema) & Iceberg Time Travel

- Requirement ID: FR-TRN-003

- Requirement Name: Mô hình hóa Gold Star Schema bằng dbt & Hỗ trợ Iceberg Time Travel

- Description: Tầng Gold phải sử dụng dbt xây dựng mô hình kho dữ liệu phân tích dạng Star Schema lưu trên MinIO Iceberg / DuckDB (dim\_administrative\_unit, dim\_destination, dim\_data\_source, dim\_date, dim\_affiliate\_partner, fct\_poi\_snapshot\_daily, fct\_provincial\_coverage, fct\_data\_quality\_run, fct\_search\_demand\_daily, fct\_affiliate\_attribution\_daily), kèm dbt schema tests và hỗ trợ truy vấn/khôi phục theo Iceberg Snapshot (Time Travel).

- Priority: Must-Have \| Scope: MVP

- Primary Actor: Data Analyst (ACT-002), Data Engineer (ACT-001)

- Preconditions: Tầng Silver Iceberg đã vượt qua DQ Gate.

- Trigger: Airflow DAG dag\_dbt\_gold\_marts chạy tự động sau dag\_silver\_transform\_dq.

- Main Flow:

1. dbt run cập nhật incremental các bảng dim\_\* và fct\_\* trên tầng Gold.

2. dbt test kiểm tra unique, not\_null, relationships (toàn vẹn khóa ngoại Star Schema) và accepted\_values.

3. Ghi snapshot metadata vào Iceberg cho phép truy vấn lịch sử tại bất kỳ snapshot\_id / timestamp nào.

- Alternative Flow: Rollback/Time Travel Gold về snapshot trước đó nếu phát hiện sai sót nghiệp vụ sau khi phát hành.

- Exception Flow: dbt test thất bại -\> dừng bước publish báo cáo & PostGIS sync, cảnh báo Data Engineer.

- Business Rules: BRL-TRN-001, BRL-TRN-005, BRL-OBS-001

- Input: silver.\* Iceberg tables + bronze.stream\_search\_telemetry + bronze.stream\_affiliate\_clicks.

- Output: Gold Star Schema tables (dim\_\*, fct\_\*) + dbt test results + Iceberg snapshots.

- Postconditions: Kho dữ liệu phân tích nhất quán 100%, truy vấn BI theo 34 tỉnh tức thì.

- Acceptance Criteria: Given dữ liệu Silver của 5 tỉnh và 20 sự kiện tìm kiếm từ Kafka, When chạy dbt run && dbt test, Then toàn bộ bảng dim\_\*/fct\_\* cập nhật đúng số liệu, 100% dbt tests pass và truy vấn Iceberg time travel về snapshot cũ hoạt động chính xác.

- Verification Method: dbt test + Pytest Iceberg snapshot verification.

### 4.3. Orchestration, Data Lineage & Observability (FR-OBS)

#### FR-OBS-001 — Điều phối Pipeline & Backfill với Apache Airflow

- Requirement ID: FR-OBS-001

- Requirement Name: Quản lý DAGs, Phụ thuộc, Retry và Backfill/Replay trên Apache Airflow

- Description: Toàn bộ luồng DE (Admin SCD2, Bronze Incremental, Kafka Micro-batch, Silver/DQ, Gold dbt Marts, PostGIS Serving Sync) phải được định nghĩa dưới dạng Airflow DAGs có quản lý dependency, retry có backoff, SLA timeout và hỗ trợ trigger backfill theo ngày/tỉnh.

- Priority: Must-Have \| Scope: MVP

- Primary Actor: Data Engineer / Admin (ACT-001)

- Preconditions: Airflow Scheduler/Worker kết nối được tới MinIO, Kafka, DuckDB và PostGIS.

- Trigger: Lịch cron cấu hình hoặc kích hoạt thủ công / backfill qua Airflow UI/API.

- Main Flow: Scheduler chạy tuần tự DAG theo dependency, ghi nhận trạng thái từng task vào PipelineRun.

- Alternative Flow: Backfill lại một khoảng ngày lịch sử hoặc chạy lại từ bước Silver mà không cần crawl lại nguồn ngoài.

- Exception Flow: Task lỗi quá số lần retry -\> đánh dấu FAILED, kích hoạt on\_failure\_callback ghi cảnh báo SystemAlert.

- Business Rules: BRL-ING-002, BRL-TRN-001

- Input: Airflow DAG definitions + tham số run (execution\_date, province\_code?).

- Output: Trạng thái PipelineRun, logs và SystemAlert nếu lỗi.

- Postconditions: Vận hành pipeline tự động hóa, minh bạch và tái lập được.

- Acceptance Criteria: Given 1 DAG hoàn chỉnh từ Bronze -\> Silver -\> Gold, When trigger chạy E2E và thử retry một task giả lập lỗi mạng 1 lần, Then task tự retry thành công và ghi đủ lịch sử trong PipelineRun.

- Verification Method: Airflow DAG integrity test (Pytest) + E2E DAG run verification.

#### FR-OBS-002 — Truy vết Data Lineage Đầu-Cuối & Theo dõi Freshness (STALE)

- Requirement ID: FR-OBS-002

- Requirement Name: Ghi nhận Data Lineage đa tầng và gắn cờ Freshness SLA (STALE)

- Description: Hệ thống phải lưu trữ bản ghi lineage (DataLineageRecord / OpenLineage-compatible metadata) cho phép truy vết bất kỳ POI nào ở Gold/PostGIS ngược về các bản ghi Silver, Bronze gốc và nguồn đóng góp (DestinationSourceMapping), đồng thời tự động gắn cờ is\_stale = true khi vượt ngưỡng tuổi dữ liệu (OQ-010).

- Priority: Must-Have \| Scope: MVP

- Primary Actor: Data Engineer (ACT-001), B2B API Consumer (ACT-002)

- Preconditions: Pipeline Bronze -\> Silver -\> Gold đính kèm pipeline\_run\_id, source\_record\_id, collected\_at.

- Trigger: Mỗi lần hoàn tất dag\_dbt\_gold\_marts hoặc job kiểm tra freshness định kỳ.

- Main Flow: Ghi bảng lineage kết nối bronze\_object\_uri -\> silver\_record\_id -\> gold\_destination\_id; quét updated\_at cập nhật cờ is\_stale.

- Alternative Flow: Truy vấn API lineage theo destination\_id trả cây nguồn gốc đầy đủ.

- Exception Flow: Bản ghi thiếu lineage metadata -\> từ chối publish lên Gold (BRL-TRN-001).

- Business Rules: BRL-TRN-004, BRL-OBS-001

- Input: Metadata từ Bronze/Silver/Gold runs + freshness\_sla\_days.

- Output: DataLineageRecord + cờ is\_stale trên Gold/PostGIS.

- Postconditions: 100% bản ghi Gold có lineage đầy đủ và trạng thái freshness chính xác.

- Acceptance Criteria: Given 1 POI Gold hợp nhất từ 2 nguồn với updated\_at cũ hơn SLA, When chạy bước freshness & truy vấn lineage API, Then POI mang cờ is\_stale = true và trả đủ cả 2 bronze\_object\_uri gốc.

- Verification Method: Pytest lineage & freshness integration test.

#### FR-OBS-003 — Báo cáo Độ phủ 34 Tỉnh/Thành & Cảnh báo Volume Anomaly

- Requirement ID: FR-OBS-003

- Requirement Name: Tổng hợp Coverage Scorecard 34 tỉnh và Phát hiện Bất thường Khối lượng

- Description: Từ bảng fct\_provincial\_coverage trên Gold (dbt), hệ thống phải xuất báo cáo độ phủ cho đủ 34 tỉnh/thành (tổng POI, % có giờ mở cửa, % có giá vé, % STALE, avg\_dq\_score) và kiểm tra biến động bất thường (volume\_drop \> ngưỡng) trước khi đồng bộ PostGIS.

- Priority: Must-Have \| Scope: MVP

- Primary Actor: Data Engineer (ACT-001), Data Analyst (ACT-002)

- Preconditions: fct\_provincial\_coverage đã cập nhật.

- Trigger: Kết thúc dag\_dbt\_gold\_marts.

- Main Flow: Tính toán chỉ số 34 tỉnh; so sánh tổng số POI hợp lệ với snapshot trước; nếu đạt ngưỡng an toàn mới cho phép bước dag\_gold\_serving\_sync chạy.

- Alternative Flow: Admin xem báo cáo độ phủ theo từng tỉnh hoặc xuất CSV/Parquet.

- Exception Flow: Phát hiện sụt giảm \> 20% số POI của một tỉnh không rõ lý do -\> chặn sync PostGIS và phát SystemAlert (VOLUME\_ANOMALY).

- Business Rules: BRL-OBS-001

- Input: fct\_provincial\_coverage snapshot hiện tại vs. snapshot liền trước.

- Output: Bảng scorecard 34 tỉnh + SystemAlert nếu anomaly.

- Postconditions: Ngăn chặn sự cố xóa nhầm dữ liệu hàng loạt tràn sang API phục vụ.

- Acceptance Criteria: Given một lần chạy Silver giả lập làm mất 50% POI của Đà Nẵng, When kiểm tra anomaly gate, Then pipeline phát hiện VOLUME\_ANOMALY, chặn sync đè sang PostGIS và bảo toàn dữ liệu cũ.

- Verification Method: Pytest anomaly gate test.

### 4.4. Gold Data API Serving & Thin AI Consumer (FR-API)

#### FR-API-001 — Đồng bộ Nguyên tử Gold Iceberg sang PostgreSQL/PostGIS

- Requirement ID: FR-API-001

- Requirement Name: Atomic Upsert Gold Data sang PostgreSQL/PostGIS & Cache Invalidation

- Description: DAG dag\_gold\_serving\_sync phải đồng bộ nguyên tử các bảng phục vụ (destinations, destination\_aliases, destination\_source\_mappings, administrative\_units) từ Gold Iceberg sang PostgreSQL/PostGIS có chỉ mục GiST + trigram/FTS và vô hiệu hóa cache Redis liên quan.

- Priority: Must-Have \| Scope: MVP

- Primary Actor: Data Engineer (ACT-001)

- Preconditions: dbt test và Anomaly Gate ở Gold đã PASS.

- Trigger: Hoàn tất FR-OBS-003.

- Main Flow: Nạp bảng staging trong PostgreSQL -\> thực thi MERGE/UPSERT nguyên tử trong 1 transaction -\> cập nhật location GEOGRAPHY(Point, 4326) -\> xóa cache keys liên quan trên Redis.

- Alternative Flow: Chỉ đồng bộ delta các bản ghi thay đổi theo pipeline\_run\_id.

- Exception Flow: Lỗi DB giữa chừng -\> rollback 100%, giữ nguyên trạng thái PostGIS cũ.

- Business Rules: BRL-API-001

- Input: gold.dim\_destination, gold.dim\_administrative\_unit, aliases & source mappings.

- Output: Dữ liệu mới nhất trên PostgreSQL/PostGIS sẵn sàng truy vấn CRUD/Tìm kiếm từ khóa P95 \< 300 ms; BBox/Radius P95 \< 500 ms.

- Postconditions: Zero-downtime serving sync.

- Acceptance Criteria: Given 500 POI mới/cập nhật ở Gold Iceberg và 1 lỗi giả lập ở cuối transaction, When sync chạy, Then lần lỗi rollback toàn bộ không nửa vời; lần hợp lệ upsert đủ 500 POI và xóa cache Redis.

- Verification Method: Pytest + PostGIS/Redis integration test.

#### FR-API-002 — Gold Data REST API (Spatial Search, Alias Resolution & Provenance)

- Requirement ID: FR-API-002

- Requirement Name: Cung cấp REST API truy vấn điểm đến toàn quốc, không gian PostGIS, Attribution & Lineage metadata

- Description: Dịch vụ FastAPI phải cung cấp các endpoint phục vụ ứng dụng Khách du lịch và Người dẫn tour để tìm kiếm POI toàn quốc (theo từ khóa có/không dấu, tên tỉnh mới hoặc tên tỉnh/huyện cũ, 5 loại hình), truy vấn bán kính/bounding box (ST\_DWithin / ST\_Intersects), xem chi tiết kèm source/updated\_at/data\_quality\_score/is\_stale/verification\_status, duy trì nhãn redistribution\_policy nội bộ, xem lịch sử lineage và báo cáo độ phủ 34 tỉnh.

- Priority: Must-Have \| Scope: MVP

- Primary Actor: Khách du lịch (ACT-002), Người dẫn tour (ACT-003)

- Preconditions: PostgreSQL/PostGIS đã có dữ liệu Gold và GiST/trigram index.

- Trigger: Request HTTPS GET /api/v1/destinations..., GET /api/v1/analytics/coverage, GET /api/v1/destinations/{id}/lineage.

- Main Flow: Kiểm tra xác thực/rate-limit -\> kiểm tra chính sách redistribution\_policy của tier -\> kiểm tra cache Redis -\> truy vấn PostGIS -\> trả JSON chuẩn kèm provenance, attribution và nhãn bản quyền minh bạch (NULL + UNVERIFIED cho thuộc tính thiếu) -\> phát search\_telemetry\_events bất đồng bộ sang Kafka (đã loại PII).

- Alternative Flow: Tìm theo tên tỉnh cũ (ví dụ "Quảng Nam" hoặc tên huyện cũ) tự động resolve qua administrative\_unit\_aliases.

- Exception Flow: Tham số tọa độ/bán kính sai -\> trả 400 Bad Request theo RFC 7807.

- Business Rules: BRL-TRN-003, BRL-TRN-005, BRL-API-002

- Input: Query params (q, admin\_unit, category, lat, lng, radius\_km, bbox, min\_dq\_score).

- Output: Paginated JSON DTO kèm provenance, DQ score và metadata hành chính.

- Postconditions: API trả kết quả chính xác, minh bạch nguồn và đẩy telemetry vào Kafka.

- Acceptance Criteria: Given từ khóa "Hội An" hoặc tên tỉnh cũ và truy vấn bán kính 5km, When gọi Gold Data API, Then resolve đúng đơn vị hành chính mới sau sáp nhập, trả POI theo khoảng cách tăng dần với CRUD/search P95 \< 300 ms và không gian P95 \< 500 ms, đính kèm redistribution\_policy và phát 1 event không chứa PII sang Kafka.

- Verification Method: Pytest FastAPI + PostGIS + Redis integration test.

#### FR-API-003 — Xác thực JWT, Phân quyền RBAC (Traveler / Tour Guide / Admin) & Gửi Feedback vào Kafka

- Requirement ID: FR-API-003

- Requirement Name: Quản lý Xác thực (JWT), Phân quyền RBAC (Traveler / Tour Guide / Admin) & Gửi POI Feedback vào Kafka

- Description: FastAPI phải hỗ trợ đăng ký/đăng nhập (Email/Password -\> JWT lưu phiên Redis) phân quyền theo 3 vai trò (TRAVELER, TOUR\_GUIDE, ADMIN), áp dụng rate-limit Redis, và cung cấp endpoint POST /api/v1/destinations/{id}/feedback đẩy sự kiện đóng góp/sai sót vào Kafka topic poi\_feedback\_events (đã loại PII).

- Priority: Must-Have \| Scope: MVP

- Primary Actor: Khách du lịch (ACT-002), Người dẫn tour (ACT-003), Admin (ACT-001)

- Preconditions: Redis và Kafka đang hoạt động.

- Trigger: Đăng nhập, gọi B2B endpoint bằng API Key, hoặc gửi feedback sai giờ mở cửa/đóng cửa.

- Main Flow: Validate JWT/API Key trên Redis -\> kiểm tra quota/rate-limit -\> thực thi endpoint hoặc redact PII rồi gửi feedback event lên Kafka.

- Alternative Flow: Admin thu hồi X-API-Key tức thì trên DB + Redis.

- Exception Flow: Key sai/thu hồi -\> 401/403; vượt rate limit -\> 429 Too Many Requests.

- Business Rules: BRL-ING-003, BRL-API-002

- Input: Credentials / X-API-Key / Feedback payload (destination\_id, issue\_type, note).

- Output: Token/Key hợp lệ hoặc 202 Accepted khi event vào Kafka.

- Postconditions: Bảo mật truy cập B2B và khép kín vòng phản hồi dữ liệu từ người dùng về Lakehouse.

- Acceptance Criteria: Given X-API-Key hợp lệ có rate-limit 10 req/min, When gọi lần thứ 11 hoặc gửi feedback POI, Then lần 11 trả 429 và feedback trả 202 xuất hiện trên topic poi\_feedback\_events.

- Verification Method: Pytest RBAC, rate-limit & Kafka producer test.

#### FR-API-004 — AI Travel Planner (0% Hallucination), Plan B, Gợi ý Giờ tự do & User Trips/Route Builder

- Requirement ID: FR-API-004

- Requirement Name: AI Travel Planner (0% Hallucination), Nút Chữa cháy Plan B, Gợi ý Thời gian tự do & Trình tạo Tuyến đi Cá nhân (User Trips & Route)

- Description: Cung cấp trình lập lịch trình AI mỏng trên FastAPI (Gemini 2.5 Flash / GPT-4o-mini) gọi 7 tool xác thực trên Gold DB và định tuyến Valhalla (CAR, MOTORCYCLE, WALKING), hỗ trợ nút "Chữa cháy" đổi điểm Plan B nhanh trong bán kính gần khi gặp mưa/quá tải, gợi ý lấp khoảng thời gian tự do quanh khu lưu trú, cache lịch trình phổ biến để tối ưu chi phí LLM, lưu tối đa 2 bản nháp và tạo ShareLink read-only cơ bản. Đồng thời, FastAPI cung cấp nhóm endpoint User Trips & Route (POST /api/v1/trips, GET /api/v1/trips, GET /api/v1/trips/{id}, PATCH /api/v1/trips/{id}, PUT /api/v1/trips/{id}/stops) cho phép TRAVELER / TOUR\_GUIDE tự tạo mới chuyến đi cá nhân, chọn/thêm/xóa/sắp xếp thứ tự các điểm dừng xác thực từ Gold DB và tính toán tuyến đường thực tế qua Valhalla (CAR, MOTORCYCLE, WALKING), hoạt động song song với AI Planner và nút Plan B.

- Priority: Should-Have \| Scope: MVP (Thin Consumer)

- Primary Actor: Khách du lịch (ACT-002), Người dẫn tour (ACT-003)

- Preconditions: Gold PostGIS có dữ liệu và Valhalla routing engine sẵn sàng; biến môi trường đặt trần chi phí LLM.

- Trigger: Người dùng gửi prompt lập lịch trình hoặc mở ShareLink demo.

- Main Flow:

1. Redact PII khỏi prompt và ngữ cảnh.

2. AI Orchestrator gọi chuỗi tool (search\_destinations, get\_place\_details, get\_route, check\_opening\_hours, build\_itinerary, validate\_itinerary, estimate\_reference\_cost) tối đa 8 vòng lặp.

3. Hậu kiểm mọi destination\_id tồn tại trong Gold DB và gắn source/updated\_at/verification\_status.

4. Lưu tối đa 2 bản nháp demo hoặc cho phép xem qua ShareLink read-only (128-bit token hash, có hạn dùng); đối với luồng tự tạo chuyến đi, hệ thống lưu trữ chuyến đi trong itinerary\_clones\_and\_live và cập nhật danh sách điểm dừng qua PUT /api/v1/trips/{id}/stops kết hợp gọi Valhalla tính khoảng cách/thời gian di chuyển.

- Alternative Flow: Nếu External LLM hoặc Valhalla gián đoạn, trả cảnh báo có cấu trúc (ROUTING\_UNAVAILABLE / AI\_UNAVAILABLE) mà không crash API Gold Data.

- Exception Flow: Vượt quá 8 tool loops hoặc vượt trần chi phí LLM -\> ngắt an toàn và ghi LlmUsageMetric.

- Business Rules: BRL-API-002, BRL-APP-001

- Input: Prompt tự nhiên + phương tiện di chuyển + ngày đi.

- Output: Lịch trình đề xuất PROPOSED có kiểm chứng khả thi + LlmUsageMetric.

- Postconditions: Chứng minh dữ liệu từ Lakehouse Gold ngăn chặn 100% AI hallucination.

- Acceptance Criteria: Given prompt lập lịch trình 2 ngày tại 1 tỉnh có dữ liệu Gold, When chạy AI Planner, Then 100% địa điểm trong kết quả tồn tại ở Gold DB kèm source/updated\_at, khoảng cách do Valhalla tính, và có LlmUsageMetric không chứa PII. Khi TRAVELER gọi POST /api/v1/trips, cập nhật thông tin qua PATCH /api/v1/trips/{id} và sắp xếp danh sách điểm dừng qua PUT /api/v1/trips/{id}/stops, mọi destination\_id phải được kiểm chứng tồn tại trong Gold DB và hệ thống trả về lộ trình + thời gian di chuyển từ Valhalla.

- Verification Method: Pytest mocked & evaluation suite + adversarial hallucination test.

#### FR-API-005 — Hệ thống Liên kết Affiliate 4 nhóm dịch vụ & Phân bổ Chia sẻ Hoa hồng Người dẫn tour

- Requirement ID:FR-API-005

- Requirement Name: Quản lý Liên kết Affiliate 4 nhóm dịch vụ (Non-OTA), Tracking Chuyển hướng & Phân bổ Hoa hồng

- Description: Dịch vụ FastAPI cung cấp API liên kết Affiliate 4 nhóm dịch vụ (Khách sạn/Lưu trú, Chỗ ăn uống, Chỗ chơi/Vé tham quan, Di chuyển), cổng chuyển hướng GET /api/v1/affiliate/redirect ký nhận sub\_id đẩy sự kiện affiliate\_click\_events lên Kafka. Phân bổ hoa hồng tính trên Net Commission: 100% Nền tảng cho PLATFORM\_DIRECT; chia 35% HDV Thường / 45% Thổ địa xác thực cho GUIDE\_SHARED theo cơ chế Last-Click trong cửa sổ 7 ngày. Đối soát T+45 ngày (ngưỡng rút 200.000 VND) và loại trừ 100% self-click.

- Priority:Must-Have \| Scope:MVP

- Primary Actor:Traveler (ACT-002), Tour Guide (ACT-003)

- Business Rules:BRL-AFF-001, BRL-AFF-002

- Acceptance Criteria:Given khách du lịch click link khách sạn từ lịch trình clone của Người dẫn tour G1, When thực hiện redirect, Then URL đối tác nhận đúng sub\_id, 1 event Kafka affiliate\_click\_events được phát mang attribution\_type = GUIDE\_SHARED và creator\_guide\_id = G1; nếu G1 tự click link thì hệ thống ghi nhận nhưng không tính hoa hồng.

#### FR-API-006 — Tour Guide Hub: Lịch trình Thổ địa, Lịch trình Sống (Live Itinerary), Nhắc đoàn & Thuê HDV chặng ngắn

- Requirement ID:FR-API-006

- Requirement Name: Quản trị Mẫu Lịch trình Thổ địa, Đồng bộ Lịch trình sống & Kết nối Micro-tour

- Description: Cung cấp API cho Người dẫn tour tạo/xuất bản "Lịch trình thổ địa" chuẩn hóa, hỗ trợ du khách nhân bản (clone) gắn creator\_guide\_id; cung cấp chế độ "Lịch trình sống" (Live Itinerary) cho phép đổi Plan B một chạm đồng bộ tới du khách theo dõi kèm ghim cổng đón xe và nhắc giờ tập trung; tính điểm & cấp huy hiệu "Thổ địa xác thực"; và tiếp nhận yêu cầu thuê HDV chặng ngắn (Micro-tour inquiry, Non-OTA).

- Priority:Must-Have \| Scope:MVP

- Primary Actor:Tour Guide / Local Guide (ACT-003)

- Business Rules:BRL-GUIDE-001

- Acceptance Criteria:Given Người dẫn tour đổi điểm dừng từ ngoài trời sang bảo tàng (Plan B) trên Lịch trình sống, When gọi API cập nhật, Then phiên bản lịch trình tăng lên và khách đang mở link chia sẻ nhận thông báo cập nhật điểm hẹn mới tức thì.

### 4.5. Thin Web Portal (FR-UI)

#### FR-UI-001 — Data Observability & 34-Province Coverage Dashboard (Next.js)

- Requirement ID: FR-UI-001

- Requirement Name: Giao diện giám sát Pipeline, Độ phủ 34 Tỉnh, Data Quality & Quarantine

- Description: Giao diện Web (Next.js) cung cấp trang Data Portal hiển thị bản đồ/bảng độ phủ POI của đủ 34 tỉnh/thành Việt Nam (fct\_provincial\_coverage), biểu đồ xu hướng tìm kiếm (fct\_search\_demand\_daily), thống kê phân bổ click Affiliate theo 4 nhóm dịch vụ/tỉnh (fct\_affiliate\_attribution\_daily), lịch sử chạy Airflow/DQ, cây Data Lineage và hàng đợi Quarantine/Feedback cho Data Engineer duyệt.

- Priority: Must-Have \| Scope: MVP (Thin UI)

- Primary Actor: Data Engineer / Admin (ACT-001), Data Analyst (ACT-002)

- Preconditions: FastAPI Gold Data & Observability APIs hoạt động.

- Trigger: Truy cập phân hệ /data-portal trên Web App.

- Main Flow: Gọi API lấy scorecard 34 tỉnh, drill-down từng tỉnh xem thiếu thuộc tính, kiểm tra tỷ lệ STALE và xem chi tiết bản ghi Quarantine/Feedback.

- Alternative Flow: Lọc theo nguồn dữ liệu (OSM, Wikidata, Tourism Portal).

- Exception Flow: API lỗi -\> hiển thị thông báo rõ ràng kèm nút tải lại.

- Business Rules: BRL-OBS-001, BRL-TRN-004

- Input: Tương tác lọc tỉnh/nguồn/thời gian trên UI.

- Output: Biểu đồ độ phủ, bảng lineage và danh sách Quarantine trực quan.

- Postconditions: Minh bạch toàn bộ chất lượng và nguồn gốc dữ liệu nền tảng.

- Acceptance Criteria: Given Gold Marts đã có dữ liệu 34 tỉnh, When mở /data-portal, Then hiển thị đủ bảng xếp hạng 34 tỉnh, tỷ lệ thiếu giờ mở cửa/giá vé và xem được lineage ngược về Bronze của bất kỳ POI nào.

- Verification Method: Frontend E2E smoke test.

#### FR-UI-002 — Thin Discovery Map, AI Travel Demo & Feedback Form (Next.js)

- Requirement ID: FR-UI-002

- Requirement Name: Giao diện Khách du lịch — Bản đồ Gợi ý địa điểm, AI Planner, Plan B, Affiliate 4 nhóm & Xem Offline cơ bản

- Description: Giao diện người dùng cuối mỏng tích hợp MapLibre GL JS cho phép tìm kiếm POI (cả tên mới và tên cũ), xem chi tiết nguồn & điểm chất lượng, gửi feedback POI vào Kafka, trải nghiệm AI Planner 0% hallucination với nút Chữa cháy Plan B khi trời mưa/mệt, gợi ý thời gian tự do quanh khu lưu trú, hiển thị nút đặt Affiliate 4 nhóm minh bạch ("Liên kết đối tác"), cho phép nhân bản lịch trình thổ địa, gửi yêu cầu thuê lẻ HDV và lưu xem offline cơ bản khi yếu sóng.

- Priority: Should-Have \| Scope: MVP (Thin UI)

- Primary Actor: Khách du lịch (ACT-002), Người dẫn tour (ACT-003)

- Preconditions: Gold Data API và AI Demo API hoạt động.

- Trigger: Người dùng tìm kiếm điểm đến hoặc mở khung AI Planner Demo.

- Main Flow: Tìm kiếm -\> xem marker MapLibre -\> mở chi tiết nguồn & điểm chất lượng -\> gửi feedback hoặc tạo lịch trình demo -\> chia sẻ ShareLink read-only.

- Alternative Flow: Chỉnh sửa thủ công thứ tự điểm dừng nếu AI đang bảo trì.

- Exception Flow: Dữ liệu thiếu giá vé/giờ mở cửa -\> hiển thị nhãn "Chưa có dữ liệu xác minh" rõ ràng.

- Business Rules: BRL-APP-001, BRL-AFF-001

- Input: Từ khóa tìm kiếm / Feedback / Prompt AI demo.

- Output: Bản đồ tương tác, thẻ POI minh bạch nguồn và lịch trình mẫu.

- Postconditions: Chứng minh luồng E2E từ Lakehouse Gold tới trải nghiệm người dùng.

- Acceptance Criteria: Given người dùng tìm kiếm theo tên tỉnh cũ và gửi 1 báo cáo sai giờ mở cửa, When thao tác trên UI, Then bản đồ zoom đúng địa phương mới, hiển thị source/data\_quality\_score và thông báo feedback đã ghi nhận (202 vào Kafka).

- Verification Method: Frontend E2E smoke test.

#### FR-UI-003 — Guide Studio & Commission Dashboard cho Người dẫn tour (Next.js)

- Requirement ID:FR-UI-003

- Requirement Name: Giao diện Guide Studio: Tạo Mẫu Lịch trình, Điều phối Lịch trình sống & Theo dõi Hoa hồng

- Description: Giao diện Web dành riêng cho Người dẫn tour / Thổ địa hỗ trợ: (1) Tạo và xuất bản "Lịch trình thổ địa", (2) Màn hình điều phối "Lịch trình sống" (Live Tour) đổi Plan B một chạm, ghim cổng đón xe, gửi nhắc giờ tập trung, (3) Quản lý yêu cầu thuê HDV chặng ngắn (Micro-tour), (4) Huy hiệu Thổ địa xác thực và (5) Bảng theo dõi lượt click/doanh thu chia sẻ hoa hồng Affiliate minh bạch.

- Priority:Must-Have \| Scope:MVP

- Primary Actor:Tour Guide / Local Guide (ACT-003)

- Acceptance Criteria:Given Người dẫn tour đăng nhập phân hệ /guide/studio, When xem Dashboard hoa hồng, Then hiển thị chi tiết số lượt click theo 4 nhóm dịch vụ từ các lịch trình do mình tạo và số tiền hoa hồng dự kiến được chia sẻ.

#### FR-FIN-001 — Quản lý Ngân sách Chuyến đi VND (M6: 4 Nhóm Chi phí & Cảnh báo Vượt hạn mức)

- Requirement ID:FR-FIN-001

- Requirement Name: Thiết lập Ngân sách Dự toán, Theo dõi Chi phí Thực tế theo 4 Nhóm VND & Cảnh báo Ngưỡng

- Description: FastAPI cung cấp API cho Khách du lịch thiết lập hạn mức ngân sách VND cho chuyến đi phân theo 4 nhóm dịch vụ: Lưu trú (ACCOMMODATION), Ăn uống (FOOD), Tham quan/Vui chơi (ACTIVITY) và Di chuyển (TRANSPORT). Tự động tổng hợp chi phí thực tế, tính tỷ lệ giải ngân và gửi cảnh báo trực quan khi chi tiêu vượt 80% hoặc 100% hạn mức.

- Priority:Must-Have \| Scope:MVP

- Primary Actor: Khách du lịch (ACT-002)

- Business Rules:BRL-FIN-001

- Acceptance Criteria:Given người dùng đặt ngân sách nhóm Ăn uống 2.000.000 VND, When nhập các khoản chi đạt 1.700.000 VND (85%), Then hệ thống trả trạng thái cảnh báo WARNING\_80\_PERCENT và hiển thị thanh tiến độ cảnh báo màu vàng.

#### FR-FIN-002 — Chia tiền Nhóm & Bù trừ Công nợ Tối thiểu (M8: Zero-Sum Balance = 0 VND)

- Requirement ID:FR-FIN-002

- Requirement Name: Quản lý Khoản chi Nhóm, Phân bổ Chi phí & Thuật toán Bù trừ Công nợ Tối thiểu

- Description: Hỗ trợ tạo danh sách thành viên trong chuyến đi (không yêu cầu phân quyền 4 vai trò phức tạp), ghi nhận khoản chi chung kèm người thanh toán trước (payer), chia đều (equal) hoặc chia số tiền cụ thể (custom VND), và chạy thuật toán bù trừ công nợ tối thiểu (greedy/graph simplification) để tính ra số giao dịch chuyển tiền ít nhất giữa các cá nhân, bảo đảm tổng số dư toàn nhóm bằng đúng 0 VND (Zero-Sum Balance = 0).

- Priority:Must-Have \| Scope:MVP

- Primary Actor: Khách du lịch (ACT-002)

- Business Rules:BRL-FIN-002

- Acceptance Criteria:Given nhóm 4 người với 5 khoản chi thanh toán chéo nhau, When yêu cầu quyết toán công nợ, Then hệ thống sinh danh sách tối đa 3 giao dịch chuyển khoản bù trừ và tổng số dư của 4 thành viên bằng đúng 0 VND (sum(balance) == 0).

#### FR-AI-005 — AI Travel Knowledge Assistant — RAG với pgvector (M9)

- Requirement ID:FR-AI-005

- Requirement Name: Hỏi đáp Tri thức Du lịch Bản địa RAG sử dụng PostgreSQL pgvector & Trích dẫn Nguồn Sạch

- Description: FastAPI sinh vector embeddings từ kho dữ liệu Gold sạch lưu trữ vào bảng knowledge\_rag\_chunks trên PostgreSQL pgvector có chỉ mục HNSW. Endpoint POST /api/v1/ai/knowledge-query nhận câu hỏi của người dùng, thực hiện tìm kiếm ngữ nghĩa tương đồng (Cosine distance), đưa Top-K ngữ cảnh vào prompt LLM (đã loại PII), sinh câu trả lời có trích dẫn nguồn xác minh và trả về P95 \< 6s.

- Priority:Must-Have \| Scope:MVP

- Primary Actor: Khách du lịch (ACT-002), Người dẫn tour (ACT-003)

- Business Rules:BRL-RAG-001

- Acceptance Criteria:Given câu hỏi về lịch sử và văn hóa phố cổ Hội An, When gửi truy vấn RAG, Then hệ thống trả câu trả lời chính xác trích dẫn đúng POI và source\_name từ Gold Data; hỏi câu hỏi ngoài phạm vi dữ liệu trả lời rõ "Chưa có thông tin xác minh".

#### FR-UI-004 — Giao diện Web: Ngân sách Chuyến đi (M6), Bảng Chia tiền Nhóm (M8) & Khung Hỏi đáp AI RAG (M9)

- Requirement ID:FR-UI-004

- Requirement Name: Tích hợp Giao diện Quản lý Chi phí VND, Quyết toán Công nợ & Chat Trợ lý AI RAG trên Next.js

- Description: Ứng dụng Next.js tích hợp màn hình quản lý ngân sách 4 nhóm VND có biểu đồ trực quan và cờ cảnh báo 80%/100% (M6), bảng nhập khoản chi và hiển thị sơ đồ bù trừ công nợ tối thiểu Zero-Sum Balance = 0 (M8), cùng widget trò chuyện AI Knowledge Assistant hỗ trợ tìm kiếm tri thức có badge trích dẫn nguồn xác minh (M9).

- Priority:Must-Have \| Scope:MVP

- Primary Actor: Khách du lịch (ACT-002)

- Acceptance Criteria:Given người dùng mở tab Tài chính & Hỏi đáp RAG trên chuyến đi, When tương tác, Then số liệu chi phí hiển thị chính xác từng đồng VND, kết quả bù trừ hiển thị rõ người nhận/người chuyển và khung chat hiển thị trích dẫn kèm link POI.

#### FR-UI-005 — Landing Page Công khai, Điều hướng Xác thực theo Role, Trình Tự tạo Tuyến đi Cá nhân & Sitemap Web App (Next.js)

- Requirement ID:FR-UI-005

- Requirement Name: Chuẩn hóa Sitemap 7 nhóm màn hình Next.js, Landing Page trước Đăng nhập và Trình Tự tạo/Chỉnh sửa Tuyến đi Cá nhân

- Description: Ứng dụng Web Next.js phải tổ chức luồng màn hình rõ ràng theo Sitemap 7 nhóm tuyến đường sau: (1) / — Landing Page công khai trước luồng xác thực: giới thiệu giá trị cốt lõi (dữ liệu 34 tỉnh/5 điểm nóng sạch, AI Planner 0% hallucination, Tour Guide Hub & Affiliate Non-OTA), nút CTA dẫn vào khám phá hoặc Đăng nhập/Đăng ký; (2) /login & /register — Đăng nhập / Đăng ký: cấp JWT lưu phiên Redis và tự động điều hướng theo đúng 3 vai trò (TRAVELER -\> /explore, TOUR\_GUIDE -\> /guide/studio, ADMIN -\> /data-portal); (3) /explore (FR-UI-002) — Bản đồ khám phá, AI Planner, nút Plan B, gợi ý giờ tự do, Affiliate 4 nhóm & gửi feedback POI; (4) /trips & /trips/\[id\] (FR-UI-005, tích hợp tab M6/M8/M9 từ FR-UI-004) — Trình tự tạo & chỉnh sửa tuyến đi cá nhân: tạo chuyến đi mới, chọn POI từ Gold DB, kéo-thả/sắp xếp thứ tự điểm dừng, xem lộ trình tính bằng Valhalla, đổi điểm Plan B, quản lý ngân sách M6 / chia tiền M8 / hỏi đáp RAG M9, lưu offline cơ bản và tạo ShareLink; (5) /guide/studio (FR-UI-003) — Studio cho Người dẫn tour (Lịch trình thổ địa, Live Itinerary, Micro-tour & Hoa hồng Affiliate); (6) /data-portal (FR-UI-001) — Data Coverage 34 tỉnh, Lineage & Quarantine Portal cho Admin; (7) /shared/\[shareToken\] (FR-UI-005) — Trang xem lịch trình chia sẻ read-only hoặc theo dõi Live Itinerary đồng bộ (không bắt buộc đăng nhập).

- Priority:Must-Have \| Scope:MVP

- Primary Actor: Khách du lịch (ACT-002), Người dẫn tour (ACT-003), Admin (ACT-001)

- Business Rules:BRL-API-002, BRL-APP-001

- Acceptance Criteria:Given khách chưa đăng nhập truy cập /, When xem Landing Page, đăng nhập với vai trò TRAVELER, mở /trips tự tạo chuyến đi mới gồm 3 POI từ Gold DB, kéo-thả đổi thứ tự điểm dừng và tạo link chia sẻ /shared/\[shareToken\], Then / hiển thị công khai không yêu cầu JWT, đăng nhập điều hướng đúng /explore, tuyến đường tự tính lại qua Valhalla khi đổi thứ tự và mở /shared/\[shareToken\] ở trình duyệt ẩn danh hiển thị đúng lịch trình read-only.

## 5\. Data Requirements & Lakehouse Architecture

### 5.1 Lakehouse Storage Layout (MinIO S3 + Apache Iceberg)

- Bucket tripmind-lakehouse:

    - iceberg/bronze/raw\_poi\_events (Partition: source\_name, province\_code, days(collected\_at))

    - iceberg/bronze/stream\_poi\_feedback (Partition: days(event\_time))

    - iceberg/bronze/stream\_search\_telemetry (Partition: days(event\_time))

    - iceberg/bronze/stream\_affiliate\_clicks (Partition: days(event\_time))

    - iceberg/silver/destinations (Partition: province\_code)

    - iceberg/silver/destination\_aliases & iceberg/silver/destination\_source\_mappings

    - iceberg/quarantine/poi\_quarantine (Partition: source\_name, days(failed\_at))

    - iceberg/gold/dim\_\* & iceberg/gold/fct\_\* (dbt Star Schema Marts + Iceberg Time Travel snapshots)

### 5.2 Logical Data Model — Domain 1: Lakehouse Metadata, Geospatial & Lineage

Hình 3 — Metadata Pipeline, Địa giới 34 Tỉnh SCD2 & Lineage: Thể hiện quan hệ 1:N giữa Nhóm A (DATA\_SOURCE, PIPELINE\_RUN, INGESTION\_WATERMARK, DATA\_QUALITY\_RUN, QUARANTINE\_RECORD, DATA\_LINEAGE\_RECORD) và Nhóm B (ADMINISTRATIVE\_UNIT SCD Type 2 cho 34 tỉnh/2 cấp, ADMIN\_UNIT\_ALIAS 63 tỉnh cũ, DESTINATION Golden Record, DESTINATION\_ALIAS, DEST\_SOURCE\_MAPPING).Liên kết sơ đồ: [Mở sơ đồ 02-SRS-5.2-ER-Domain1-Lakehouse-GIS.png](<https://drive.google.com/file/d/13KbJtj1jIhlhqi6SOrDmR2pZBzM0gX72/view?usp=drivesdk>)(Vị trí chèn ảnh trực tiếp từ Drive).

### 5.3 Logical Data Model — Domain 2: Gold Analytical & Operational Guide/Affiliate

#### 5.3a Gold Analytical Star Schema (dbt)

Hình 4 — Mô hình Star Schema 34 Tỉnh & Đối soát Affiliate: Thể hiện 5 bảng chiều (DIM\_ADMIN\_UNIT SCD2, DIM\_DESTINATION, DIM\_DATA\_SOURCE, DIM\_DATE, DIM\_AFFILIATE\_PARTNER) kết nối 5 bảng sự kiện (FCT\_PROVINCIAL\_COVERAGE, FCT\_POI\_SNAPSHOT\_DAILY, FCT\_SEARCH\_DEMAND\_DAILY, FCT\_DATA\_QUALITY\_RUN, FCT\_AFFILIATE\_ATTRIBUTION\_DAILY).Liên kết sơ đồ: [Mở sơ đồ 03-SRS-5.3a-ER-Gold-Star-Schema.png](<https://drive.google.com/file/d/16Lk37cnQ5NiKtJx1Uf2G64p6wxcuTJp_/view?usp=drivesdk>)(Vị trí chèn ảnh trực tiếp từ Drive).

#### 5.3b Operational App Entities — Khách du lịch, Tour Guide, Tài chính M6/M8 & RAG M9 (PostGIS + pgvector)

Hình 5 — Thực thể Khách du lịch, Tour Guide, Tài chính M6/M8 & RAG M9 (PostGIS + pgvector): Thể hiện mô hình thực thể quan hệ tầng ứng dụng v2.2.0: USERS (RBAC 3 vai trò), GUIDE\_PROFILES (huy hiệu Thổ địa xác thực & bậc hoa hồng), GUIDE\_ITINERARY\_TEMPLATES, ITINERARY\_CLONES\_AND\_LIVE, DEMO\_SHARE\_LINKS, MICRO\_TOUR\_INQUIRIES, AFFILIATE\_LINKS, AFFILIATE\_CLICK\_LOGS, TRIP\_BUDGETS (M6 4 nhóm VND), TRIP\_GROUP\_MEMBERS, TRIP\_GROUP\_EXPENSES, TRIP\_EXPENSE\_SPLITS, TRIP\_SETTLEMENTS (M8 Zero-Sum) và KNOWLEDGE\_RAG\_CHUNKS (M9 pgvector embedding VECTOR(768/1536) + HNSW index).Liên kết sơ đồ: [Mở sơ đồ 04-SRS-2.2-ER-Operational-Guide-Finance-RAG.png](<https://drive.google.com/file/d/1ylMcwak9UyDf8h-y8kViPymkNOKZE_dt/view?usp=drivesdk>)(Vị trí chèn ảnh trực tiếp từ Drive).

### 5.4 Core Star Schema & Operational Entities Summary

- Gold Star Schema (dbt):

    - dim\_administrative\_unit (SCD Type 2): admin\_unit\_sk, admin\_unit\_id, unit\_code, name, level\_type (PROVINCE\_CITY/COMMUNE\_WARD\_SPECIAL), parent\_code, version, effective\_from, effective\_to, is\_current, legal\_reference.

    - dim\_destination: destination\_sk, destination\_id, canonical\_name, category, latitude, longitude, admin\_unit\_sk, opening\_hours\_json, ticket\_price\_vnd, verification\_status, data\_quality\_score, primary\_source, redistribution\_policy, attribution\_required, is\_stale, updated\_at.

    - dim\_data\_source: source\_sk, source\_name, license\_type, redistribution\_policy, attribution\_required, tos\_approved.

    - dim\_date: date\_key, full\_date, year, month, quarter, day\_of\_week.

    - fct\_poi\_snapshot\_daily: date\_key, destination\_sk, admin\_unit\_sk, source\_sk, dq\_score, has\_opening\_hours, has\_ticket\_price, is\_stale.

    - fct\_provincial\_coverage: date\_key, province\_unit\_sk, total\_pois, pct\_has\_hours, pct\_has\_price, pct\_stale, avg\_dq\_score, quarantine\_count.

    - fct\_data\_quality\_run: run\_id, date\_key, layer, records\_in, records\_passed, records\_quarantined, schema\_drift\_detected.

    - fct\_search\_demand\_daily: date\_key, admin\_unit\_sk, category, search\_count, zero\_result\_count (tổng hợp từ Kafka search\_telemetry\_events).

    - dim\_affiliate\_partner: partner\_sk, partner\_name, service\_group (HOTEL, FOOD, ACTIVITY, TRANSPORT), tracking\_template, is\_active.

    - fct\_affiliate\_attribution\_daily: date\_key, admin\_unit\_sk, partner\_sk, service\_group, attribution\_type (PLATFORM\_DIRECT/GUIDE\_SHARED), creator\_guide\_id, click\_count, unique\_session\_count, estimated\_commission\_vnd, guide\_share\_vnd.

- Operational PostGIS & App Tables (FastAPI Backend):destinations (GEOGRAPHY(Point, 4326) + GiST index + trigram), destination\_aliases, destination\_source\_mappings, administrative\_units, administrative\_unit\_aliases, users (role: TRAVELER, TOUR\_GUIDE, ADMIN), guide\_profiles, guide\_itinerary\_templates, itinerary\_clones\_and\_live, affiliate\_partners, affiliate\_links, affiliate\_click\_logs, micro\_tour\_inquiries, trip\_budgets (M6: trip\_id, category, limit\_vnd, spent\_vnd, alert\_status; budget\_items: category, title, amount\_vnd, destination\_id), trip\_group\_members (M8), trip\_group\_expenses (M8: expense\_id, payer\_id, amount\_vnd), trip\_expense\_splits (M8: member\_id, amount\_vnd), trip\_settlements (M8: debtor\_id, creditor\_id, amount\_vnd, is\_settled), knowledge\_rag\_chunks (M9: chunk\_id, destination\_id, content, embedding VECTOR(768/1536) + HNSW index), demo\_share\_links, llm\_usage\_metrics, audit\_logs.

## 6\. Non-Functional Requirements (NFR-\*)

| NFR ID | Hạng mục | Yêu cầu & Chỉ tiêu đo lường | Kiểm chứng & Ưu tiên |
| --- | --- | --- | --- |
| NFR-DE-001 | Pipeline Idempotency | Mọi Airflow DAG (Bronze -\> Silver -\> Gold -\> PostGIS) phải idempotent khi chạy lại/backfill.Chỉ tiêu: 0 bản ghi trùng khi replay 2 lần liên tiếp. | Pytest replay test (Iceberg + PostGIS) — Must-Have |
| NFR-DE-002 | Data Quality & Contracts | Great Expectations & dbt tests chặn 100% breaking schema change và tọa độ ngoài VN trước Gold.Chỉ tiêu: 100% lỗi schema/tọa độ vào Quarantine. | Pytest fault-injection schema drift test — Must-Have |
| NFR-DE-003 | Streaming Throughput | Kafka consumer xử lý micro-batch sự kiện feedback, search telemetry, affiliate click và cô lập lỗi sang DLQ.Chỉ tiêu: Độ trễ ingest \< 10 s; 0 message drop. | Kafka Testcontainers integration test — Must-Have |
| NFR-DE-004 | Lineage & Freshness | 100% bản ghi Gold truy vết ngược được về Bronze (DataLineageRecord) và cập nhật cờ is\_stale theo SLA (OQ-010).Chỉ tiêu: 100% lineage completeness. | DuckDB/PostGIS lineage verification test — Must-Have |
| NFR-PERF-001 | Serving Performance | Gold Data REST API (FastAPI + PostGIS GiST/trigram + Redis + pgvector) đáp ứng tìm kiếm toàn quốc & RAG.Chỉ tiêu: CRUD/Search P95 \< 300 ms; Spatial P95 \< 500 ms; RAG pgvector HNSW P95 \< 6 s. | k6 load test trên dữ liệu mô phỏng 34 tỉnh — Must-Have |
| NFR-PERF-002 | AI Demo Latency | Thin AI Travel Demo hoàn thành tool-calling trong ngưỡng an toàn, cô lập lỗi với Gold API.Chỉ tiêu: P95 \< 25 s; timeout 60 s; max 8 loops. | Pytest latency & fault-isolation test — Should-Have |
| NFR-SEC-001 | Security & PII | Xác thực JWT, RBAC 3 vai trò (Traveler/Tour Guide/Admin); chặn 100% self-click Affiliate; redact PII trước Kafka/log/LLM.Chỉ tiêu: 0 rò rỉ PII; 100% key thu hồi bị chặn. | Payload audit & RBAC security tests — Must-Have |
| NFR-AI-001 | AI Grounding | AI Demo chỉ dùng destination\_id từ Gold DB và khoảng cách/thời gian từ Valhalla.Chỉ tiêu: 0% hallucination trên bộ kiểm định. | Automated Pytest tool-trace verification — Must-Have |
| NFR-AVAIL-001 | Graceful Degradation | Khi LLM/Valhalla gián đoạn, Data Pipeline, Gold Data API và M6/M8 vẫn hoạt động 100%.Chỉ tiêu: 0 lỗi 500 trên Gold Data API khi tắt AI. | Fault-injection test tắt AI/Valhalla — Must-Have |
| NFR-FIN-001 | Finance Precision | M6/M8 xử lý 100% số nguyên VND, không sai số dấu phẩy động; thuật toán bù trừ bảo đảm Zero-Sum sum(balance) == 0 VND.Chỉ tiêu: 0 sai lệch VND; số giao dịch \<= N-1. | Pytest finance & settlement math tests — Must-Have |

## 7\. Use Cases (UC-001..UC-015)

### 7.1 Sơ đồ Use Case — Nền tảng Dữ liệu Lakehouse (UC-001..UC-007)

Hình 6a — Use Case Quản trị Lakehouse, 34 Tỉnh & Giám sát DQ: Mô tả tương tác giữa ACT-001 (Data Engineer/Admin), ACT-004 (Nguồn dữ liệu ngoài) và luồng sự kiện từ ACT-002/003 qua 7 ca sử dụng UC-001..UC-007 cùng các quan hệ «include».Liên kết sơ đồ: [Mở sơ đồ 06a-SRS-7.1-UseCase-Data-Lakehouse.png](<https://drive.google.com/file/d/18pDruSvfYTp9V59K0yXY_CDAQ696_Mlm/view?usp=drivesdk>)(Vị trí chèn ảnh trực tiếp từ Drive).

### 7.2 Sơ đồ Use Case — Khách du lịch, Người dẫn tour, Tài chính M6/M8, AI RAG M9 & Custom Trips (UC-003, UC-008..UC-015)

Hình 6b — Use Case Du khách, Guide Hub, Tài chính M6/M8 & RAG M9: Mô tả tương tác giữa ACT-002 (Khách du lịch), ACT-003 (Người dẫn tour), ACT-004 (Đối tác Affiliate & Valhalla), ACT-001 (Admin) qua UC-003 và UC-008..UC-014 (kèm M6 Ngân sách, M8 Chia tiền Zero-Sum, M9 RAG pgvector).Liên kết sơ đồ: [Mở sơ đồ 06b-SRS-2.2-UseCase-Traveler-Guide-Finance-RAG.png](<https://drive.google.com/file/d/1MKwvRbQW5eU0dP-V060dy1RI1cUu2o6T/view?usp=drivesdk>)(Vị trí chèn ảnh trực tiếp từ Drive).

### 7.3 Bảng đặc tả tóm tắt Use Cases (UC-001..UC-015)

| UC ID | Use Case Name | Primary Actor | Summary |
| --- | --- | --- | --- |
| UC-001 | Quản lý & cập nhật Địa giới hành chính SCD Type 2 (34 tỉnh) | Data Engineer (ACT-001) | Kích hoạt dag\_admin\_units\_sync nạp dữ liệu GSO/GADM, đóng phiên bản cũ, cập nhật alias 63 tỉnh/huyện cũ. |
| UC-002 | Thu thập đa nguồn tăng cường theo Watermark vào Bronze Iceberg | Data Engineer (ACT-001) | Chạy dag\_bronze\_ingestion\_incremental kiểm tra tos\_approved, đọc watermark, ghi Bronze Iceberg và cập nhật watermark. |
| UC-003 | Xử lý Sự kiện Feedback & Telemetry thời gian thực qua Kafka | Traveler / Tour Guide / System (ACT-002, ACT-003) | Gửi feedback POI/tìm kiếm -\> FastAPI redact PII -\> Kafka topic -\> micro-batch vào Bronze hoặc lỗi sang dlq\_events. |
| UC-004 | Chuẩn hóa Silver, Khử trùng không gian & DQ Gate (Great Expectations) | Data Engineer (ACT-001) | DuckDB làm sạch UTF-8/WGS84, spatial dedup, chấm DQ Score; Great Expectations chặn breaking schema/tọa độ lỗi sang Quarantine. |
| UC-005 | Xây dựng Gold Star Schema (dbt) & Time Travel Replay | Data Analyst / DE (ACT-001, ACT-002) | Chạy dbt run && dbt test cập nhật dim\_\*/fct\_\* (kèm Affiliate Marts) và kiểm tra snapshot Iceberg. |
| UC-006 | Kiểm tra Anomaly Gate & Đồng bộ nguyên tử Gold -\> PostGIS | Data Engineer (ACT-001) | Kiểm tra sụt giảm khối lượng tỉnh; nếu đạt mới upsert nguyên tử sang PostGIS và xóa cache Redis. |
| UC-007 | Giám sát Lineage, Freshness & Duyệt Quarantine trên Data Portal | Data Engineer (ACT-001) | Mở /data-portal xem scorecard 34 tỉnh, truy vết lineage về Bronze và xử lý bản ghi Quarantine/Feedback. |
| UC-008 | Tạo & Xuất bản Lịch trình Thổ địa, Tích lũy Huy hiệu Thổ địa xác thực | Tour Guide / Local Guide (ACT-003) | Người dẫn tour thiết lập mẫu lịch trình từ Gold POI, đóng góp cập nhật thực địa để nâng cấp huy hiệu "Thổ địa xác thực". |
| UC-009 | Khám phá Bản đồ POI, AI Planner, Nút Plan B & Xem Offline | Khách du lịch (ACT-002) | Tìm kiếm địa điểm, dùng AI Planner chống ảo giác, đổi điểm dự phòng Plan B khi mưa, gợi ý giờ tự do và lưu xem khi mất sóng. |
| UC-010 | Điều phối Lịch trình sống, Ghim điểm đón & Nhận yêu cầu Micro-tour | Tour Guide / Local Guide (ACT-003) | Chuyển đổi Plan B một chạm đồng bộ tới khách, ghim cổng đón xe/nhắc tập trung và tiếp nhận yêu cầu thuê HDV chặng ngắn Non-OTA. |
| UC-011 | Chuyển hướng Affiliate 4 nhóm & Ghi nhận Phân bổ Hoa hồng (35%/45%) | Khách du lịch (ACT-002) | Bấm liên kết đối tác chuyển hướng an toàn kèm tracking sub\_id; ghi nhận PLATFORM\_DIRECT hoặc GUIDE\_SHARED theo Last-Click 7 ngày. |
| UC-012 | Đối soát T+45 & Theo dõi Doanh thu Hoa hồng Chia sẻ | Tour Guide / Admin (ACT-003, ACT-001) | Theo dõi bảng điều khiển số lượt click, hoa hồng dự kiến và đối soát quyết toán Net Commission chu kỳ T+45 (ngưỡng 200.000 VND). |
| UC-013 | Quản lý Ngân sách VND (M6) & Chia tiền Nhóm Zero-Sum (M8) | Khách du lịch (ACT-002) | Thiết lập hạn mức 4 nhóm VND, cảnh báo 80%/100%, ghi khoản chi chung và thực hiện bù trừ công nợ tối thiểu Zero-Sum Balance = 0 VND. |
| UC-014 | Hỏi đáp Tri thức Du lịch Bản địa AI RAG (M9 pgvector) | Khách du lịch / HDV (ACT-002, ACT-003) | Hỏi đáp tri thức địa phương (văn hóa, lịch sử, ẩm thực, kinh nghiệm) trích xuất từ pgvector với trích dẫn nguồn sạch và 0% bịa đặt. |
| UC-015 | Truy cập Landing Page, Đăng nhập theo Role & Tự tạo/Chỉnh sửa Tuyến đi Cá nhân | Khách du lịch / HDV (ACT-002, ACT-003) | Xem Landing Page công khai (/), đăng nhập/đăng ký (/login, /register) điều hướng đúng phân hệ theo 3 role, tự tạo chuyến đi tại /trips & /trips/\[id\], chọn/kéo-thả điểm dừng từ Gold DB, tính tuyến đường Valhalla và chia sẻ qua /shared/\[shareToken\]. |

## 8\. System Constraints and Risks (RSK-001..RSK-016)

| Risk ID | Category | Mô tả rủi ro | Biện pháp kiểm soát trong SRS |
| --- | --- | --- | --- |
| RSK-001 | Data Source Completeness | Nguồn mở (OSM/Wikidata) thiếu giờ mở cửa, giá vé ở nhiều tỉnh. | Gắn NULL + UNVERIFIED, chấm DQ Score minh bạch, ưu tiên tập trung dữ liệu giàu thuộc tính cho 5 điểm nóng du lịch trọng điểm đã chốt (Đà Nẵng–Hội An, Hà Nội, Đà Lạt, TP.HCM, Phú Quốc) trước khi mở rộng toàn quốc. |
| RSK-002 | Breaking Schema Drift | Nguồn ngoài đổi schema đột ngột làm hỏng pipeline. | Great Expectations Schema Contract gate ở biên Bronze/Silver chặn breaking change và giữ nguyên Gold cũ (BRL-TRN-002). |
| RSK-003 | Data Duplication | Trùng POI giữa OSM, Wikidata và cổng du lịch. | DuckDB spatial + fuzzy string deduplication, giữ DestinationAlias & DestinationSourceMapping (FR-TRN-001). |
| RSK-004 | Licensing / ToS | Vi phạm bản quyền dữ liệu thương mại. | Bắt buộc kiểm duyệt tos\_approved = true, license\_type và redistribution\_policy trước ingestion (BRL-ING-001); ứng dụng tự động gắn attribution theo giấy phép (BRL-API-002). |
| RSK-005 | Admin Boundary Drift | Thay đổi địa giới hành chính làm gãy bộ lọc. | SCD Type 2 dim\_administrative\_unit + AdministrativeUnitAlias (FR-ING-001, NQ 202/2025/QH15). |
| RSK-006 | Streaming Poison Pill | Message hỏng schema làm treo Kafka consumer. | Validate schema & đẩy sang dlq\_events sau tối đa 3 lần retry (FR-ING-003). |
| RSK-007 | Volume Drop Anomaly | Lỗi extract trả về 0 dòng làm xóa nhầm dữ liệu Gold/PostGIS. | Anomaly gate chặn atomic sync sang PostGIS nếu volume\_drop vượt ngưỡng (FR-OBS-003). |
| RSK-008 | Local Infra Overhead | Cụm Docker (Airflow + Kafka + MinIO + PostGIS + Valhalla) nặng RAM. | Tối ưu cấu hình Docker Compose theo 3 profiles (lakehouse, streaming, serving-demo), dùng Kafka KRaft single-broker, Airflow LocalExecutor và MinIO single-node cho dev/demo. |
| RSK-009 | PII Leakage | Lộ PII vào Kafka telemetry hoặc External LLM. | PII redaction bắt buộc tại FastAPI trước khi produce Kafka hoặc gọi LLM (BRL-API-002). |
| RSK-010 | AI Hallucination | AI Demo tự bịa địa điểm hoặc khoảng cách. | Hậu kiểm 100% destination\_id với Gold DB + bắt buộc định tuyến qua Valhalla (FR-API-004). |
| RSK-011 | LLM Cost Spike | Lặp tool gọi LLM liên tục tăng chi phí. | Giới hạn 8 vòng lặp, cache kết quả tuyến phổ biến, đặt trần ngân sách ngày/tháng qua env (BRL-APP-001). |
| RSK-012 | Scope Creep | Kéo nghiệp vụ đã cắt bỏ (M7 cộng tác 4 vai trò phức tạp) hoặc OTA booking/B2B Commercial quay lại làm vỡ tiến độ MVP. | Khóa chặt ranh giới MVP v2.2.0 & Non-OTA (Mục 1.2): cắt bỏ hẳn M7 và đẩy FS-01..FS-05 sang Future Scope. |
| RSK-013 | Affiliate Fraud & Split Mismatch | Gian lận tự click Affiliate / sai lệch đối soát chia sẻ hoa hồng giữa Nền tảng và Người dẫn tour. | Kiểm soát bằng chữ ký nhận click\_id, loại trừ 100% self-click của chính creator\_guide\_id, đối soát qua fct\_affiliate\_attribution\_daily và chỉ chi trả theo Net Commission thực nhận từ đối tác sau chu kỳ T+45. |
| RSK-014 | LLM Cost vs. Affiliate Revenue | Chi phí gọi LLM vượt doanh thu hoa hồng Affiliate khi lượng truy cập ban đầu còn khiêm tốn. | Áp dụng cache lịch trình phổ biến, ưu tiên dữ liệu sâu 5 điểm nóng du lịch và giới hạn số lượt AI Planner miễn phí/ngày. |
| RSK-015 | Rounding Mismatch in M8 | Sai lệch làm tròn VND khi chia đều lẻ cho nhóm đông người làm gãy Zero-Sum. | Sử dụng 100% số nguyên VND và quy tắc phân bổ phần dư (1..2 đồng dư gán cho người trả) bảo đảm sum(balance) == 0 tuyệt đối. |
| RSK-016 | Stale Knowledge Embedding | Vector embedding của RAG M9 bị cũ khi dữ liệu Gold thay đổi. | Tích hợp bước embedding sync tăng cường tự động ngay sau khi hoàn tất DAG dag\_gold\_serving\_sync. |

## 9\. Acceptance Tests & Verification (TC-DE-\*, TC-APP-\*, TC-NAT-\*)

| Test ID | Kịch bản kiểm thử trọng yếu | Kết quả mong đợi (Pass Criteria) |
| --- | --- | --- |
| TC-DE-001 | Incremental Watermark & Replay Idempotency: Chạy dag\_bronze\_ingestion\_incremental 2 lần với 100 POI ban đầu + 5 POI thay đổi, rồi replay lại batch ngày cũ. | Lần 2 chỉ nạp 5 bản ghi mới; replay không sinh bản ghi trùng trong Iceberg Silver/Gold. |
| TC-DE-002 | Kafka Event & DLQ Isolation: Gửi 10 poi\_feedback\_events hợp lệ + 2 payload hỏng schema vào Kafka. | 10 bản ghi vào bronze.stream\_poi\_feedback; 2 bản ghi vào dlq\_events; consumer không crash. |
| TC-DE-003 | Spatial Deduplication & Multi-Source Lineage: Nạp 1 POI trùng từ OSM & Wikidata lệch 45m và khác tên nhẹ. | Hợp nhất thành 1 Golden Record; đủ 2 tên ở DestinationAlias và đủ 2 nguồn ở DestinationSourceMapping. |
| TC-DE-004 | Great Expectations Breaking Schema & Quarantine Gate: Đưa 2 POI tọa độ lỗi + 1 file đổi kiểu cột bắt buộc. | 2 POI lỗi vào quarantine.poi\_quarantine; file breaking change dừng DAG và Gold PostGIS cũ giữ nguyên 100%. |
| TC-DE-005 | dbt Star Schema & Iceberg Time Travel: Chạy dbt run && dbt test cho Gold Marts (kèm Affiliate Marts), sau đó truy vấn snapshot trước đó. | 100% dbt tests pass; truy vấn Time Travel trả đúng dữ liệu snapshot cũ. |
| TC-DE-006 | Volume Anomaly Protection: Giả lập batch mới làm hụt 50% số POI của một tỉnh. | Anomaly Gate phát hiện VOLUME\_ANOMALY, chặn dag\_gold\_serving\_sync ghi đè PostGIS. |
| TC-DE-007 | RBAC 3 vai trò, Rate Limit & PII Redaction: Gọi API với các vai trò Traveler / Tour Guide / Admin vượt rate limit và kiểm tra payload Kafka/LLM. | Phân quyền chính xác; trả 429 khi vượt ngưỡng; 0 PII (email, token, ip\_raw) lọt vào Kafka payload hay LLM log. |
| TC-DE-008 | AI Demo Anti-Hallucination & Graceful Degradation: Tắt AI Service/Valhalla rồi gọi Gold Data API; sau đó bật lại chạy AI Planner. | Khi tắt AI, Gold Data API vẫn chạy 200 OK; khi bật lại, AI Planner 0% bịa địa điểm và tự động cache tuyến đường. |
| TC-APP-001 | Affiliate 4 nhóm, Attribution Split (35%/45%) & Anti-Self-Click: Khách click từ POI chung vs. từ lịch trình clone của HDV Thường và Thổ địa xác thực trong vòng 7 ngày; thử trường hợp chính HDV tự click link của mình. | Click chung gán PLATFORM\_DIRECT (100% Nền tảng); click từ lịch trình clone gán GUIDE\_SHARED (35% cho HDV Thường / 45% cho Thổ địa xác thực); 100% self-click của chính HDV bị loại khỏi bảng tính hoa hồng đối soát T+45. |
| TC-APP-002 | Live Itinerary Plan B Sync, Thổ địa xác thực & Micro-tour Non-OTA: Người dẫn tour đổi điểm dừng Plan B trên Live Itinerary; gửi yêu cầu thuê HDV chặng ngắn và duyệt feedback thực địa. | Khách mở link nhận cập nhật điểm mới tức thì kèm tọa độ ghim cổng đón; tích lũy điểm cấp huy hiệu Thổ địa xác thực; gửi yêu cầu Micro-tour ghi nhận trạng thái liên hệ mà không phát sinh cổng thanh toán OTA. |
| TC-NAT-001..003 | National-Scale 34 Provinces & SCD Type 2: Nạp dữ liệu 5 điểm nóng Golden Seed (Đà Nẵng–Hội An, Hà Nội, Đà Lạt, TP.HCM, Phú Quốc), giả lập cập nhật địa giới, tìm theo tên cũ 63 tỉnh/huyện và bán kính 5km PostGIS. | Resolve đúng tên cũ -\> đơn vị mới; SCD Type 2 giữ đủ 2 phiên bản; truy vấn không gian P95 \< 500 ms. |
| TC-APP-003 | M6 Budget 4 nhóm VND & M8 Zero-Sum Settlement: Thiết lập ngân sách 4 nhóm VND, nhập thực chi kiểm tra ngưỡng cảnh báo 80%/100%; chia tiền nhóm 4 người với 5 khoản chi thanh toán chéo lẻ. | Cảnh báo 80%/100% kích hoạt chính xác; thuật toán sinh số giao dịch chuyển tiền \<= 3 và sum(balance) == 0 VND tuyệt đối không sai lệch 1 đồng. |
| TC-APP-004 | M9 AI RAG Knowledge Assistant (pgvector): Gửi câu hỏi về 5 điểm nóng Golden Seed và câu hỏi ngoài kho tri thức. | Truy xuất pgvector HNSW P95 \< 6s; câu trả lời trích dẫn nguồn sạch 100%; câu hỏi ngoài phạm vi trả lời rõ 'Chưa có thông tin xác minh'. |
| TC-APP-005 | Landing Page, Role Routing & Custom Trip Route Builder (/trips, /shared/\[shareToken\]): Truy cập / khi chưa đăng nhập; đăng nhập lần lượt 3 role (TRAVELER, TOUR\_GUIDE, ADMIN); tự tạo chuyến đi qua POST /api/v1/trips, cập nhật PATCH /api/v1/trips/{id} và sắp xếp lại 3 POI qua PUT /api/v1/trips/{id}/stops; mở /shared/\[shareToken\] ẩn danh. | / truy cập công khai; 3 role điều hướng đúng /explore, /guide/studio, /data-portal; 100% destination\_id được kiểm chứng thuộc Gold DB và Valhalla trả về lộ trình chính xác; /shared/\[shareToken\] hiển thị chuẩn read-only / Live Itinerary. |

## 10\. Requirement Traceability Matrix (100% Coverage)

| Goal | Business Rules | FR ID | Use Case | Verification & Scope |
| --- | --- | --- | --- | --- |
| BG-003 | BRL-TRN-005 | FR-ING-001 | UC-001 | FR-ING-001 AC, TC-NAT-001..003 \[MVP Core DE\] |
| BG-001, BG-004 | BRL-ING-001, 002, BRL-TRN-001 | FR-ING-002 | UC-002 | FR-ING-002 AC, TC-DE-001 \[MVP Core DE\] |
| BG-004 | BRL-ING-003, BRL-API-002 | FR-ING-003 | UC-003 | FR-ING-003 AC, TC-DE-002 \[MVP Core DE\] |
| BG-001, BG-002 | BRL-TRN-001, 003, 004 | FR-TRN-001 | UC-004 | FR-TRN-001 AC, TC-DE-003 \[MVP Core DE\] |
| BG-002 | BRL-TRN-002, 003 | FR-TRN-002 | UC-004 | FR-TRN-002 AC, TC-DE-004 \[MVP Core DE\] |
| BG-001, BG-003, BG-005 | BRL-TRN-001, 005, BRL-OBS-001 | FR-TRN-003 | UC-005 | FR-TRN-003 AC, TC-DE-005 \[MVP Core DE\] |
| BG-001, BG-004 | BRL-ING-002, BRL-TRN-001 | FR-OBS-001 | UC-001..006 | FR-OBS-001 AC (Airflow E2E) \[MVP Core DE\] |
| BG-001, BG-005 | BRL-TRN-004, BRL-OBS-001 | FR-OBS-002 | UC-007 | FR-OBS-002 AC (Lineage) \[MVP Core DE\] |
| BG-002, BG-005 | BRL-OBS-001 | FR-OBS-003 | UC-006, UC-007 | FR-OBS-003 AC, TC-DE-006 \[MVP Core DE\] |
| BG-006 | BRL-API-001 | FR-API-001 | UC-006 | FR-API-001 AC (Serving Sync) \[MVP Serving\] |
| BG-003, BG-006 | BRL-TRN-003, 005, BRL-API-002 | FR-API-002 | UC-008, UC-009 | FR-API-002 AC, TC-NAT-001..003 \[MVP Serving\] |
| BG-004, BG-006 | BRL-ING-003, BRL-API-002 | FR-API-003 | UC-003, UC-008 | FR-API-003 AC, TC-DE-007 \[MVP Serving\] |
| BG-006, BG-007 | BRL-API-002, BRL-APP-001 | FR-API-004 | UC-009, UC-015 | FR-API-004 AC, TC-DE-008, TC-APP-005 \[MVP Thin App\] |
| BG-004, BG-007 | BRL-AFF-001, BRL-AFF-002 | FR-API-005 | UC-011, UC-012 | FR-API-005 AC, TC-APP-001 \[MVP Affiliate/Guide\] |
| BG-006, BG-007 | BRL-GUIDE-001 | FR-API-006 | UC-008, UC-010 | FR-API-006 AC, TC-APP-002 \[MVP Tour Guide Hub\] |
| BG-005 | BRL-OBS-001, BRL-TRN-004 | FR-UI-001 | UC-007 | FR-UI-001 AC (Portal Smoke) \[MVP Thin UI\] |
| BG-006 | BRL-TRN-003, BRL-APP-001, BRL-AFF-001 | FR-UI-002 | UC-009, UC-011 | FR-UI-002 AC (Traveler Smoke) \[MVP Thin UI\] |
| BG-006, BG-007 | BRL-AFF-002, BRL-GUIDE-001 | FR-UI-003 | UC-008, UC-010, UC-012 | FR-UI-003 AC (Guide Studio) \[MVP Tour Guide Hub\] |
| BG-006 | BRL-FIN-001 | FR-FIN-001 | UC-013 | FR-FIN-001 AC, TC-APP-003 \[MVP Trip Finance\] |
| BG-006 | BRL-FIN-002 | FR-FIN-002 | UC-013 | FR-FIN-002 AC, TC-APP-003 \[MVP Trip Finance\] |
| BG-006 | BRL-RAG-001 | FR-AI-005 | UC-014 | FR-AI-005 AC, TC-APP-004 \[MVP AI RAG\] |
| BG-006 | BRL-FIN-001, BRL-FIN-002, BRL-RAG-001 | FR-UI-004 | UC-013, UC-014 | FR-UI-004 AC (Finance & RAG UI) \[MVP Web UI\] |
| BG-006 | BRL-API-002, BRL-APP-001 | FR-UI-005 | UC-015 | FR-UI-005 AC, TC-APP-005 (Sitemap & Custom Trips) \[MVP Web UI\] |

## 11\. Open Issues (Defer to Design / TBD) & Approval

| ID | Description | Owner | Status |
| --- | --- | --- | --- |
| OQ-010 | Chu kỳ refresh (refresh cadence) và ngưỡng gắn cờ STALE theo từng nhóm thuộc tính (giờ mở cửa, giá vé, mô tả). | Data Engineer / PO | Defer to Design / TBD |
| OQ-024 | Chính sách chia sẻ hoa hồng Affiliate cho Người dẫn tour: Tính trên hoa hồng ròng thực nhận (Net Commission) — 35% HDV Thường / 65% Nền tảng; 45% Thổ địa xác thực / 55% Nền tảng; 100% Nền tảng cho click nguồn chung (PLATFORM\_DIRECT). Cửa sổ phân bổ 7 ngày theo quy tắc Last-Click; đối soát chu kỳ T+45 ngày (chi trả ngày 15 tháng kế tiếp, ngưỡng rút tối thiểu 200.000 VND); loại 100% self-click. (Lưu ý: thương mại hóa B2B Gold Data API đẩy sang Future Scope). | Product Owner | Resolved (Đã chốt — 2026-12-10) |
| OQ-025 | Chính sách retention chi tiết cho Iceberg snapshots (Time Travel window) và Kafka topic retention. | Data Engineer | Defer to Design / TBD |
| OQ-026 | Danh sách 5 tỉnh/điểm nóng du lịch ưu tiên làm dữ liệu Golden Seed đầu tiên (~670–870 POI chuẩn hóa sâu): (1) TP. Đà Nẵng \[cụm Đà Nẵng–Hội An, 150–200 POI\], (2) TP. Hà Nội \[150–200 POI\], (3) Tỉnh Lâm Đồng \[trọng tâm Đà Lạt, 120–150 POI\], (4) TP. Hồ Chí Minh mở rộng \[150–200 POI\], (5) Đảo Phú Quốc \[tỉnh An Giang mới, 100–120 POI\]. | Product Owner / DE | Resolved (Đã chốt — 2026-12-10) |

| Role | Name / Entity | Date | Sign-off / Status |
| --- | --- | --- | --- |
| Prepared By | TripMind Data Engineering & Architecture Team | 2026-12-10 | Completed Draft v2.2.1-draft (Synced with Local Repo, Sheet TripMind, APP-3, APP-4 & APP-5 Backends) |
| Approved By | Product Owner / Project Sponsor (User) | TBD | READY FOR APPROVAL |
