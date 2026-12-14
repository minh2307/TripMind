# OPEN QUESTIONS — TripMind Data Platform

- **Project:** TripMind — National-Scale Tourism Data Lakehouse, Local Guide Hub & Affiliate Travel Platform
- **Document ID:** `OQ-TRIPMIND-001`
- **Version:** `2.1.0-draft`
- **Status:** `READY FOR APPROVAL` *(15 Resolved / Superseded — 2 Non-Blocking Deferred)*
- **Phase:** Phase C — Data Lakehouse, Local Guide Hub & Affiliate Architecture
- **Single Source of Truth:** [SRS.md](file:///home/nguyen-son-minh/Downloads/TripMind%20AI/docs/SRS.md)
- **Last Updated:** `2026-12-10`

---

## 1. Các quyết định đã chốt & Cập nhật theo định hướng `v2.1.0-draft`

- **`OQ-001` (Địa bàn toàn quốc):** Bao phủ toàn bộ `34` đơn vị hành chính cấp tỉnh và cấp xã trực thuộc (`Nghị quyết 202/2025/QH15`) theo mô hình SCD Type 2 kèm alias 63 tỉnh/huyện cũ.
- **`OQ-002` & `DE-Pivot` (Phạm vi lõi DE vs Downstream App):** Giữ lõi **Tourism Data Lakehouse (`MinIO + Iceberg + Kafka + Airflow + DuckDB + dbt + Great Expectations`)** và **Gold Data / Serving API (`FastAPI + PostGIS`)**; bổ sung hệ sinh thái **Traveler Discovery/Plan B**, **Local Guide Hub** & **Affiliate Non-OTA 4 nhóm**; đẩy thương mại hóa B2B Gold Data API, `M6`, `M7`, `M8`, `M9` và OTA booking sang **Downstream / Future Scope**.
- **`OQ-007`, `OQ-008`, `OQ-009`, `OQ-014`, `OQ-021`:** Giữ nguyên các quyết định về LLM (`Gemini 2.5 Flash` / `GPT-4o-mini`, `Ollama` cho local/CI) + spend cap, MapLibre/Valhalla, 3+ nguồn POI hợp pháp + `redistribution_policy`, ẩn danh hóa PII theo Nghị định `13/2023/NĐ-CP`, và danh mục hành chính GSO + OSM/GADM.
- **`OQ-024` (Chính sách chia sẻ hoa hồng Affiliate cho Người dẫn tour — `Resolved 2026-12-10`):** Tính trên hoa hồng ròng thực nhận (**Net Commission**) — **35% HDV Thường / 65% Nền tảng**; **45% Thổ địa xác thực / 55% Nền tảng**; **100% Nền tảng** cho click nguồn chung (`PLATFORM_DIRECT`). Cửa sổ phân bổ **7 ngày Last-Click**; đối soát chu kỳ **T+45 ngày** (chi trả ngày 15 tháng kế tiếp, ngưỡng rút tối thiểu **200.000 VND**); loại **100% self-click**. *(Thương mại hóa B2B Gold Data API đẩy sang Future Scope)*.
- **`OQ-026` (Danh sách 5 điểm nóng Golden Seed MVP — `Resolved 2026-12-10`):** ~670–870 POI chuẩn hóa sâu đầu tiên tại: (1) **TP. Đà Nẵng** [cụm Đà Nẵng–Hội An, 150–200 POI], (2) **TP. Hà Nội** [150–200 POI], (3) **Tỉnh Lâm Đồng** [trọng tâm Đà Lạt, 120–150 POI], (4) **TP. Hồ Chí Minh** mở rộng [150–200 POI], (5) **Đảo Phú Quốc** [tỉnh An Giang mới, 100–120 POI].

---

## 2. Defer to Design / TBD (`2` items — Non-Blocking)

| ID | Description | Impact | Owner | Required Decision | Status |
|---|---|---|---|---|---|
| `OQ-010` | Chu kỳ refresh (`refresh cadence`) và ngưỡng gắn cờ `STALE` theo từng nhóm thuộc tính (giờ mở cửa, giá vé, mô tả). | Cảnh báo độ tươi trên Gold/UI và lịch chạy Airflow DAG. | Data Engineer / PO | Chốt số ngày SLA freshness theo nhóm thuộc tính khi cấu hình DAG/dbt. | `Defer to Design / TBD` |
| `OQ-025` | Chính sách retention chi tiết cho Iceberg snapshots (Time Travel window) và Kafka topic retention. | Dung lượng lưu trữ MinIO & Kafka disk retention. | Data Engineer | Chốt số ngày giữ snapshot & Kafka log retention trong Docker/Prod config. | `Defer to Design / TBD` |
