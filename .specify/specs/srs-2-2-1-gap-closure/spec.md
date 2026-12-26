# Spec — Khép khoảng thiếu triển khai SRS 2.2.1

**Ngày audit:** 2026-12-11 · **Cập nhật:** 2026-12-12; T001–T008 và phụ thuộc T049 đã kiểm chứng, còn 43 task mở.
**Nguồn:** [SRS 2.2.1-draft](../../../docs/SRS.md); snapshot Google Docs sửa
2026-12-10T14:59:35.136Z, đã đồng bộ vào repo. SRS vẫn READY FOR APPROVAL.
**Baseline code:** `9bbbcdf`, branch hiện tại `chore/cross-05-python-tooling`.
**Phạm vi lần audit gốc:** rà code, xác định thiếu sót và tạo spec/plan/task
để triển khai; không sửa ứng dụng, DB, dependency, dữ liệu thật hay tài liệu ngoài repo.

**Lần triển khai đã được yêu cầu:** T001–T008 và phụ thuộc cần thiết T049; regression-first,
cập nhật trạng thái sau kiểm chứng. Kết quả/giới hạn ở [execution.md](execution.md).

## Mục tiêu và ranh giới

Hoàn thiện 23 FR và bằng chứng nghiệm thu còn thiếu trên kiến trúc hiện có:
một FastAPI, `apps/web` Next.js, Medallion Iceberg/MinIO, Airflow, Kafka,
DuckDB/dbt, PostgreSQL/PostGIS/pgvector và Redis. [audit.md](audit.md) phân biệt
phần đã tồn tại với phần missing/partial/contradicts; không suy ra đã xong từ
route có mặt, task đánh dấu xong hay unit test đang xanh.

Giữ nguyên những phần đã làm: CI Python, Alembic baseline/adoption, OSM connector,
DuckDB extensions/native Iceberg reads, sáu DAG, JSON logging, parser hours/VND,
owner guards của trip/finance, phép chia tiền nguyên và vector retrieval/HNSW.
Chỉ bổ sung acceptance còn thiếu; không mở lại task hoàn thành của các feature cũ.
Không xây M7 cộng tác bốn vai trò, Spring Boot, thanh toán/booking OTA,
Commercial B2B SaaS/API marketplace, Spark/Flink hay ML pricing.

## User stories và acceptance

### US1 — Truy cập và dữ liệu an toàn (P1)

Traveler/Guide/Admin sử dụng đúng quyền; khách chỉ thấy dữ liệu công khai qua
đường dẫn hợp lệ. Dữ liệu cá nhân không lọt sang Kafka/DLQ/log/LLM.

- **AC01:** Given feedback chứa dict/list/string lồng nhau và POI có ký tự HTML,
  when xử lý/hiển thị, then email/điện thoại/token/IP không xuất hiện trong payload
  không được phép, và popup hiển thị tên POI như text, không thực thi HTML.
- **AC02:** Given JWT đã revoke, tài khoản bị khóa hoặc đổi quyền, when gọi bất kỳ
  resolver Bearer nào, then phiên Redis/quyền hiện hành được kiểm tra nhất quán.
  Production config buộc credential/secret từ môi trường, không âm thầm dùng
  development defaults. Đăng nhập/signup/feedback và API công khai/Bearer có rate limit cấu hình;
  quá ngưỡng trả 429. Planner không ghi draft vào trip của người khác; live ID GET
  cần quyền owner/creator/admin, public live GET cần share token hợp lệ.
- **AC03:** Given Gold POI có chính sách nguồn hạn chế và truy vấn bbox/radius,
  when tìm kiếm/cache/export, then lọc đúng chính sách nguồn và quyền, trả provenance
  đúng; Kafka/LLM/Valhalla lỗi không làm Gold search và Finance lỗi 500.

Nguồn: FR-API-002..006, FR-UI-002/005, NFR-SEC-001, NFR-AVAIL-001.

### US2 — Lakehouse đáng tin cậy toàn quốc (P1)

Data Engineer có thể nạp tăng cường, chạy lại hoặc phục hồi snapshot mà không
publish dữ liệu sai hay đánh mất lịch sử/nguồn.

