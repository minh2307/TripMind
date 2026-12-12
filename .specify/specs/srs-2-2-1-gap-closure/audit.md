# Audit code ↔ SRS 2.2.1-draft

**Ngày:** 2026-12-11 · **Code:** `9bbbcdf`, `chore/cross-05-python-tooling`.
**Nguồn yêu cầu:** [docs/SRS.md](../../../docs/SRS.md), bản đồng bộ Google Docs
modified 2026-12-10T14:59:35.136Z. [spec.md](spec.md) định nghĩa AC còn thiếu,
[tasks.md](tasks.md) có 52 task còn mở. Audit chỉ tạo bốn file của feature này;
không sửa ứng dụng, contract runtime, SQL, Google Docs hoặc task ledger cũ.

## Kết luận và phương pháp

Repo có nhiều implementation thật: một FastAPI, đủ sitemap Next.js, trip CRUD,
Gold POI validation, Valhalla client/cache, Finance integer VND, Guide/template/
affiliate tracking, vector SQL/HNSW, OSM live connector, PyIceberg writes,
watermarks/checksums, Silver dedup/quarantine, 10 dbt models, six Airflow DAGs,
20% anomaly gate, PostGIS transaction và structured logging. Không tạo lại chúng.

Đã rà **23 FR và 10 NFR** theo code/caller/test; chưa FR nào có đủ bằng chứng
đáp ứng toàn bộ mô tả/flows/acceptance của SRS. 'Partial' không có nghĩa thiếu
toàn bộ chức năng. Các bất đồng trực tiếp được gắn contradicts; chưa chạy live
hoặc benchmark được ghi unverified, không suy ra fail hiệu năng/triển khai.

Ba phần source inspection độc lập: backend, frontend, pipelines/dbt; root đối
chiếu các điểm trọng yếu, source FR và coverage task. Các probe đơn lẻ ở dưới
khác với bộ test hiện hữu. Code chính là bằng chứng; tên sprint/task xong không
chứng minh SRS xong. Constitution `.specify/memory/constitution.md` là template,
không áp các nguyên tắc placeholder như policy; dùng root AGENTS.md.

## Bao phủ 23 yêu cầu chức năng

