# T001 — PII trong phản hồi POI, telemetry tìm kiếm và Kafka DLQ

- Producer FastAPI và consumer Kafka dùng chung bộ lọc PII. Consumer lọc `suggested_fields` và `note_redacted` của phản hồi POI cùng `query_normalized` của telemetry tìm kiếm sau khi JSON Schema xác nhận event và trước khi ghi Bronze. Event được giữ trong Kafka từ trước thay đổi cũng đi qua bộ lọc này khi consumer xử lý.
- Bộ lọc bỏ các khóa `access_token`, `refresh_token`, `id_token` và `authorization` trong object lồng nhau, không phân biệt hoa thường. Bộ lọc che JWT của ứng dụng trong văn bản và dùng `ipaddress.IPv6Address` để xác minh địa chỉ IPv6, kể cả địa chỉ IPv4-mapped và địa chỉ có scope. Kiểm tra giữ nguyên giờ mở cửa, tỷ lệ, UUID event và destination, cùng source ID mẫu.
- `dlq_events.raw_payload` lưu `sha256:<digest>` tính từ byte gốc. Tìm byte gốc trong nguồn được bảo vệ và có quyền truy cập, chẳng hạn topic nguồn nếu Kafka vẫn giữ record, rồi đối chiếu SHA-256 trước khi replay. Digest chỉ dùng để đối chiếu. Replay cần byte gốc và không thể thực hiện từ riêng bản ghi DLQ.
- Airflow đóng gói đúng file `services/api/app/core/pii.py` dưới `/opt/tripmind`. Các bind mount của Compose chỉ thay thế các đường dẫn con khác. Kiểm tra import từ thư mục tạm chỉ chứa `pipelines/` và `services/api/app/core/pii.py`, dùng `PYTHONPATH` trỏ vào thư mục tạm và chạy `python -P -c` để gọi `redact_pii_text` từ `kafka_microbatch`. Import thành công và `Peer ::1` cho kết quả `Peer [REDACTED_IP]`.

## Kết quả xác minh

| Check | Lệnh | Kết quả |
|---|---|---|
| RED trước khi sửa | `.venv/bin/python -m pytest -q tests/unit/test_pii_nested.py tests/unit/test_kafka_pii.py` | Exit 1, 10 failed và 2 passed. Bốn khóa credential, JWT, bốn dạng IPv6 và phản hồi Kafka hợp lệ còn lọt vào output. |
| RED cho telemetry tìm kiếm | `.venv/bin/python -m pytest -q tests/unit/test_kafka_pii.py -k retained_search_queries --tb=short` | Exit 1, một lỗi. Bronze nhận email và IPv6 từ trường `query_normalized` của event hợp lệ. |
| GREEN | `.venv/bin/python -m pytest -q tests/unit/test_pii_nested.py tests/unit/test_kafka_pii.py` | 13 passed, một cảnh báo deprecation từ PyIceberg. |
| Unit suite trước bản vá telemetry | `timeout 50s make PYTHON=.venv/bin/python test-unit` | 207 passed, hai cảnh báo deprecation. Chạy có phê duyệt sau khi FastAPI TestClient treo trong sandbox. |
| Contract | `make PYTHON=.venv/bin/python validate-s1` | Pass với 6 data contracts, 16 OpenAPI paths, 5 Kafka schemas và 8 Star Schema tables. |
| Lint và diff | `.venv/bin/python -m ruff check services/api/app/core/pii.py pipelines/tripmind_de/kafka_microbatch.py tests/unit/test_pii_nested.py tests/unit/test_kafka_pii.py` và `git diff --check` | Cả hai exit 0. Đã đọc các hunks triển khai, Dockerfile và hai file kiểm thử. |

Các kiểm tra offline dùng Kafka publisher và Iceberg sink giả lập. Chưa chạy Kafka/Iceberg live hoặc build Airflow image. Docker socket trả lỗi quyền truy cập trong sandbox.