- **AC04:** Given bộ hành chính chính thức đã duyệt nguồn/version, when đổi tên
  hoặc địa giới cấp xã, then giữ đủ lịch sử SCD2 không chồng thời gian, tên cũ/mới
  ánh xạ đúng, cây 34 tỉnh/hai cấp hợp lệ. Same-version/different-content phải bị
  phát hiện. Lỗi ghi Bronze không công bố phiên bản serving mới. Spatial join dùng
  polygon thật, không tin province_code hoặc bbox thay cho biên giới.
- **AC05:** Given nguồn OSM/Wikidata/portal được duyệt, when nạp 100 bản ghi rồi
  5 thay đổi và replay, then Bronze giữ đúng phiên bản lịch sử, chạy lại không
  thêm trùng; watermark chỉ tiến sau commit. Chọn source/province/date range và
  backfill có nghĩa rõ ràng, không đổi thành recrawl dữ liệu hiện tại.
- **AC06:** Given một POI bị đổi tên/di chuyển và hai nguồn trùng 45m, when tạo
  Silver, then chọn phiên bản mới nhất theo source identity trước dedup, giữ ID
  đích ổn định, đủ alias/mapping/description, không phục hồi thuộc tính cũ đã bị
  nguồn mới gỡ. GE/schema/DQ gate thực thi contract; breaking change hoặc vượt
  ngưỡng lỗi batch chặn publish và giữ snapshot tốt trước đó.
- **AC07:** Given Gold A đã qua dbt/DQ và Silver B đến sau, when sync A, then chỉ
  publish snapshot được phê duyệt của A; mọi entrypoint kể cả bootstrap/manual
  đều cần release hợp lệ. Gold xuất đủ 5 dimensions/5 facts, đủ metrics/FK/grain,
  giữ các ngày lịch sử; time travel chọn snapshot ID hoặc timestamp, query/restore
  qua entrypoint thật trả đúng nội dung cũ đã biết. Lỗi giữa
  transaction không để lại partial serving. Hụt 50% POI bị chặn trước publication.
- **AC08:** Given bất kỳ Gold POI, when xem lineage, then truy ra đúng mọi bản ghi
  Bronze và snapshot Gold thực, không dùng URI/snapshot giả. Replay không nhân
  bản lineage/quarantine. STALE được cập nhật theo SLA ngay cả khi không có ingest
  mới. DAG truyền run/snapshot/date range, có giới hạn overlap, retry/backoff,
  timeout, lịch sử trạng thái và alert thất bại có thể đối soát.
- **AC09:** Given quarantine/feedback cần duyệt, when APPROVED_REPLAY hoặc
  DISCARDED, then kiểm tra tồn tại/quyền, lưu quyết định thật, replay bản sửa đúng
  một lần hoặc loại bỏ có audit; không chỉ trả RESOLVED. Admin export coverage
  CSV/Parquet theo approved release, đúng dữ liệu/provenance và source policy.
  Data Portal đọc được
  34 tỉnh, thiếu hours/price, lineage, source/time filters, search/affiliate marts,
  drill-down và queue; lỗi API có nút tải lại, trạng thái health phản ánh thực tế.

Nguồn: FR-ING-001/002, FR-TRN-001..003, FR-OBS-001..003,
FR-API-001, FR-UI-001, NFR-DE-001/002/004.

### US3 — Sự kiện không mất, không kẹt (P1)

- **AC10:** Given 10 sự kiện hợp lệ và 2 poison events gồm sai UUID/timestamp,
  when ingest, then đúng 10 vào Bronze và 2 vào DLQ; conversion nằm trong guarded
  validation. Restart sau data/DLQ write nhưng trước offset commit không mất hay
  nhân bản logical event. Cả feedback/search/affiliate/pipeline_trigger có luồng
  tiêu thụ/hành động. Producer bảo đảm durability; feedback được 202 chỉ khi đã
  lưu bền hoặc enqueue bền. Telemetry không chặn response search. Workload được
  ghi rõ phải đạt ingest <10s, không phải poll một batch mỗi 5 phút.

Nguồn: FR-ING-003, FR-API-002/003, NFR-DE-003, TC-DE-002/007.

### US4 — Tuyến đi và tri thức có căn cứ (P1; AI Planner giữ Should-Have của SRS)