| SRS | Phần đã có | Khoảng còn thiếu / trạng thái | Gaps → task chính |
|---|---|---|---|
| FR-ING-001 | Admin sync SCD2, parent check, aliases; `pipelines/tripmind_de/admin_units_sync.py:58` | Partial: 34 tỉnh bbox/9 xã mẫu, không full official geometry; source/version/commit-order/rename alias chưa đủ | G09 → T011/T012/T047 |
| FR-ING-002 | ToS, checksum, bounded real OSM, watermark sau Bronze; `pipelines/tripmind_de/bronze_ingestion.py:118` | Partial: Wikidata/portal còn seed, scheduled config chưa hợp lệ mặc định, date-range backfill/concurrency chưa đủ | G10 → T013/T014 |
| FR-ING-003 | 3 topic consumer, schema, idempotent event writes/offset-after-write; `pipelines/tripmind_de/kafka_microbatch.py:127` | Partial/contradicts: poison date thoát DLQ, poll5phút, trigger chưa xử lý, durability/PII thiếu | G01/G12 → T001/T017/T018/T019 |
| FR-TRN-001 | UTF8/WGS84 helpers, hours/VND parser,150m/name dedup,alias/mapping; `pipelines/tripmind_de/silver_transform_dq.py:211` | Partial: không newest-source collapse/spatial join2cấp, ID thay theo tên/tọa độ, description bị rơi | G08/G09 → T010/T012 |
| FR-TRN-002 | Custom schema/coordinate checks, quarantine/DQ rows; `pipelines/tripmind_de/contracts.py:71` | Partial/contradicts: GE không execute, >30% lỗi vẫn passed, state/replay quarantine chưa thật | G11 → T015/T016 |
| FR-TRN-003 | 10 dbt models/test run, Iceberg snapshots; `pipelines/tripmind_de/gold_dbt_runner.py:264` | Partial: chỉ4table rút gọn tớiIceberg, history/dates/global-search totals thiếu, timestamp selector chưa có và chưa exact restore proof | G07/G13 → T009/T020/T021 |
| FR-OBS-001 | 6 DAG/import/retry edges, lifecycle JSON logs; `tests/airflow/test_dags.py:19` | Partial: conf/snapshot/date handoff, overlap/run isolation, exponential retry/timeout/failure alert/persisted histories thiếu | G15 → T014/T023 |
| FR-OBS-002 | Source mappings, lineage rows/API, age flags; `pipelines/tripmind_de/gold_serving_sync.py:217` | Partial: URI/snapshot giả, completeness/replay uniqueness chưa gate, freshness không tự cập nhật theo thời gian | G14 → T022 |
| FR-OBS-003 | 34-province coverage model,20% gate/SystemAlert; `pipelines/tripmind_de/gold_serving_sync.py:22` | Partial: so Silver/current serving thay pinnedGold, publish mấtpercentages, Gold analytics/export chưa đủ | G07/G13/G28 → T020/T021/T045/T046 |
| FR-API-001 | Transaction destination/aliases/mappings, cache invalidation; `pipelines/tripmind_de/gold_serving_sync.py:241` | Contradicts core release path: đọc latest Silver, không testedGold; bootstrap bỏ dbt; failure/cache retriable proof thiếu | G07 → T009/T021 |
| FR-API-002 | Keyword/admin aliases,radius/provenance/lineage/cache; `services/api/app/modules/destinations/router.py:58` | Partial: bbox/policy filtering thiếu, telemetry chặn read, SLO chưa đo | G16 → T019/T024/T052 |
| FR-API-003 | bcrypt/JWT signup/login,RBAC guards,hashedB2B revoke/rate; `services/api/app/core/security.py:85` | Partial: không activeRedisJWT/session/rate choBearer/public; nestedPII và accepted_local không durable | G01/G02/G12 → T001/T002/T003/T019 |
| FR-API-004 | Gold tools/trip CRUD/2draft/share/PlanB/Valhalla client; `services/api/app/modules/trips/router.py:328` | Partial: fixedtop4 thayLLM, planner owner thiếu, fallback giảgrounded, storage/share consistency lệch | G03/G17/G18/G24 → T004/T025/T026/T027/T037/T042 |
| FR-API-005 | 4partners/redirect/sub_id/events,integer35/45split; `services/api/app/modules/guide_affiliate/router.py:173` | Partial/contradicts: spoofcreator/selfclick, genericlinks, click coi earned, LastClick/T45 không enforce | G20/G21 → T031/T032/T044 |
| FR-API-006 | profile/template/publish/clone,liveversion/PlanB,pin,createinquiry; `services/api/app/modules/guide_affiliate/router.py:588` | Partial: publicUUIDbypass, badge count khôngunique, inbox/checklist/reminder/delivery chưa đủ | G03/G22/G23 → T004/T033/T034/T035/T036/T043/T044 |
| FR-FIN-001 | 4categories,strictinteger,exact80/100status,ownercheck; `services/api/app/modules/finance/service.py:12` | Core present, partial: concurrent write totals risk; UI enum sai và progress chưa đủ | G06/G26 → T007/T008/T039 |
| FR-FIN-002 | equal/custom/remainder,sum0,≤N-1transfers,ownercheck; `services/api/app/modules/finance/service.py:63` | Core math present, partial: newexpense xóa paidstate, recompute race; UI onlyequal/allparticipants | G05/G06/G26 → T006/T007/T039 |
| FR-AI-005 | pgvector cosine TopK/HNSW,hash384sync,citation/refusal; `services/api/app/modules/rag/router.py:82` | Partial: chưasemanticmodel/LLM,UNVERIFIED vẫngrounded,content/model/alias/deletion refresh thiếu | G08/G19 → T010/T028/T029/T030/T040 |
| FR-UI-001 | Admin gate,coverage/run/quarantine calls,manualUUIDlineage; `apps/web/src/app/data-portal/page.tsx:63` | Partial: analytics/filter/drill/review/retry/health thật thiếu | G11/G28 → T016/T045/T046 |
| FR-UI-002 | MapLibre/POI/provenance/feedback/planner/RAG/APIcalls; `apps/web/src/app/explore/page.tsx:99` | Partial: aliasquery/unknownhours,saveplan/PlanB/free-time,offline và attributionluồngkhách thiếu | G04/G20/G25/G27 → T005/T038/T041/T042/T044 |
| FR-UI-003 | Guide gate/publish/livePlanB/commissiondashboard; `apps/web/src/app/guide/studio/page.tsx:88` | Partial: listsallguides,multi-stop/pickup/receivedinquiry/livecontrols chưa đúng | G22/G23 → T035/T036/T043/T044 |
| FR-UI-004 | TripFinancePanel budget/members/expenses/settlements; `apps/web/src/components/TripFinancePanel.tsx:65` | Partial: warningenum/customsplit/chart; RAG ởExplore khôngtrip,citation khônglink | G06/G26 → T008/T039/T040 |
| FR-UI-005 | Đủroutes,publiclanding,role redirect,trips/share; `apps/web/src/lib/auth.tsx:39` | Partial: RedisJWT,metadataPATCH/drag/recompute/roadshape/live/offline thiếu | G02/G18/G23/G24/G25 → T002/T025/T026/T036/T037/T038 |

