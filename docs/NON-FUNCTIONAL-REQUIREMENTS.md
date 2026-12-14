# NON-FUNCTIONAL REQUIREMENTS — TripMind Data Platform

- **Project:** TripMind — National-Scale Tourism Data Lakehouse, Local Guide Hub & Affiliate Travel Platform
- **Document ID:** `NFR-TRIPMIND-001`
- **Version:** `2.1.0-draft`
- **Status:** `READY FOR APPROVAL`
- **Phase:** Phase C — Data Lakehouse, Local Guide Hub & Affiliate Architecture
- **Single Source of Truth:** [SRS.md](file:///home/nguyen-son-minh/Downloads/TripMind%20AI/docs/SRS.md)
- **Last Updated:** `2026-12-10`

---

| NFR ID | Category | Requirement Statement | Target Measurement | Verification Method | Priority |
|---|---|---|---|---|---|
| `NFR-DE-001` | Pipeline Idempotency | Mọi Airflow DAG (`Bronze -> Silver -> Gold -> PostGIS`) phải idempotent khi chạy lại hoặc backfill cùng tham số ngày/tỉnh. | `0` bản ghi trùng khi replay 2 lần liên tiếp | Pytest replay test trên MinIO Iceberg + PostGIS | `Must-Have` |
| `NFR-DE-002` | Data Quality & Contracts | Great Expectations & dbt tests phải chặn 100% breaking schema change và bản ghi sai tọa độ VN trước khi chạm Gold. | `100%` lỗi schema/tọa độ bị chặn sang Quarantine | Pytest fault-injection schema drift test | `Must-Have` |
| `NFR-DE-003` | Streaming Throughput | Kafka consumer xử lý micro-batch sự kiện `poi_feedback_events`, `search_telemetry_events` & `affiliate_click_events` và cô lập message hỏng sang DLQ. | Độ trễ ingest Bronze `< 10 s`; `0` message drop | Kafka Testcontainers integration test | `Must-Have` |
| `NFR-DE-004` | Lineage & Freshness | `100%` bản ghi Gold truy vết ngược được về Bronze (`DataLineageRecord`) và cập nhật cờ `is_stale` theo SLA (`OQ-010`). | `100%` lineage completeness | DuckDB/PostGIS lineage verification test | `Must-Have` |
| `NFR-PERF-001` | Serving Performance | Gold Data REST API (`FastAPI` + PostGIS GiST/trigram + Redis) đáp ứng tìm kiếm không gian toàn quốc 34 tỉnh với độ trễ thấp. | CRUD/Search P95 `< 300 ms`; Spatial BBox/Radius P95 `< 500 ms` | `k6` load test trên dữ liệu mô phỏng toàn quốc | `Must-Have` |
| `NFR-PERF-002` | AI Demo Latency | Thin AI Travel Demo hoàn thành chuỗi tool-calling trong ngưỡng an toàn, không làm ảnh hưởng Gold Data API khi AI/LLM chậm. | AI E2E P95 `< 25 s`; hard timeout `60 s`; max `8` tool loops | Pytest latency & fault-isolation test | `Should-Have` |
| `NFR-SEC-001` | Security & PII | Xác thực JWT và phân quyền RBAC 3 vai trò (`TRAVELER` / `TOUR_GUIDE` / `ADMIN`); chặn 100% self-click Affiliate; PII (`email`, `password_hash`, `ip_raw`) bị redact trước khi đẩy vào Kafka, application logs và External LLM (`Nghị định 13/2023/NĐ-CP`). | `0` rò rỉ PII; `100%` truy cập trái quyền bị chặn `401/403` | Log/Kafka payload audit & RBAC security tests | `Must-Have` |
| `NFR-AI-001` | AI Grounding | Thin AI Travel Demo chỉ dùng `destination_id` từ Gold DB và khoảng cách/thời gian từ `Valhalla`. | `0%` hallucination trên bộ test kiểm định | Automated Pytest tool-trace verification | `Must-Have` |
| `NFR-AVAIL-001` | Graceful Degradation | Khi External LLM hoặc Valhalla gián đoạn, Data Pipeline (`Airflow/Kafka/Iceberg`) và Gold Data API vẫn hoạt động bình thường `100%`. | `0` lỗi 500 trên Gold Data API khi tắt AI Service | Fault-injection test tắt AI/Valhalla | `Must-Have` |
