# ACCEPTANCE CRITERIA & TEST SCENARIOS — TripMind Data Platform

- **Project:** TripMind — National-Scale Tourism Data Lakehouse, Local Guide Hub, Trip Finance (M6/M8), AI RAG (M9) & Affiliate Platform
- **Document ID:** `AC-TRIPMIND-001`
- **Version:** `2.2.1-draft`
- **Status:** `READY FOR APPROVAL`
- **Phase:** Phase C — Data Lakehouse, Guide, Trip Finance, AI RAG & Affiliate Architecture
- **Single Source of Truth:** [SRS.md](SRS.md)
- **Last Updated:** `2026-12-11`

---

## 1. Critical Data Engineering & System Verification Gates (`TC-DE-001`..`TC-DE-008`)

| Test ID | Kịch bản kiểm thử trọng yếu | Điều kiện & Hành động kiểm chứng | Kết quả mong đợi (Pass Criteria) |
|---|---|---|---|
| `TC-DE-001` | **Incremental Watermark & Replay Idempotency** | Chạy `dag_bronze_ingestion_incremental` lần 1 với 100 POI; lần 2 có 5 POI mới/sửa; sau đó replay lại batch ngày cũ. | Lần 2 chỉ nạp 5 bản ghi thay đổi; replay không sinh bản ghi trùng trong Iceberg Bronze/Silver/Gold (`NFR-DE-001`). |
| `TC-DE-002` | **Kafka Event Streaming & DLQ Isolation** | Gửi 10 `poi_feedback_events` hợp lệ + 2 payload hỏng schema vào Kafka (và tương tự cho `affiliate_click_events`). | 10 bản ghi vào `bronze.stream_poi_feedback` `< 10 s`; 2 bản ghi lỗi vào `dlq_events`; consumer không crash (`NFR-DE-003`). |
| `TC-DE-003` | **Spatial Deduplication & Multi-Source Lineage** | Nạp 1 POI trùng từ OSM & Wikidata lệch `45m` và khác tên nhẹ vào Bronze. | Hợp nhất thành 1 Golden Record trong Silver/Gold; đủ 2 tên ở `DestinationAlias` và đủ 2 nguồn ở `DestinationSourceMapping` (`FR-TRN-001`). |
| `TC-DE-004` | **Great Expectations Breaking Schema & Quarantine** | Đưa 2 POI tọa độ ngoài biên giới VN + 1 file đổi kiểu cột bắt buộc vào Silver gate. | 2 POI lỗi vào `quarantine.poi_quarantine`; file breaking schema dừng DAG và Gold PostGIS cũ giữ nguyên `100%` (`NFR-DE-002`). |
| `TC-DE-005` | **dbt Star Schema & Iceberg Time Travel** | Chạy `dbt run && dbt test` cho Gold Marts (`dim_*`, `fct_*`, bao gồm `dim_affiliate_partner` và `fct_affiliate_attribution_daily`), sau đó truy vấn Iceberg snapshot trước đó. | `100%` dbt tests pass; truy vấn Time Travel trả đúng dữ liệu snapshot cũ (`FR-TRN-003`). |
| `TC-DE-006` | **Volume Anomaly Protection** | Giả lập batch mới làm hụt `50%` số POI của Đà Nẵng. | Anomaly Gate phát hiện `VOLUME_ANOMALY`, chặn `dag_gold_serving_sync` ghi đè PostGIS và phát `SystemAlert` (`FR-OBS-003`). |
| `TC-DE-007` | **RBAC 3 vai trò, Rate Limit & PII Redaction** | Gọi API với các vai trò `TRAVELER` / `TOUR_GUIDE` / `ADMIN` vượt rate-limit Redis và kiểm tra payload Kafka/LLM. | Phân quyền chính xác (`401/403`); trả `429 Too Many Requests` khi vượt ngưỡng; `0` PII (`email`, `token`, `ip_raw`) lọt vào Kafka payload hay LLM log (`NFR-SEC-001`). |
| `TC-DE-008` | **AI Demo Anti-Hallucination & Graceful Degradation** | Tắt AI Service/Valhalla rồi gọi Gold Data API; sau đó bật lại chạy AI Travel Planner. | Khi tắt AI, Gold Data API vẫn trả `200 OK`; khi bật lại, AI Planner `0%` bịa địa điểm và tự động cache tuyến đường phổ biến (`NFR-AI-001`, `NFR-AVAIL-001`). |

---

## 2. Affiliate, Guide Hub, Finance, RAG & Custom Trips Verification (`TC-APP-001`..`TC-APP-005`)