## Finding inventory và bằng chứng

Evidence là path:line tại baseline trên; phân loại theo gap thực tế, priority
phục vụ thứ tự task, không sửa priority gốc Must/Should của FR.

| Gap | Loại / ưu tiên | Bằng chứng và hệ quả | Task |
|---|---|---|---|
| G01 | partial / P0 | `services/api/app/core/pii.py:29` recurses dict nhưng bỏ list; feedback arbitrary suggested_fields tại `modules/destinations/router.py:327` đi Kafka. Direct probe xác nhận leak list email. | T001 |
| G02 | missing / P0 | `services/api/app/core/security.py:85,165,211`: Bearer chỉ decode, rate chỉ nhánhAPIkey; `modules/auth/router.py:82,151` không sessionRedis; `apps/web/src/lib/auth.tsx:128` logout local; `services/api/app/core/config.py:19,24,31` có development credential defaults, chưa có production validation guard (không chép giá trị vào report). | T002/T003 |
| G03 | partial / P0 | `services/api/app/modules/demo_ai/router.py:53,128` dùng trip_id không ownercheck; `modules/guide_affiliate/router.py:618` public liveUUID không token. Trip/Finance ownerguards đã có và phải giữ. | T004 |
| G04 | partial / P0 | `apps/web/src/components/PoiMap.tsx:95` setHTML nội suy POI label từ data ngoài; sink chưa escape. Chưa chứng minh exploit đã đi qua toàn ingest. | T005 |
| G05 | contradicts / P0 | `services/api/app/modules/finance/router.py:197,202,624,737` delete/recreate transfers is_settled=FALSE khi thêm expense; gross balances không subtract paid. Code path xác định; chưa chạy DB sequence live. | T006 |
| G06 | partial / P0/P1 | `modules/finance/router.py:104,386,608` aggregate-write không triplock: risk lostcachedtotal khi parallel; `TripFinancePanel.tsx:218` đợi WARNING_80/EXCEEDED_100 khác `finance/service.py:12` WARNING_80_PERCENT/BUDGET_EXCEEDED. Concurrency chưa tái hiện live, enum mismatch xác định. | T007/T008 |
| G07 | contradicts / P0 | `pipelines/tripmind_de/gold_serving_sync.py:59,64` literal snapshot và readSilver; `pipelines/dags/dag_dbt_gold_marts.py:32` không pinrelease; `scripts/bootstrap_infra.py:190` Silver→sync bỏdbt. Transaction DB có, input testedGold coherent thì chưa. | T009/T021 |
| G08 | partial / P1 | `pipelines/tripmind_de/duckdb_spatial.py:86` đọc fullBronze; `silver_transform_dq.py:232,245` richness ưu tiên/canonicalID theo mutabletextcoords; `:254,270` chọn description rồi không output. | T010 |
| G09 | partial / P1 | `pipelines/data/admin_units_vn_2025.json:6,41` bbox34provinces/9communes; `admin_units_sync.py:85,185,259,264` sameversionignore/DB-beforeBronze; `silver_transform_dq.py:88,146` không gọi polygonhelperproduction. | T011/T012 |
| G10 | missing/partial / P1 | `pipelines/tripmind_de/ingestion_job.py:17,25` Wikidata/portal seed; `pipelines/dags/dag_bronze_ingestion_incremental.py:27,30` liveOSM+ALL+bboxNone default; `lakehouse.py:301,318` read-before-append race. OSM network/retry/watermark đã implement. | T013/T014 |
| G11 | missing/partial / P0/P1 | `contracts/silver/silver_destination.contract.yaml:70` threshold30%; `silver_transform_dq.py:323,326,336` passedTrue/publish dù ratiofail; GE khôngexecute. `modules/analytics/router.py:100` chỉauditACK, randomquarantineIDs tại Silver:167. | T015/T016 |
| G12 | contradicts/partial / P0/P1 | `kafka_microbatch.py:23,74` validator khôngFormatChecker/conversion ngoàiDLQ; `:59,68` rawPII/errors; DAG:21 poll5phút; topics tại :174 khôngtrigger. `db/kafka_bus.py:48,65` khôngacksall/synchronous; `destinations/router.py:351` accepted_local không durablewrite. | T001/T017/T018/T019 |
| G13 | partial / P1 | `pipelines/tripmind_de/gold_dbt_runner.py:255,289,351` resetDB/publish4tables/mấtmetrics; `dbt/models/gold/gold_fct_poi_snapshot_daily.sql:1` CURRENT_DATEfulltable; `gold_fct_search_demand_daily.sql:10` innerjoindrop global; `gold_dim_date.sql:3` thiếueventdates; `pipelines/tripmind_de/lakehouse.py:331` chỉ nhận snapshot_id, chưa timestamp selection. | T020 |
| G14 | partial / P1 | `silver_transform_dq.py:200` URIchecksum khôngobject thật; `gold_serving_sync.py:59,190,194,217` defaultsnapshot/skipsource/duplicate lineage; `gold_dim_destination.sql:18` stale theo oldstatus, khôngclockscan. | T022 |
| G15 | partial / P1 | `pipelines/dags/dag_bronze_ingestion_incremental.py:40`, `dag_silver_transform_dq.py:31`, `dag_dbt_gold_marts.py:32` trigger khôngconf/snapshot; `gold_dbt_runner.py:255` sharedpath/reset. Run statuses/timeout/backoff/overlap/failurealert chưa đủ, structuredlogs đã tốt. | T014/T023 |
| G16 | partial / P1 | `services/api/app/modules/destinations/router.py:58,175,270` radius nhưng khôngbbox/policyfilter; `:53` telemetrypublish chặn cảcachehit; provenance/aliases có thật. | T019/T024 |
| G17 | missing/partial / P2 | `services/api/app/modules/demo_ai/router.py:73,76,146` top4POI và metricconstant; tools chưa full7toolLLM/constraints/free-time/popularcache/deadline. Không gọi providerthật. Gold validation helper có thật. | T027 |
| G18 | contradicts/partial / P0/P1 | `modules/demo_ai/tools.py:124,137,150` bỏroadshape, Haversineassumedtime/cache; `demo_ai/router.py:125` groundedTrue; `modules/trips/router.py:328,352,389` PATCH/share draftcoherence. Storage lệch SRS cần D03, không blindrewrite. | T025/T026 |
| G19 | missing/partial / P1 | `modules/rag/service.py:34,94,111`, `router.py:72,83,101` hash/concatenate và unverifiedgrounded; `pipelines/tripmind_de/rag_embeddings_sync.py:13,157` hash384/timestamp-onlyskip; `gold_serving_sync.py:245` swallow syncerror. pgvectorTopK/HNSW tồn tại. | T028/T029/T030 |
| G20 | partial/contradicts / P0 | `modules/guide_affiliate/router.py:106,173,202,208` genericpartnerlink/callercreator/anonymousselfclick; `apps/web/src/app/explore/page.tsx:537` links khôngitinerary/creator/Beareractor. Clone attribution helper có nhưng web chưa nối đúng. | T031/T044 |
| G21 | contradicts / P0 | `modules/guide_affiliate/router.py:213,224,730,757` defaultcommission mỗi click vào eligiblethreshold; expires/due timestamp chỉ lưu, không conversion/netreceived/LastClick/T45 reconciliation flow. | T032 |
| G22 | partial / P1 | `modules/guide_affiliate/router.py:344,426,495,666` badgecountkhôngunique,allpublishedlist,createinquiryonly; `apps/web/src/app/guide/studio/page.tsx:73,113,164` ownerstats toànpublic/singlestop/selfinquiry. | T033/T034/T035/T043 |
| G23 | missing/partial / P1 | `apps/web/src/app/shared/[shareToken]/page.tsx:44` fetchonce; `guide/studio/page.tsx:144` hardcodedpin/stop0; backend `guide_affiliate/router.py:588,642` versionpersistGET có, delivery/checklist/reminder chưađủ. | T036/T044 |
| G24 | partial / P1 | `apps/web/src/app/trips/[id]/page.tsx:92,114` up/downstate+manualsave, khôngmetadataPATCH/dragautorecompute; `components/PoiMap.tsx:103` straightline. API distance/time thật khiValhallaavailable, không phải toànbộ routing giả. | T026/T037 |
| G25 | partial / P1 | `apps/web/src/app/shared/[shareToken]/page.tsx:219` saveOfflineTrip nhưng load:44 khôngreadcache; app-shelloffline chưacó; `lib/auth.tsx:73` mọi lỗi refresh đều remove token. Personaltrip cachefallback đãcó. | T038 |
| G26 | partial / P1 | `components/TripFinancePanel.tsx:168` equal/allmembers-only; `app/trips/[id]/page.tsx:29,341` builder/finance khôngRAG; `app/explore/page.tsx:699` citation spans khônglink. Budget API/customsplit và RAG endpoint đãcó. | T008/T039/T040 |
| G27 | partial / P2 | `app/explore/page.tsx:102,256` oldprovincetext→q thayadminresolver; `lib/api.ts:67` NULL='Miễn phí/Chưa rõ'; Explorer thiếuhours/saveAI/PlanB/free-time. `explore/page.tsx:165` queuedtoast dù accepted_local. | T041/T042 |
| G28 | partial / P1 | `app/data-portal/page.tsx:67,193,230,450` limitedqueue/hardcodedhealth; `modules/analytics/router.py:28,100` servingSQLcoverage/auditonlyresolution; chưaanalytics marts/source-time/drill/feedbackworkflow. ManualUUIDlineage vàAdmingate đãcó. | T016/T045/T046 |
| G29 | missing / P1 | `pipelines/data/seed_bronze_pois.json` inventory:10source rows/6provinces,khôngLâmĐồng/AnGiang; admin fixture9xã. Scope cần670–870POI/5hotspots,4affiliategroups,2–3templates/hotspot; chưađủdataset/nghiệmthu. | T047 |
| G30 | missing/partial / P1 | `specs/openapi/gold-data-api.v1.yaml`16paths vs appfactory47 (31missing); `apps/web/package.json:5` khôngtest, lintinteractive; `.github/workflows/ci.yml:40` Python/dbtonly. Chưabrowser/scale/faultproofđủ; offlinepass không chứngminhSLO. | T048/T049/T050/T051/T052 |