- **AC11:** Given yêu cầu ngày/địa phương/ràng buộc, when gọi Planner, then có
  provider thật với bảy Gold tools, hậu kiểm POI/source/updated_at, kiểm tra giờ
  mở cửa/tính khả thi, Plan B và gợi ý giờ tự do quanh nơi lưu trú. Không biết
  địa phương phải hỏi lại/trả thiếu dữ liệu thay vì chọn top-4 toàn quốc. Giới hạn
  tối đa 8 vòng, timeout 60s, spend cap và metric token/latency/cost đo thật; cache
  lịch trình phổ biến có version. LLM lỗi vẫn có luồng chỉnh tay.
- **AC12:** Given Valhalla ngừng chạy, when route, then trả ROUTING_UNAVAILABLE
  hoặc degraded có cấu trúc; không chứng nhận thời gian Haversine là tuyến đường
  thật, không cache nó như kết quả thành công. Khi hoạt động, trả road geometry,
  distance/time đúng CAR/MOTORCYCLE/WALKING và FE vẽ geometry đó.
- **AC13:** Given câu hỏi về văn hóa/lịch sử/ẩm thực 5 hotspot, when RAG, then
  semantic embedding model/version/dimension tương thích HNSW, lấy Top-K từ
  corpus/thuộc tính đã xác minh và LLM tổng hợp có trích nguồn POI/source. Câu
  ngoài phạm vi, kể cả có tên POI giống, trả 'Chưa có thông tin xác minh'. Cả câu
  hỏi/context qua PII gate; usage đo thật. Đổi nội dung/alias/model phải refresh
  dù source timestamp không đổi; xóa/loại POI phải retire chunk, lỗi sync có retry
  và quan sát được, không bị nuốt thành SUCCESS.

Nguồn: FR-API-004, FR-AI-005, FR-UI-002/004/005, BRL-RAG-001,
NFR-AI-001, NFR-PERF-001/002, RSK-016, TC-DE-008, TC-APP-004/005.

### US5 — Tài chính không sai một đồng (P1)

- **AC14:** Given FOOD limit 2.000.000 và spend 1.700.000, then API/UI thống nhất
  WARNING_80_PERCENT và thanh tiến độ vàng; đạt 100% có BUDGET_EXCEEDED. Bốn nhóm
  VND và input/tổng tiền luôn nguyên, FE không làm mất độ chính xác. Hai writer
  đồng thời không ghi đè tổng chi hoặc tạo duplicate. Equal/custom/participant
  selection giữ tổng split đúng và sum(balance)=0, tối đa N-1 transfer. Đánh dấu
  đã trả rồi thêm expense mới không làm khoản đã trả thành nợ lần nữa. Trang
  trip có Finance/RAG, biểu đồ ngân sách, người gửi/nhận và link citation POI.

Nguồn: FR-FIN-001/002, FR-UI-004, NFR-FIN-001, UC-013/014, TC-APP-003/004.

### US6 — Guide và Affiliate đúng nguồn, đúng đối soát (P1)

- **AC15:** Given template/clone hợp lệ, when click affiliate, then creator lấy
  từ context server đã kiểm chứng, sub_id/context có integrity và link đúng POI;
  không nhận creator tùy ý từ query. Loại self-click đã xác định bằng actor/session
  và spam; không khẳng định nhận biết tuyệt đối người ẩn danh không có danh tính.
  Click chưa conversion chỉ là dự kiến; hoa hồng dựa net commission thực nhận,
  Last-Click 7 ngày, 35%/45%, T+45, ngày 15 kỳ kế tiếp, ngưỡng 200.000 VND, không
  chi trả lặp. Không thêm cổng thu tiền/booking OTA.
- **AC16:** Given Guide tạo template nhiều Gold stops hoặc khách muốn thuê chặng
  ngắn, then Studio chỉ thống kê nội dung của mình, clone giữ creator; traveler
  chọn đúng Guide/group size gửi inquiry, Guide xem inbox/đổi trạng thái liên hệ.
  Badge chỉ tăng một lần theo đóng góp đã duyệt có ID, có thu hồi. Live itinerary
  lưu selected stop, pin thật, meeting time/checklist/reminder, version hợp lệ;
  khách đang mở share nhận version/thông báo mới mà không reload tay.

Nguồn: FR-API-005/006, FR-UI-002/003/005, BRL-AFF-001/002,
BRL-GUIDE-001, UC-008/010..012, TC-APP-001/002.

### US7 — Hoàn tất luồng Web và bằng chứng nghiệm thu (P1/P2 theo FR nguồn)

