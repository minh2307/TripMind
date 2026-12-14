# Phase 2 — Gold release evidence (T009, T020, T021, T022)

Ngày kiểm chứng: 2026-12-12. Không commit/push/deploy, không sửa SQL migration history.

## T009 — Manifest và evidence gate

`gold_release.py` ghi manifest vào Iceberg `gold.release_manifests`, ID SHA-256
bất biến của nội dung. Manifest pin 5 input source/quarantine snapshots, cả 3
Silver tables và 10 Gold tables. `latest`, thiếu table/snapshot, snapshot không
có thật, trạng thái chưa PASS, evidence thiếu hoặc thuộc snapshot/run khác đều
bị từ chối. DQ/schema phải cùng Silver run; dbt/volume phải cùng Gold run.

Gate yêu cầu kết quả GE thực (số expectation, số lỗi, tỷ lệ batch và threshold),
schema compatibility, số model/test dbt, volume rowcount khớp Silver snapshot.
Serving còn kiểm tra bản ghi `data_quality_runs` persisted PASS/no schema drift
và Silver pipeline SUCCESS. Runner chạy `dbt run` và `dbt test`, đọc
`run_results.json`; không tạo PASS từ literal mặc định. Empty input là snapshot
Iceberg rỗng được commit thật, không dùng ID 0/none/latest.

RED đã chạy: import helper chưa tồn tại; history helper chưa tồn tại; evidence
khác snapshot bị chấp nhận; generic `metrics={'checked':1}` bị chấp nhận. Tất cả
đã GREEN trong regression suite.

## T020 — Đủ marts, lịch sử và query CLI

Gold Iceberg có đủ 5 dimensions/5 facts, đầy đủ trường từ dbt, coverage percentages,
grains/FK checks. Processing date truyền bằng dbt vars. Date dimension có event
dates; nationwide/unscoped search giữ lại với nullable admin FK. History merge
giữ ngày cũ và dimension keys được facts cũ tham chiếu; rerun thay đúng partition,
kể cả partition POI rỗng. Output snapshot ID lấy từ chính handle vừa commit,
không đọc `latest` sau khi ghi toàn bộ tables.

Live fixture build ngày 10 và 11 giữ cả `20261210,20261211`; search ngày 9 vẫn
có 1 unscoped search/1 zero-result. CLI `scripts/gold_release.py query` chạy trong
process thật với snapshot ID và timestamp; cả hai trả `Known old 0` sau khi phiên
bản mới đã tồn tại. Không chỉ kiểm tra kiểu list.

## T021 — Publication, rollback, tombstone và cache retry

Mọi entrypoint serving yêu cầu `release_id`; bootstrap tạo tested release từ DQ
rồi publish. Legacy noarg/override bypass bị từ chối. Runner/serving đọc đúng
pinned Silver và Gold, kiểm Bronze lineage trước approve/publication. PostgreSQL
advisory transaction lock serialize publication; POI, aliases, mappings, lineage,
active pointer và cache outbox commit cùng transaction.

Live tests xác nhận:

- Silver/Gold B đã tới nhưng publish A vẫn trả `Known old 0`.
- Failure trigger tại active-pointer update (sau POI writes) rollback toàn bộ
  serving; tên và pointer B giữ nguyên.
- Drop 20% được phép; drop 50% bị chặn, active count/pointer cũ giữ nguyên và có
  VOLUME_ANOMALY alert. Threshold fixture mặc định 0.20.
- 2 POI rời release được tombstone `serving_active=FALSE`, vẫn giữ FK của reference
  đã có; API filtering được root xử lý và kiểm chứng riêng.
- Cache fault giữ durable PENDING + attempts + alert; retry thành công chuyển
  SUCCESS. Invalidation bao gồm `gold:*` và `rag:*`.
- CLI `restore` chạy process thứ hai, đọc manifest/catalog thật, qua cùng gate và
  khôi phục serving/Gold về `Known old 0`; historical snapshot IDs không bị sửa.