Đường dẫn rút gọn `modules/*`/`db/*` ở bảng Gxx thuộc `services/api/app/`;
`app/*`/`components/*`/`lib/*` frontend thuộc `apps/web/src/`;
pipeline filenames không prefix thuộc `pipelines/tripmind_de/`;
Gold SQL filenames thuộc `dbt/models/gold/`. Các line refs là thời điểm audit.

## 10 NFR và bằng chứng cần thêm

| NFR | Hiện trạng và task kiểm chứng |
|---|---|
| NFR-DE-001 | Có checksum/eventdedup; sourceidentity/history,quarantine,lineage,replayrace chưađủ. T010/T013/T016/T017/T020/T021/T051. |
| NFR-DE-002 | CustomDQ có; GE,fullschema,ratio/spatialgate thiếu. T012/T015/T016/T051. |
| NFR-DE-003 | Schedule5phút trái<10s; poison/DLQ/durability gaps. T017/T018/T019/T052. |
| NFR-DE-004 | Mappings/ageflags có; snapshot/URI/completeness/periodicfreshness thiếu. T022/T030/T051. |
| NFR-PERF-001 | ChưađoP95Search300ms/Spatial500ms/RAG6s; syncKafka trong readpath là risk, không kếtluậnmọitruyvấnfail. T019/T024/T029/T052. |
| NFR-PERF-002 | Plannerfake metrics/khôngdeadlinefull; P95<25s chưađo. T027/T052. |
| NFR-SEC-001 | Ownerfinance,bcrypt,hashedshare/RBAC có; PII/session/access/affiliate/map gaps. T001..T005/T019/T024/T029/T031/T051. |
| NFR-AI-001 | GoldIDcheck có; estimatedrouting certified/LLMtooltrace thiếu. T025/T027/T029/T051. |
| NFR-AVAIL-001 | CorekhôngphụthuộcLLM nhưng syncKafka latency/fakefallback/swallowedretry chưađúng. T019/T021/T025/T030/T051. |
| NFR-FIN-001 | Strictinteger/sum0/equalcustom/≤N-1 math cótest; paidhistory/concurrency/UI cònthiếu. T006/T007/T008/T039/T051. |

