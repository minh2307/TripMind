# Tự động đối chiếu địa điểm bằng Python và Airflow

DAG `dag_destination_research` chạy **hàng ngày lúc 03:00, Asia/Ho_Chi_Minh**. Python gọi trực tiếp Brave Web Search API, đọc trang nguồn công khai, kiểm chứng và chỉ xuất bản mô tả đủ căn cứ. Không cần agent hoặc LLM trong lúc vận hành.

## Cấu hình khóa API

1. Mở [Brave Search API Dashboard](https://api-dashboard.search.brave.com/), đăng nhập và tạo khóa có quyền dùng **Web Search**. Chọn hạn mức phù hợp: hiện tối đa khoảng 145 truy vấn/ngày, tương đương 4.495 truy vấn cho tháng 31 ngày, chưa tính retry. Không cần khóa OpenAI/Gemini.
2. Mở [Airflow cục bộ](http://localhost:8080), đăng nhập bằng tài khoản đã cấu hình trong `.env.airflow.local`.
3. Vào **Admin → Connections → +** và điền:

   | Trường | Giá trị |
   | --- | --- |
   | Connection Id | `tripmind_brave_search` |
   | Connection Type | `Generic` |
   | Host | `api.search.brave.com` |
   | Password | Khóa Brave vừa tạo |
   | Login / Schema / Extra | Để trống |

4. Bấm **Save**. Khóa được lưu ở Connection; không dán khóa vào chat, DAG Conf, mã nguồn hoặc tệp được Git theo dõi. Airflow dùng Fernet để mã hóa password; giữ nguyên khóa Fernet cục bộ khi tạo lại container.
5. Vào **DAGs**, tìm `dag_destination_research`, bật công tắc **Unpause**, rồi **Trigger DAG** để kiểm tra lần đầu. Sau đó DAG tự chạy theo lịch hằng ngày. Chỉ bật DAG này; các DAG khác giữ lịch/trạng thái hiện có.

DAG được tạo ở trạng thái paused để tránh chạy lỗi trước khi bạn cấu hình khóa. Generic Connection không có kiểm thử Brave chuyên biệt; dùng lần Trigger DAG để kiểm tra khóa và hạn mức. Thiếu khóa, HTTP 401/403/429 hoặc lỗi tìm kiếm sẽ chặn toàn bộ xuất bản và ghi lỗi, không dùng kết quả tìm kiếm cũ thay thế một lần tìm kiếm bị lỗi.

Tham khảo: [Brave Web Search và X-Subscription-Token](https://api-dashboard.search.brave.com/documentation/services/web-search), [Airflow Connections](https://airflow.apache.org/docs/apache-airflow/2.9.3/howto/connection.html), [múi giờ Airflow](https://airflow.apache.org/docs/apache-airflow/2.9.3/authoring-and-scheduling/timezone.html).

## Khởi động và lưu bền

```bash
# Chạy từ thư mục gốc dự án. Tạo thư mục bằng user hiện tại trước khi mount.
mkdir -p .data/destination-research
# AIRFLOW_UID phải khớp `id -u` trên Linux; giá trị mặc định là 1000.
docker compose --env-file .env.airflow.local --profile orchestration up -d --build airflow
```

Dữ liệu đầu vào bắt buộc là batch đã xuất bản `.data/danang-enrichment/reviewed/` và các ledger trong `.specify/specs/danang-enrichment-200/`. Batch và ledger được mount read-only. Đây là snapshot từ các bước trước, không phải tệp cần agent tạo mỗi ngày.

Trạng thái, bằng chứng và checkpoint nằm ở `.data/destination-research/`; nhật ký Airflow nằm trong volume `airflow_logs`. Không xóa/recreate các volume hoặc chỉnh sửa tệp đã khóa checksum để xử lý retry. Container có thể dừng/khởi động lại mà vẫn giữ dữ liệu này. Thiếu seed hoặc source drift sẽ dừng an toàn và cần kiểm tra batch nền trước khi tiếp tục.

Máy hiện tại tái sử dụng image Airflow đã có; nếu cần khởi động lại với đúng image này:

```bash
TRIPMIND_AIRFLOW_IMAGE=tripmind-phase2-airflow:verify \
  docker compose --env-file .env.airflow.local --profile orchestration up -d --no-deps --no-build airflow
```

## Chạy Python độc lập

Có thể dùng biến môi trường `BRAVE_SEARCH_API_KEY` thay cho Connection. Để nhập khóa không lưu vào lịch sử shell:

```bash
read -r -s -p 'Brave Search API key: ' BRAVE_SEARCH_API_KEY
export BRAVE_SEARCH_API_KEY
printf '\n'
.venv/bin/python -m scripts.run_destination_research --check-config
.venv/bin/python -u -m scripts.run_destination_research --run-id manual-check-001
unset BRAVE_SEARCH_API_KEY
```

`--check-config` chỉ kiểm tra cấu hình offline; không xác nhận khóa với nhà cung cấp. Khi retry, dùng lại đúng `--run-id` cũ. Muốn một đợt tìm nguồn mới, chọn ID mới. Tiến trình Python và Airflow dùng chung khóa xuất bản PostgreSQL để không chạy chồng nhau.

## Điều kiện cập nhật và hàng chờ duyệt

- Chỉ bổ sung đặc điểm có câu nguồn trực tiếp về đúng địa điểm; hai nhà xuất bản độc lập hoặc nguồn vận hành đúng chi nhánh theo quy tắc kiểm chứng hiện có.
- Mâu thuẫn về danh tính, địa chỉ, tọa độ hoặc hoạt động được giữ chờ duyệt. Toàn bộ **22 hồ sơ chờ duyệt hiện có** được giữ từ đầu; mâu thuẫn mới được ghi ngay vào hold journal trước khi truy vấn địa điểm tiếp theo.
- Retry dùng bằng chứng đã khóa của chính run đó. Run mới thu thập bằng chứng mới; trước xuất bản luôn kiểm tra hold journal hiện tại để bằng chứng dương tính cũ không bỏ qua mâu thuẫn mới.
- Bản xuất dở dang phải hoàn tất qua serving/cache/RAG trước khi bắt đầu đợt mới. Chỉ khi thành công mới chuyển publication pointer.
- Không có mô tả đủ điều kiện: trạng thái `NO_ELIGIBLE_CHANGES`, không tạo bản phát hành dữ liệu mới.
- Không tự đổi ID, tọa độ, giờ mở cửa, giá vé, điểm chất lượng, source count hoặc kết quả Wikidata. Quy tắc đang thận trọng và có thể để lại nhiều hồ sơ cần kiểm tra thủ công.

Xem kết quả ở Airflow task logs/XCom (chỉ số lượng, trạng thái, đường dẫn) và `.data/destination-research/runs/<job-id>/research/decisions.json`. `state.json` và `observed-holds.json` là envelope có checksum; không sửa trực tiếp để bỏ một hold. Cần duyệt bằng chứng và xử lý qua luồng review được kiểm chứng.

Lịch sử attempt và lỗi được ghi trong `pipeline_attempts` / `system_alerts` của dự án; không tự gửi email hoặc Slack. HTTP lỗi trang nguồn không trở thành bằng chứng. Chưa thiết lập kênh cảnh báo bên ngoài.