Giữ post-commit RAG sync hiện hữu. Downstream failure được alert, pipeline PARTIAL
và task raise để retry; không nuốt lỗi thành SUCCESS. Content/model hashing và
retirement toàn diện vẫn thuộc T030.

## T022 — Lineage và freshness

Mỗi Silver contributor phải giải được exact Bronze ingestion row tại pinned
snapshot; so source name/record/checksum, kể cả primary source. Unknown source,
thiếu mapping hoặc checksum sai chặn approve/publication. URI là locator thật
`iceberg://bronze.raw_poi_events/snapshots/<id>/rows/<ingestion_id>`.
Lineage lưu cả Bronze snapshot/ingestion ID, Gold snapshot, source identity và
release ID. Deterministic lineage UUID tránh nhân bản khi replay cùng release.

Live test publish A nhiều lần giữ đúng 10 lineage rows; từng row có Bronze IDs
thật. Clock advance sang 2027-02-01, không ingest mới, scheduled callable đổi cả
10 POI sang STALE và invalidate cache. Freshness SLA dùng cấu hình hiện hữu
30 ngày cho fixture; D01 chưa được biến thành policy nghiệp vụ production.

## Lệnh và kết quả

- `.venv/bin/python -m pytest tests/unit/test_gold_release.py tests/unit/test_silver_current_state.py tests/unit/test_silver_dq_gate.py tests/integration/test_sprint2_e2e.py tests/integration/test_sprint4_guide_affiliate_e2e.py -q`
  → **23 passed, 6 skipped**, 5.10s. Skip là legacy live Docker suite chưa bật
  RUN_INTEGRATION_TESTS; không suy ra đã chạy các legacy API acceptance đó.
- `.venv/bin/python -m pytest tests/unit/test_gold_release.py -q`
  → **9 passed**, 1.96s (real local Iceberg snapshots/catalog).
- `DUCKDB_EXTENSION_DIRECTORY=/tmp/tripmind-phase2-duckdb GOLD_PHASE2_DATABASE_URL=postgresql://phase2@127.0.0.1:35433/phase2 .venv/bin/python -m pytest tests/integration/test_gold_release_phase2.py -q -x`
  → xem kết quả cuối phía dưới. PostgreSQL/PostGIS instance disposable riêng;
  mỗi fixture tạo schema UUID riêng và không drop/reset database.
- Targeted Ruff trên Gold helper/runner/serving/lakehouse, CLI/bootstrap, migration
  0004 và tests liên quan → **All checks passed**.
- `git diff --check` → **exit 0**; đã đọc diff theo hunk của các file sở hữu.

DuckDB extensions dùng bản đã có trong image, copy vào `/tmp`; không cài dependency.
Iceberg là SqlCatalog + local warehouse thật (Parquet/metadata/snapshots), không
phải live MinIO/REST deployment. Redis outage/recovery và RAG downstream fault
được inject ở boundary; không coi đây là benchmark Redis/embedding provider.
Không kết luận national readiness, production policy, SLO hay toàn bộ SRS hoàn tất.

Kết quả live cuối (sau strict evidence, primary-source lineage, RAG fault/retry):
**2 passed, 9 warnings, 49.92s; exit 0**. Mỗi build chạy **10 dbt models và
52 dbt tests**, các `test_results.json` được đọc có toàn bộ status `pass`.
Warnings là PyIceberg empty overwrite/deprecation và GX/Marshmallow deprecation;
không có failure bị bỏ qua. Final compileall trên các entrypoint/helper mới
và `git diff --check` đều **exit 0**.

Final review correction: restore now atomically selects the approved historical
release pointer/serving contents; it does not rewind individual mutable Gold
heads. New builds read history from an approved manifest. See phase2-evidence.md
for final nine-case live proof and the pinned-admin/source-selection corrections.