## Các kiểm tra đã thực sự chạy

| Lệnh/check | Kết quả quan sát |
|---|---|
| `timeout 120s make PYTHON=.venv/bin/python verify test` (ngoài sandbox) | Exit0: Ruff pass;152unit pass;validation6contracts/16paths/5Kafkaschemas/8StarDDL pass;full152pass/27skip,2upstreamdeprecationwarnings. |
| `./node_modules/.bin/tsc --noEmit --incremental false` từ apps/web | Exit0. Sandbox in thêm stream-fd warning, không TypeScript errors. |
| `npm run lint` từ apps/web | Exit1, hỏi cấu hình ESLint tương tác; không cài/configure trong audit. |
| `PYTHONPATH=services/api .venv/bin/python` tạo `create_app().openapi()` và đọc YAML | 47runtimepaths,16storedpaths,31missing ởcontract;0storedpathabsent. Đây là path inventory, chưa method/schema parity. |
| Python pure probe `strip_pii_keys` trên list-of-dicts synthetic | PII list recursion gap=True; không log giá trị PII thật. |
| Python real JSONSchema Draft202012Validator + datetime conversion | InvalidUUID/date được validate=True, conversion ValueError=True. Không gọiKafka/DB. |
| JSON asset inventory và code/caller/test reads | 34province/9communes,10POI seed rows; pipeline/backend/frontend evidence như bảng. |