- **AC17:** Given khách vào '/', when đăng nhập ba role, tạo/sửa metadata trip,
  kéo-thả 3 Gold POI, then route được tính lại có trạng thái pending/error rõ,
  share ẩn danh read-only không lộ Finance. Trip/share snapshot nhất quán với
  metadata/routes và chính sách version đã ghi. Lưu offline mở lại được nội dung
  lẫn app shell; network error không bị nhầm với link hết hạn/thu hồi. Dữ liệu
  giá/hours chưa biết không hiển thị như miễn phí; tên tỉnh cũ gọi alias resolver,
  zoom địa phương đúng; planner result lưu thành trip/chia sẻ/chỉnh tay được.
- **AC18:** Given dataset duyệt nguồn, then 5 hotspot có counts theo SRS:
  Đà Nẵng–Hội An 150–200, Hà Nội 150–200, Đà Lạt/Lâm Đồng 120–150,
  TP.HCM 150–200, Phú Quốc/An Giang 100–120; tổng 670–870 POI. Thuộc tính hours/
  price có bằng chứng, affiliate đủ 4 nhóm phù hợp và 2–3 template/hotspot; không
  điền giờ/giá giả để đạt chỉ tiêu. Contract OpenAPI khớp runtime supported APIs,
  enum/role/security/errors; browser test kiểm TC-APP-001..005 và smoke UI.
  Live replay/fault/concurrency tests có kết quả thật. Workload/version/quantile
  ghi rõ khi chứng minh Search/CRUD P95<300ms, spatial<500ms, RAG<6s,
  Planner<25s và streaming<10s; thiếu benchmark là chưa chứng minh, không phải
  mặc định fail hiệu năng.

## Edge cases, quyết định còn mở

- Bảo toàn watermark/offset commit order và idempotency qua crash/retry/overlap.
- Tên mới giống tên cũ, POI nằm biên giới/đảo, nguồn sửa tọa độ >150m, nguồn xóa
  hours/price, nhánh source INTERNAL_ONLY và alias/model thay đổi không đổi timestamp.
- Shared offline snapshot không được coi là chứng minh link còn hiệu lực khi
  offline; hiển thị thời điểm lưu, không cache PII/token/Finance trong public share.
- **D01:** OQ-010 (freshness theo nhóm thuộc tính), OQ-025 (Kafka/Iceberg retention)
  vẫn TBD. Dùng config/test fixture hiện hữu có ghi giả định, không tự đổi thành
  chính sách nghiệp vụ chính thức; production retention cần quyết định trước bật.
- **D02:** Chọn provider/model embedding và dimension 768/1536 theo SRS trước
  migration/index/re-embed; dữ liệu/code hiện là hash-384. Không trộn vector version.
  **Đã chốt 2026-12-16 (T028):** Chuẩn hóa schema `knowledge_rag_chunks` sang `VECTOR(768)` (index HNSW `vector_cosine_ops`) làm dimension mặc định (hỗ trợ cấu hình `768` hoặc `1536` theo SRS; từ chối `384`). Embedding version định danh theo `{provider}:{model}:{dimension}` (mặc định offline/test `mock:semantic-768-v2:768`, production hỗ trợ `openai` `text-embedding-3-small` / `gemini` `text-embedding-004` ở 768 dims). Migration `0007_rag_embedding_contract` xóa toàn bộ vector cũ khác 768 dims (`vector_dims(embedding) <> 768`) trước khi `ALTER` sang `VECTOR(768)` và thêm `content_hash` + `is_active` để re-embed/tombstone an toàn, không trộn `hash-384` và không ảnh hưởng bảng `destinations` (Gold serving).
- **D03:** SRS đòi user trips ở itinerary_clones_and_live nhưng code dùng demo_trips/
  trip_stops. Lập mapping/bridge tương thích hoặc xin chốt amendment trước migration
  lớn; không rewrite working storage chỉ để giống tên bảng. Share snapshot version
  phải được định nghĩa rõ trước thay đổi link cũ.
  **Đã chốt 2026-12-16 (T026):** Giữ `demo_trips`/`trip_stops`/`demo_itinerary_drafts`/`demo_share_links` làm compatible user-trip storage bridge (không rewrite phá dữ liệu hiện hữu vào `itinerary_clones_and_live`); share link áp dụng chính sách `LATEST_SYNCED_DRAFT` với `snapshot_version` tăng đơn điệu mỗi lần đồng bộ (`PATCH /trips/{tripId}`, `PUT /trips/{tripId}/stops`, `POST /trips/{tripId}/plan-b`, `POST /trips/{tripId}/share`), đồng thời chuẩn hóa các draft legacy thiếu metadata khi đọc read-only mà không làm hỏng link cũ và không lộ dữ liệu Finance.