| Test ID | Kịch bản kiểm thử trọng yếu | Điều kiện & Hành động kiểm chứng | Kết quả mong đợi (Pass Criteria) |
|---|---|---|---|
| `TC-APP-001` | **Affiliate 4 nhóm, Attribution Split (`35%`/`45%`) & Anti-Self-Click** | Khách click từ POI chung vs. từ lịch trình clone của HDV Thường và Thổ địa xác thực trong cửa sổ 7 ngày; thử trường hợp chính HDV tự click link của mình. | Click chung gán `PLATFORM_DIRECT` (`100%` Nền tảng); click từ lịch trình clone gán `GUIDE_SHARED` (`35%` HDV Thường / `45%` Thổ địa xác thực trên Net Commission, Last-Click 7 ngày, đối soát T+45, tối thiểu `200.000 VND`); `100%` self-click của chính HDV bị loại khỏi bảng tính hoa hồng (`FR-API-005`, `BRL-AFF-002`). |
| `TC-APP-002` | **Live Itinerary Plan B Sync, Thổ địa xác thực & Micro-tour Non-OTA** | Người dẫn tour đổi điểm dừng Plan B trên Live Itinerary; gửi yêu cầu thuê HDV chặng ngắn và duyệt feedback thực địa. | Khách mở link nhận cập nhật điểm mới tức thì kèm tọa độ ghim cổng đón; tích lũy điểm cấp huy hiệu *"Thổ địa xác thực"*; yêu cầu Micro-tour ghi nhận trạng thái liên hệ mà không phát sinh cổng thanh toán OTA (`FR-API-006`, `BRL-GUIDE-001`). |
| `TC-APP-003` | **M6 Budget 4 nhóm VND & M8 Zero-Sum Settlement** | Thiết lập ngân sách 4 nhóm VND, nhập thực chi kiểm tra ngưỡng cảnh báo 80%/100%; chia tiền nhóm 4 người với 5 khoản chi thanh toán chéo lẻ. | Cảnh báo 80%/100% kích hoạt chính xác; thuật toán sinh số giao dịch chuyển tiền <= 3 và sum(balance) == 0 VND tuyệt đối không sai lệch 1 đồng. |
| `TC-APP-004` | **M9 AI RAG Knowledge Assistant (pgvector)** | Gửi câu hỏi về 5 điểm nóng Golden Seed và câu hỏi ngoài kho tri thức. | Truy xuất pgvector HNSW P95 < 6s; câu trả lời trích dẫn nguồn sạch 100%; câu hỏi ngoài phạm vi trả lời rõ 'Chưa có thông tin xác minh'. |
| `TC-APP-005` | **Landing Page, Role Routing & Custom Trip Route Builder (/trips, /shared/[shareToken])** | Truy cập / khi chưa đăng nhập; đăng nhập lần lượt 3 role (TRAVELER, TOUR_GUIDE, ADMIN); tự tạo chuyến đi qua POST /api/v1/trips, cập nhật PATCH /api/v1/trips/{id} và sắp xếp lại 3 POI qua PUT /api/v1/trips/{id}/stops; mở /shared/[shareToken] ẩn danh. | / truy cập công khai; 3 role điều hướng đúng /explore, /guide/studio, /data-portal; 100% destination_id được kiểm chứng thuộc Gold DB và Valhalla trả về lộ trình chính xác; /shared/[shareToken] hiển thị chuẩn read-only / Live Itinerary. |

---

## 3. National-Scale 34-Province & Golden Seed Verification (`TC-NAT-001`..`TC-NAT-003`)

- **`TC-NAT-001`:** Nạp dữ liệu **5 điểm nóng Golden Seed (`OQ-026`, ~670–870 POI)** gồm: TP. Đà Nẵng (Đà Nẵng–Hội An), TP. Hà Nội, Tỉnh Lâm Đồng (Đà Lạt), TP. Hồ Chí Minh, Đảo Phú Quốc (An Giang mới) + dữ liệu đa tỉnh Bắc–Trung–Nam -> truy vấn thành công không hardcode địa phương.
- **`TC-NAT-002`:** Giả lập bản cập nhật hành chính v2 trên `dim_administrative_unit` (SCD Type 2) -> giữ nguyên lịch sử v1 (`is_current=false`), tìm theo tên 63 tỉnh/huyện cũ vẫn ánh xạ đúng về đơn vị mới.
- **`TC-NAT-003`:** Truy vấn CRUD/Tìm kiếm từ khóa P95 `< 300 ms`; truy vấn bán kính `5km` / `bbox` qua PostGIS trên dữ liệu toàn quốc đạt P95 `< 500 ms` (`NFR-PERF-001`).