Lần `make verify test` đầu trong sandbox đứng ở FastAPI TestClient, được ngắt
bằng Ctrl-C (exit130); không coi là code failure hay pass. Lần chạy bounded ngoài
sandbox ở trên đã hoàn tất. Không bật RUN_INTEGRATION_TESTS, không crawl/tải bộ
địa giới, không provider/API live calls, không live DB writes/load test, không
browser interaction/build trong audit. Các bản test live cũ ở ledger feature
khác chỉ là lịch sử, không thay cho evidence mới của full SRS.

## Bảo toàn và handoff

- Signup không cấp ADMIN; legacy aliases không tự coi là privilege escalation.
- Không có bằng chứng public Finance leak: publicshare selects itinerary, ordinary
  trip/finance có ownerguard. Chỉ ghi lỗi planner/live UUID ở G03.
- Giữ phép greedy≤N-1 được SRS cho phép; không thêm yêu cầu global optimum.
- Không thêm expense edit/delete, OTA checkout, geocoding/weather service mới,
  PDF export hoặc B2B commercial vào backlog khi SRS không đòi MVP này.
- D01..D06 ở spec ghi quyết định nguồn/SLAs/model/storage/partner/live-bound;
  không sửa SRS gốc để hợp thức hóa implementation hiện tại.
- File/task ledgers cũ và user .gitignore được hash trước/sau để bảo toàn.
  `.specify/` đang ignored: artifact có ở workspace, chưa stage/commit/push.

## Kiểm chứng bộ tài liệu sau review

- `python3 /tmp/validate_tripmind_gap_docs.py`: PASS; 52 ID task duy nhất và còn
  mở, mọi dependency tồn tại/không vòng, 30 gap + 18 AC có task, bảng 23 FR/10 NFR
  khớp SRS; 54 full-path evidence references có file/line hợp lệ, link nội bộ và
  whitespace đúng. Hash 16 file có trước (SRS, spec/plan/task cũ, .gitignore)
  giữ nguyên. Các path shorthand được giải thích ở trên, không tính vào số54.
- `git diff --check`: PASS. Git diff của tracked files chỉ còn .gitignore đã có
  trước tác vụ; không stage/commit user changes hoặc file ignored.
- Independent review đã kiểm frontend evidence và handoff: sửa seed asset path,
  thêm acceptance/task export CSV/Parquet và timestamp selection. T020 kiểm query
  historical snapshot/timestamp; T021 phụ thuộc T020 mới chạy gated restore và
  chứng minh known old contents, tránh phụ thuộc vòng về semantic.
- Source inspection thêm production credential validation vào AC02/T002/G02;
  chỉ ghi rủi ro default config, không sao chép secret hay khẳng định deploy thật
  đang dùng default. Cả bốn file là tài liệu mới; 52 task triển khai vẫn chưa làm.