- **D04:** Chốt nguồn/geometry chính thức và ToS/licensing cho Wikidata/portal,
  tải dataset chỉ khi nguồn đã duyệt; không chạy crawl toàn quốc trong audit này.
  **Đã chốt 2026-12-12:** HDX COD-AB v01 (2026-02-18), 34/3.317,
  CC BY-IGO 3.0, attribution Cục Đo đạc, Bản đồ và TTĐL VN / FAO / OCHA HDX,
  không ngụ ý chứng thực. NSO và thanglequoc/vietnamese-provinces-database
  v5.2.0/v2.4.1 (MIT metadata/crosswalk) đối soát inventory 34/3.321;
  geometry thiếu phải ghi log/quarantine, không bịa polygon. Geofabrik ODbL
  chỉ bổ sung khi cần, không crawl toàn quốc. Wikidata CC0 structured data,
  pin ingest/snapshot timestamp, User-Agent app/version/contact, <=4 req/s,
  timeout<=60s, API<=50 items/request; ảnh Commons cần license riêng nếu lấy.
  NSO tham chiếu giới hạn; sapnhap.bando.com.vn và csdl.vietnamtourism.gov.vn
  chỉ QA thủ công, tuyệt đối không tự scrape.
- **D05:** 'Tức thì' Live chưa có số SLA; giữ bounded refresh/push có test hai client,
  ghi bound dùng trong test và chốt trước nghiệm thu. Không tự hứa push khi chỉ GET.
  **Đã chốt 2026-12-26 (T036):** Dùng kết hợp `ETag`/`since_version` polling (`304 Not Modified` khi không đổi) trên `GET /api/v1/guide/live-shared/{shareToken}` và bounded SSE stream `GET /api/v1/guide/live-shared/{shareToken}/events` (`poll_interval_seconds` 0.1–10.0s, mặc định 1.0s, `max_events` tối đa 50) để client khách nhận cập nhật Plan B/pin/checklist/reminder mà không cần reload tay; link bị thu hồi/hết hạn trả `410 Gone` trên cả hai kênh.
- **D06:** Net commission/Last-Click cần input conversion/settlement đã xác thực từ
  đối tác; trước tích hợp dùng fixture đối soát có audit, tuyệt đối không coi click
  là tiền đã nhận. Giới hạn nhận diện self-click ẩn danh phải được ghi rõ.
  **Đã chốt 2026-12-26 (T031/T032):** Dùng endpoint admin-only `POST /api/v1/affiliate/conversions/reconcile` (mặc định `reconciliation_source="partner_fixture"`, idempotent theo `external_conversion_id`) để ghi nhận conversion xác thực, Last-Click 7 ngày, 35%/45% net commission thực nhận, T+45 và ngày 15 tháng kế tiếp; `POST /api/v1/guide/payouts/schedule` tạo ledger `guide_payout_batches` khi `mature_unpaid_vnd >= 200.000` VND (không chi tiền thật). Giới hạn nhận diện self-click ẩn danh: chỉ chặn xác định khi trùng `actor_user_id` hoặc `session_hash` đã ghi nhận của Guide trong Redis (`affiliate:guide_session:{guide_id}`, TTL 7 ngày); người ẩn danh đổi thiết bị/IP/UA không có danh tính không thể đảm bảo nhận diện tuyệt đối 100%.
- Các legacy role/B2B route đã có là compatibility cần kiểm chứng; không thêm
  B2B thương mại hoặc xóa endpoint cũ một cách mặc định.

## Definition of done

Từng task trong [tasks.md](tasks.md) chỉ đánh dấu xong sau regression fail-first,
test phù hợp và entrypoint thật; lưu lệnh/kết quả/skip trong evidence. Không lấy
kết quả offline để kết luận national readiness, live SLO hay hoàn thành 100% SRS.
SRS gốc và các ledger cũ giữ nguyên; bộ spec này theo dõi phần còn thiếu.
