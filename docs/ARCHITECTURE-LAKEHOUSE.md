# LAKEHOUSE & DATA PLATFORM ARCHITECTURE — TripMind Data Platform

- **Deliverable ID:** `CROSS-02` (Sprint Week 1)
- **Version:** `2.0.0-draft`
- **Reference:** [SRS.md](file:///home/nguyen-son-minh/Downloads/TripMind%20AI/docs/SRS.md), [DATA-REQUIREMENTS.md](file:///home/nguyen-son-minh/Downloads/TripMind%20AI/docs/DATA-REQUIREMENTS.md)
- **Date:** `2026-12-10`

---

## 1. Kiến trúc 4 Tầng (Enterprise Tourism Data Lakehouse)

1. **Ingestion & Event Streaming Layer:**
   - **Batch/Incremental Connectors (`Python`):** Đọc `DataSource` (`tos_approved = true`), lấy `IngestionWatermark`, extract delta từ OpenStreetMap (Overpass/Geofabrik), Wikidata/Wikipedia, GSO/GADM (`34` tỉnh/2 cấp), và Cổng du lịch công khai. Ghi idempotent vào `bronze.raw_poi_events` (Apache Iceberg trên MinIO S3).
   - **Event Streaming (`Apache Kafka KRaft`):** 4 topic chuẩn (`poi_feedback_events`, `search_telemetry_events`, `pipeline_trigger_events`, `dlq_events`). FastAPI redact PII trước khi produce; micro-batch consumer đọc và commit offset chỉ sau khi commit Iceberg thành công.
2. **Medallion Lakehouse & Quality Gate (`MinIO S3` + `Apache Iceberg` + `DuckDB` + `Great Expectations` + `dbt`):**
   - **Bronze (`Immutable`):** Phân vùng `(source_name, province_code, days(collected_at))`. Lưu `payload_checksum` cho idempotency & replay.
   - **Silver (`DuckDB` + `Great Expectations`):** Chuẩn hóa UTF-8 NFC & unaccent, Spatial Join gắn `administrative_unit_id` (34 tỉnh/2 cấp), khử trùng đa nguồn (`ST_DWithin <= 150m` + name similarity `>= 0.82`), lưu `DestinationAlias` và `DestinationSourceMapping`. Great Expectations kiểm định Schema Contract & tọa độ VN; breaking schema dừng DAG bảo vệ Gold; row lỗi vào `quarantine.poi_quarantine`.
   - **Gold (`dbt-duckdb` + `Iceberg`):** Xây dựng Star Schema (`dim_administrative_unit` SCD2, `dim_destination`, `dim_data_source`, `dim_date`, `fct_poi_snapshot_daily`, `fct_provincial_coverage`, `fct_data_quality_run`, `fct_search_demand_daily`) kèm Time Travel snapshots.
3. **Orchestration & Observability (`Apache Airflow`):**
   - **6 DAGs chuẩn:**
     1. `dag_admin_units_sync` *(manual-triggered)*
     2. `dag_bronze_ingestion_incremental` *(scheduled + backfill params)*
     3. `dag_kafka_feedback_microbatch` *(every 5 min)*
     4. `dag_silver_transform_dq` *(triggered by Bronze/Streaming)*
     5. `dag_dbt_gold_marts` *(triggered by Silver)*
     6. `dag_gold_serving_sync` *(guarded by Volume Anomaly Gate `<= 20%` drop)*
   - Lưu `DataLineageRecord` nối `bronze_object_uri -> silver_record_id -> gold_destination_id` và gắn `is_stale` theo SLA.
4. **Operational Serving & Thin Consumption (`PostgreSQL/PostGIS` + `Redis` + `FastAPI` + `Valhalla` + `Next.js`):**
   - `dag_gold_serving_sync` thực thi atomic upsert từ Gold Iceberg sang PostGIS (GiST + trigram) và invalidate Redis cache.
   - `FastAPI` phục vụ Gold Data API (Spatial Search, Alias Resolution, Lineage, Coverage 34 tỉnh, B2B `X-API-Key` + rate limit, Feedback -> Kafka) và Thin AI Travel Demo (7 tools + `Valhalla`).
   - `Next.js` hiển thị Data Coverage & Lineage Portal (`/data-portal`), MapLibre POI Explorer & Thin AI Demo (`/`).

---

## 2. Sơ đồ Luồng Dữ liệu & Phụ thuộc DAGs

```mermaid
flowchart LR
    D1["dag_admin_units_sync\n(Manual Trigger - SCD2)"] --> D4["dag_silver_transform_dq\n(DuckDB + Great Expectations)"]
    D2["dag_bronze_ingestion_incremental\n(Watermark + Backfill)"] --> D4
    D3["dag_kafka_feedback_microbatch\n(Kafka -> Bronze + DLQ)"] --> D4
    D4 -- "Schema / Row Error" --> QR["quarantine.poi_quarantine"]
    D4 -- "DQ Pass" --> D5["dag_dbt_gold_marts\n(Star Schema + 34-Province Coverage)"]
    D5 --> AG{"Volume Anomaly Gate\n(drop <= 20%)"}
    AG -- "Alert" --> AL["SystemAlert (Blocked)"]
    AG -- "Pass" --> D6["dag_gold_serving_sync\n(Atomic PostGIS Upsert + Redis Flush)"]
```

---

## 3. Phân bổ Port & Service Blueprint (Chuẩn bị Tuần 2 `CROSS-06`)

| Service | Image / Stack | Port | Vai trò |
|---|---|---|---|
| `minio` | `minio/minio` | `9000`, `9001` | S3-compatible Lakehouse Storage (`tripmind-lakehouse`) |
| `iceberg-rest` | `tabulario/iceberg-rest` | `8181` | Iceberg REST Catalog cho DuckDB / Python / dbt |
| `kafka` | `apache/kafka` (KRaft) | `9092` | Event streaming (`poi_feedback_events`, `search_telemetry_events`, `dlq_events`) |
| `postgres` | `postgis/postgis:16-3.4` | `5432` | Operational Gold DB, Metadata Store & Airflow Backend |
| `redis` | `redis:7-alpine` | `6379` | API Cache, Valhalla Distance Cache & B2B Rate Limiter |
| `airflow` | `apache/airflow:2.9` | `8080` | DAG Orchestration (`LocalExecutor`) |
| `valhalla` | `ghcr.io/gis-ops/docker-valhalla` | `8002` | Routing Engine OSM Vietnam (`CAR`, `MOTORCYCLE`, `WALKING`) |
| `api` | `Python 3.12 / FastAPI` | `8000` | Gold Data API, B2B Gateway & Thin AI Consumer |
| `web` | `Next.js` | `3000` | Data Coverage & Lineage Portal + Thin Map/AI Demo |
