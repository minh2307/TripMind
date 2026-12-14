# Plan — SRS 2.2.1 gap closure

**Spec:** [spec.md](spec.md) · **Evidence:** [audit.md](audit.md)
**Trạng thái:** T001–T023 và phụ thuộc T049 đã triển khai/kiểm chứng; xem [execution.md](execution.md) và [phase2-evidence.md](phase2-evidence.md). T024–T048/T050–T052 vẫn còn mở.

## Cách tiếp cận

Rà từng FR trên code/caller/test thực, thêm task cho acceptance còn thiếu và giữ
nguyên các feature ledger hoàn thành. Không dùng lệnh converge append-only vào
feature tooling cũ: chưa có một feature full-SRS đã implement đủ prerequisites
để chạy converge nguyên bản. Tạo một feature gap-closure trong hệ `.specify/`
hiện hữu, không tạo hệ spec thứ hai. Constitution hiện là template chưa điền;
root AGENTS.md và SRS là guardrails đang áp dụng, không coi template là policy.

Không chọn rewrite toàn hệ thống vì phần lõi đã tồn tại; không chỉ thay text ID
vì các lỗi nằm ở runtime semantics. Mỗi task triển khai mở rộng helper/module
hiện hữu, có test fault/negative case theo acceptance. Không cài dependency trong
audit; khi implement kiểm tra dependency có sẵn trước, cập nhật pin/build nếu cần.

## Thứ tự và điểm chặn

1. **Safety/correctness:** PII, session/rate/access, popup HTML, paid settlements,
   concurrent Finance và enum cảnh báo. Các lỗi này có thể xảy ra dù happy-path pass.
2. **Data publication:** contract release pin snapshot + source identity/geography;
   DQ, quarantine, Kafka durability; đầy đủ Gold marts/history. Sync chỉ đọc release
   PASS; chạy đồng thời A/B không thể lấy nhầm latest Silver.
3. **API/AI:** bbox/policy và lỗi độc lập; Valhalla thực; trip/share consistency;
   provider boundary Planner/RAG với telemetry thật, versioned vector re-embedding.
4. **Guide/Affiliate:** creator integrity và earned-commission ledger; inquiry,
   badge, templates/live version/pin/reminder. Fixture partner trước live đối tác.
5. **Web:** metadata/drag/recompute/road geometry, offline, Finance/RAG, Explore,
   Guide workspace, Data Portal. Reuse `apps/web`, không tạo frontend mới.
6. **Data + gates:** Golden Seed đúng nguồn, OpenAPI parity, frontend harness,
   browser + opt-in disposable service/fault tests, performance report.

Task có dependency riêng ở tasks.md; các phase không bắt buộc chạy tuần tự toàn bộ.
Không gắn [P] khi cùng sửa một shared router/core/schema hoặc cùng DB release.
Khi bắt đầu implementation mới chọn branch/worktree riêng theo root rules; không
đổi branch hiện tại chỉ để ghi backlog. SQL baseline/migrations đã merge giữ
nguyên, đọc sql/AGENTS.md trước mọi thay đổi DB; dùng migration additive có rollback.

## Contracts và ranh giới kỹ thuật

- **Session:** dùng resolver chung cho cả mandatory/optional/public Bearer; JWT
  có session identity và TTL phù hợp, Redis lưu trạng thái tối thiểu, logout/revoke
  server side. Xác định fail policy khi Redis down, không âm thầm bypass protected
  writes. Giữ public landing/search/share đúng phạm vi đã định.
- **Event acceptance:** 202 cần durable enqueue; dùng hạ tầng DB/Kafka hiện có
  và cơ chế retry có ID trước khi thêm service mới. Telemetry best effort phải có
  policy đo được, không làm cache-hit search đợi Kafka timeout. DLQ không chứa PII
  thô công khai; giữ reference an toàn cho stewardship và topic/partition/offset.
- **Release:** manifest pin source/Silver aliases/mappings + mọi Gold table
  snapshot, DQ/dbt result, run/date/version và metrics. Gate trước serving, transaction
  atomic cho DB, cache/embedding sau commit là job observable/retriable. Bootstrap
  và manual entrypoint dùng cùng gate; immutable ID không dùng 'latest' literal.
- **Silver/Gold:** collapse newest source identity trước dedup, stable canonical
  mapping, polygon join hai cấp; preserve descriptions/aliases/provenance. Model
  facts có explicit processing date/grain, incremental history và full metric schema;
  release marker tránh đọc nhiều table từ các run khác nhau.
- **Finance:** serialize mutation theo trip/category, ledger settled payment
  không bị DELETE khi tính lại open transfers; integer VND xuyên API/UI, strict
  custom-split sum; shared data vẫn không join Finance.
- **Attribution:** creator lấy từ server context đã kiểm tra, POI link theo registry,
  conversion/net settlement được audit và idempotent, payout chỉ từ mature unpaid
  earnings; không tự động chi tiền thật hoặc thêm OTA payments.
- **Planner/RAG:** provider adapters nhỏ, configured model/dimension; deterministic
  fake chỉ trong test, không gắn metric SUCCESS giả cho production. Verify source/
  attribute eligibility, redact question/context, bounded tool loops/time/spend;
  source/context refs ở citation resolve được thành POI. Chốt D02/D03 trước migration.
- **Live/share/offline:** owner ID view khác public token view; kiểm version và
  chọn một cơ chế delivery tối thiểu đáp ứng D05, không thêm event stack mới khi
  cơ chế hiện có đủ. Share version policy và expiry/revoke rõ; cache read-only
  snapshot không chứa secret và ghi thời điểm lưu, phân biệt network vs 404/410.
- **OpenAPI:** kiểm method + normalized path parameter names + auth/status/schema,
  không so chuỗi `{id}`/`{tripId}` một cách máy móc. Các route tương lai không ghi
  là đã có, legacy route chỉ thay sau compatibility review.

## Verification khi triển khai

- Mỗi bug: regression phải fail trên baseline, pass sau fix, test preserve behavior
  cũ. Mỗi slice: command thật CLI/API/browser tương ứng, kiểm fail/retry/ownership.
- `make PYTHON=.venv/bin/python verify test`; frontend typecheck, build,
  noninteractive lint và browser runner sau khi đã cấu hình runner.
- Testcontainers/disposable PostGIS/MinIO/Iceberg/Kafka/Redis/Valhalla, chỉ bật
  `RUN_INTEGRATION_TESTS=1` với endpoint riêng được chuẩn bị. Không dùng production.
- `TC-DE-001..008`, `TC-NAT-001..003`, `TC-APP-001..005`; thêm poisoned timestamp,
  list-PII, paid-then-new-expense, writer race, A/B publish race, revoked share,
  guest self-click context, provider outage, changed-model embeddings.
- k6 có version dataset/workload/concurrency/quantiles/error rate và exact result;
  ngưỡng từ NFR, không lấy 1 request hoặc bộ seed 10 POI làm benchmark toàn quốc.
- Hunk review, byte/hash check các tài liệu/task cũ và user-owned .gitignore;
  không update checkbox triển khai dựa trên audit hiện tại.

## Chuyển giao

[tasks.md](tasks.md) là backlog còn mở, mỗi task có gap/AC/source/path/dependency/check.
Bắt đầu từ T001–T008 và contract T009, sau đó chọn một slice có dependency đủ.
Quyết định D01..D06 được xử lý tại task liên quan trước khi bật production; không
cần quyết định chúng để hoàn tất việc rà soát và lập backlog này.
