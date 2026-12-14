# ASSUMPTIONS & DEPENDENCIES — TripMind Data Platform

- **Project:** TripMind — National-Scale Tourism Data Lakehouse, Local Guide Hub & Affiliate Travel Platform
- **Document ID:** `ASM-TRIPMIND-001`
- **Version:** `2.1.0-draft`
- **Status:** `READY FOR APPROVAL`
- **Phase:** Phase C — Data Lakehouse, Local Guide Hub & Affiliate Architecture
- **Single Source of Truth:** [SRS.md](file:///home/nguyen-son-minh/Downloads/TripMind%20AI/docs/SRS.md)
- **Last Updated:** `2026-12-10`

---

| ID | Nội dung giả định / Ràng buộc phụ thuộc | Trạng thái |
|---|---|---|
| `ASM-001` | Phạm vi địa lý bao phủ toàn bộ **34 đơn vị hành chính cấp tỉnh** và cấp xã trực thuộc theo Nghị quyết `202/2025/QH15` (`01/07/2025`), lưu trữ SCD Type 2 kèm alias 63 tỉnh/huyện cũ. | `Confirmed` |
| `ASM-002` | Sản phẩm kết hợp lõi **Tourism Data Lakehouse**, **Local Guide Hub** và **Affiliate Non-OTA 4 nhóm dịch vụ**; tuyệt đối không đặt phòng/vé, thanh toán trực tuyến hay quản lý tồn kho. Thương mại hóa B2B Gold Data API (Multi-Tenant Billing, Commercial API Key Tiering) cùng `M6/M7/M8/M9` thuộc **Downstream / Future Scope**. | `Confirmed (v2.1.0 Alignment)` |
| `ASM-003` | Hệ thống sử dụng stack DE chuẩn Production: `MinIO (S3) + Apache Iceberg + PyIceberg + Apache Kafka (KRaft) + Apache Airflow + Python/DuckDB + dbt + Great Expectations + PostgreSQL/PostGIS + Redis + FastAPI + Next.js`. | `Confirmed (DE-First Pivot)` |
| `ASM-004` | Dữ liệu POI được nạp từ 3+ nguồn hợp pháp (`OSM`, `Wikidata/Wikipedia`, `Cổng du lịch công khai`), kiểm duyệt `tos_approved = true` và `redistribution_policy` (`OPEN_SHARE_ALIKE`, `INTERNAL_ONLY`, `COMMERCIAL_CLEARED`). | `Confirmed (OQ-009)` |
| `ASM-005` | Không nguồn đơn lẻ nào có đủ 100% giờ mở cửa/giá vé cho 34 tỉnh; thuộc tính thiếu được giữ `NULL` kèm `UNVERIFIED` (tuyệt đối không điền giả). | `Confirmed Principle` |
| `ASM-006` | Mọi API serving, RBAC (`TRAVELER`, `TOUR_GUIDE`, `ADMIN`), Affiliate Tracking, Guide Hub và AI Planner hợp nhất trên `Python / FastAPI` (loại bỏ `Java Spring Boot`). | `Confirmed (DE-First Pivot)` |
| `ASM-007` | External LLM chính là `Gemini 2.5 Flash` hoặc `GPT-4o-mini` (có spend cap, cache tuyến phổ biến & PII redaction); `Ollama` chỉ dùng cho local dev / CI mock test (`OQ-007`). | `Confirmed (OQ-007)` |
| `ASM-008` | Bản đồ dùng `OpenStreetMap + MapLibre GL JS`; định tuyến dùng `Valhalla` hỗ trợ `CAR`, `MOTORCYCLE`, `WALKING` (`OQ-008`). | `Confirmed (OQ-008)` |
| `ASM-009` | Trong giai đoạn MVP, ưu tiên dữ liệu sâu Golden Seed (`~670–870 POI`) tại **5 điểm nóng du lịch trọng điểm (`OQ-026`)**: TP. Đà Nẵng (Đà Nẵng–Hội An), TP. Hà Nội, Tỉnh Lâm Đồng (Đà Lạt), TP. Hồ Chí Minh, Đảo Phú Quốc (tỉnh An Giang mới). | `Confirmed (OQ-026)` |
| `ASM-010` | Cơ chế chia sẻ hoa hồng Affiliate cho Người dẫn tour (`OQ-024`) tính trên **Net Commission**: `PLATFORM_DIRECT` = 100% TripMind; `GUIDE_SHARED` = **35% HDV Thường / 45% Thổ địa xác thực**, cửa sổ **7 ngày Last-Click**, đối soát **T+45** (chi trả ngày 15 tháng kế tiếp), ngưỡng rút tối thiểu **200.000 VND**, loại **100% self-click**. | `Confirmed (OQ-024)` |
