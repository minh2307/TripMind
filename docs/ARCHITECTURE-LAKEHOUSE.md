# LAKEHOUSE & DATA PLATFORM ARCHITECTURE — TripMind Data Platform

- **Deliverable ID:** `CROSS-02` (Sprint Week 1)
- **Version:** `2.1.0-draft`
- **Reference:** [SRS.md](file:///home/nguyen-son-minh/Downloads/TripMind%20AI/docs/SRS.md), [DATA-REQUIREMENTS.md](file:///home/nguyen-son-minh/Downloads/TripMind%20AI/docs/DATA-REQUIREMENTS.md)
- **Last Updated:** `2026-12-10`

---

## 1. Kiến trúc 4 Tầng (Enterprise Tourism Data Lakehouse & Thin Apps)

1. **Ingestion & Event Streaming Layer:**
   - **Batch/Incremental Connectors (`Python`):** Kiểm duyệt `DataSource` (`tos_approved = true`, `redistribution_policy`), đọc `IngestionWatermark`, extract delta từ OpenStreetMap (Overpass/Geofabrik), Wikidata/Wikipedia, GSO/GADM (`34` tỉnh/2 cấp), và Cổng du lịch công khai — ưu tiên làm giàu sâu **5 điểm nóng Golden Seed (`OQ-026`)**: TP. Đà Nẵng (cụm Đà Nẵng–Hội An), TP. Hà Nội, Tỉnh Lâm Đồng (Đà Lạt), TP. Hồ Chí Minh, Đảo Phú Quốc (tỉnh An Giang mới). Ghi idempotent vào `bronze.raw_poi_events` (Apache Iceberg trên MinIO S3 qua `PyIceberg`).
   - **Event Streaming (`Apache Kafka KRaft`):** 5 topic chuẩn (`poi_feedback_events`, `search_telemetry_events`, `affiliate_click_events`, `pipeline_trigger_events`, `dlq_events`). FastAPI redact PII trước khi produce; micro-batch consumer đọc và commit offset chỉ sau khi commit Iceberg thành công.

2. **Medallion Lakehouse & Quality Gate (`MinIO S3` + `Apache Iceberg` + `PyIceberg` + `DuckDB` + `Great Expectations` + `dbt`):**
   - **Bronze (`Immutable`):** Phân vùng `(source_name, province_code, days(collected_at))` cho batch và `days(event_time)` cho stream (`stream_poi_feedback`, `stream_search_telemetry`, `stream_affiliate_clicks`). Lưu `payload_checksum` cho idempotency & replay.
   - **Silver (`DuckDB` + `Great Expectations`):** Chuẩn hóa UTF-8 NFC & unaccent, Spatial Join gắn `administrative_unit_id` (34 tỉnh/2 cấp), khử trùng đa nguồn (`ST_DWithin <= 150m` + name similarity `>= 0.82`), lưu `DestinationAlias` và `DestinationSourceMapping`. Great Expectations kiểm định Schema Contract & tọa độ VN; breaking schema dừng DAG bảo vệ Gold; row lỗi vào `quarantine.poi_quarantine`.
   - **Gold (`dbt-duckdb` + `PyIceberg`):** Xây dựng Star Schema (`dim_administrative_unit` SCD2, `dim_destination`, `dim_data_source`, `dim_date`, `dim_affiliate_partner`, `fct_poi_snapshot_daily`, `fct_provincial_coverage`, `fct_data_quality_run`, `fct_search_demand_daily`, `fct_affiliate_attribution_daily`) và publish snapshot Gold lên Iceberg qua bước `PyIceberg` tách bạch để hỗ trợ Time Travel.

3. **Orchestration & Observability (`Apache Airflow`):**
   - **6 DAGs chuẩn:**
     1. `dag_admin_units_sync` *(manual-triggered — SCD2 34 tỉnh/2 cấp)*
     2. `dag_bronze_ingestion_incremental` *(scheduled + backfill `(source, province_code, date_range)`)*
     3. `dag_kafka_feedback_microbatch` *(micro-batch Kafka -> Bronze + DLQ)*
     4. `dag_silver_transform_dq` *(DuckDB Spatial Dedup + Great Expectations + Quarantine)*
     5. `dag_dbt_gold_marts` *(dbt Star Schema + Affiliate Attribution Marts + Iceberg snapshot)*
     6. `dag_gold_serving_sync` *(guarded by Volume Anomaly Gate `<= 20%` drop)*
   - Lưu `DataLineageRecord` (OpenLineage-compatible) nối `bronze_object_uri -> silver_record_id -> gold_destination_id` và gắn `is_stale` theo SLA (`OQ-010`).

4. **Operational Serving, Traveler & Tour Guide Apps (`PostgreSQL/PostGIS` + `Redis` + `FastAPI` + `Valhalla` + `Next.js`):**
   - `dag_gold_serving_sync` thực thi atomic upsert từ Gold Iceberg sang PostGIS (GiST + trigram) và invalidate Redis cache.
   - `FastAPI` phục vụ Gold Places API (Spatial Search, Alias Resolution, Lineage, Coverage 34 tỉnh), Auth JWT + RBAC 3 vai trò (`TRAVELER`, `TOUR_GUIDE`, `ADMIN`), Feedback -> Kafka, Affiliate Redirect 4 nhóm (`sub_id`, chống self-click), Tour Guide Hub (Lịch trình thổ địa, Live Itinerary Plan B, ghim cổng đón, Micro-tour inquiry) và AI Travel Planner (7 tools + `Valhalla` + Plan B + cache tuyến phổ biến).
   - `Next.js` hiển thị: (1) Traveler Discovery Map + AI Planner + Plan B + Offline cơ bản (`/`), (2) Guide Studio + Live Tour + Commission Dashboard (`/guide/studio`), (3) Data Coverage & Lineage Portal (`/data-portal`).

---

## 2. Sơ đồ Luồng Dữ liệu & Phụ thuộc DAGs

```mermaid
flowchart LR
    D1["dag_admin_units_sync\n(Manual Trigger - SCD2)"] --> D4["dag_silver_transform_dq\n(DuckDB + Great Expectations)"]
    D2["dag_bronze_ingestion_incremental\n(Watermark + Backfill)"] --> D4
    D3["dag_kafka_feedback_microbatch\n(Feedback + Telemetry + Affiliate Clicks -> Bronze + DLQ)"] --> D4
    D4 -- "Schema / Row Error" --> QR["quarantine.poi_quarantine"]
    D4 -- "DQ Pass" --> D5["dag_dbt_gold_marts\n(Star Schema + 34-Province Coverage + Affiliate Marts)"]
    D5 --> AG{"Volume Anomaly Gate\n(drop <= 20%)"}
    AG -- "Alert" --> AL["SystemAlert (Blocked)"]
    AG -- "Pass" --> D6["dag_gold_serving_sync\n(Atomic PostGIS Upsert + Redis Flush)"]
```

---

## 3. Phân bổ Port, Service Blueprint & Docker Compose Profiles

Cụm hạ tầng local phân theo **3 Docker Compose profiles** (`lakehouse`, `streaming`, `serving-demo`) để tối ưu RAM:

| Service | Image / Stack | Port | Profile | Vai trò |
|---|---|---|---|---|
| `minio` | `minio/minio` | `9000`, `9001` | `lakehouse` | S3-compatible Lakehouse Storage (`tripmind-lakehouse`) |
| `iceberg-rest` | `tabulario/iceberg-rest` | `8181` | `lakehouse` | Iceberg REST Catalog cho PyIceberg / DuckDB / dbt |
| `postgres` | `postgis/postgis:16-3.4` | `5432` | `lakehouse` / `serving-demo` | Operational Gold DB, Guide/Affiliate Store, Metadata & Airflow Backend |
| `airflow` | `apache/airflow:2.9` | `8080` | `lakehouse` / `orchestration` | DAG Orchestration (`LocalExecutor`) |
| `kafka` | `apache/kafka` (KRaft) | `9092` | `streaming` | Event streaming (`poi_feedback`, `search_telemetry`, `affiliate_click`, `pipeline_trigger`, `dlq_events`) |
| `redis` | `redis:7-alpine` | `6379` | `serving-demo` | API Cache, Popular AI Route Cache, Valhalla Cache & Rate Limiter |
| `valhalla` | `ghcr.io/gis-ops/docker-valhalla` | `8002` | `serving-demo` / `routing` | Routing Engine OSM Vietnam (`CAR`, `MOTORCYCLE`, `WALKING`) |
| `api` | `Python 3.12 / FastAPI` | `8000` | `serving-demo` | Gold Places API, RBAC, Affiliate Redirect, Guide Hub & AI Planner |
| `web` | `Next.js` | `3000` | `serving-demo` | Traveler Map/Plan B, Guide Studio & Data Coverage Portal |
