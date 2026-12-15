# Tự động đọc nguồn địa điểm miễn phí

DAG `dag_destination_research` dùng mặc định **`direct`**, chạy lúc **03:00 hằng ngày, Asia/Ho_Chi_Minh**. Không cần khóa Brave, tài khoản tìm kiếm trả phí, agent hoặc LLM. Python đọc trực tiếp nguồn công khai; chỉ mô tả đủ căn cứ mới được xuất bản.

## Nguồn và giới hạn

- Dùng các URL trong ledger/catalog đã lưu, website của đơn vị vận hành và các nhà xuất bản được nhận diện.
- Tìm thêm URL từ RSS/Atom được website khai báo và sitemap cùng host. Chỉ sau khi đọc trang HTML thực tế và qua kiểm chứng, thông tin mới có thể cập nhật mô tả; tiêu đề/trích đoạn của feed không phải bằng chứng.
- Tuân thủ robots.txt, HTTPS công khai, giới hạn tốc độ, kích thước và DNS. Chuyển hướng sang host khác bị chặn trước khi gửi request.
- Mỗi run khám phá tối đa 12 host, 4 index/host, 2 sitemap con và 10.000 mục/index; mỗi hồ sơ đọc tối đa 6 trang ứng viên và tối đa 8 trang nếu theo thêm liên kết của đơn vị vận hành. Các URL nguồn đã có vẫn được xét khi hết ngân sách khám phá host.
- Phạm vi nguồn mới giới hạn trong các website/catalog này. Không bảo đảm mọi địa điểm đều có thêm bằng chứng; website lỗi, bị chặn hoặc không đủ căn cứ được giữ nguyên mô tả.

Không phát sinh phí dịch vụ tìm kiếm/API trong chế độ `direct`. Máy và Docker phải hoạt động vào giờ chạy; vẫn sử dụng điện và kết nối Internet hiện có.

## Chạy Python, không cần khóa

Chạy từ thư mục gốc:

```bash
.venv/bin/python -m scripts.run_destination_research --check-config
.venv/bin/python -u -m scripts.run_destination_research --provider direct --run-id free-manual-001
```

Kết quả kiểm tra cấu hình phải có `provider: direct`, `credential_required: false`. Lệnh này chỉ kiểm tra offline; lần chạy thật mới đọc website. Dùng lại đúng `--run-id` để retry, ID mới để thu thập một đợt mới. Bằng chứng/cache được khóa theo từng run; chạy lại kết quả hoàn tất không gọi mạng.

## Airflow và lịch 03:00

```bash
mkdir -p .data/destination-research
TRIPMIND_RESEARCH_PROVIDER=direct \
  docker compose --env-file .env.airflow.local --profile orchestration up -d --build airflow
```

Máy hiện tại có thể dùng image đã cài mà không build lại:

```bash
TRIPMIND_AIRFLOW_IMAGE=tripmind-phase2-airflow:verify TRIPMIND_RESEARCH_PROVIDER=direct \
  docker compose --env-file .env.airflow.local --profile orchestration up -d --no-deps --no-build airflow
```

Mở [Airflow](http://localhost:8080), đăng nhập bằng tài khoản cục bộ đã cấu hình. Khi cài mới, bật **Unpause** cho riêng `dag_destination_research` rồi **Trigger DAG** để kiểm tra lần đầu. Cron `0 3 * * *` dùng múi giờ Việt Nam; `catchup=False`, tối đa một run/task, retry và timeout hữu hạn. Không cần tạo Connection `tripmind_brave_search`.

`AIRFLOW_UID` phải khớp `id -u` trên Linux (mặc định 1000). Nghiên cứu/checkpoint lưu ở `.data/destination-research/`; log Airflow ở volume `airflow_logs`. Không xóa volume hoặc sửa file đã khóa checksum để xử lý retry.

Batch nền đã xuất bản `.data/danang-enrichment/reviewed/` và ledger/catalog trong `.specify/specs/danang-enrichment-200/` được mount read-only. Đây là dữ liệu đầu vào lưu sẵn; không cần agent tạo lại mỗi ngày. `--source-catalog` cho phép chỉ định catalog khác cho một run mới trong cùng phạm vi danh tính; giữ nguyên catalog khi retry.

## Kiểm chứng và hàng chờ duyệt

- Giữ bộ kiểm chứng danh tính, địa chỉ/tọa độ, nhà xuất bản độc lập và câu mô tả có căn cứ hiện tại. Không tự đổi ID, tọa độ, giờ mở cửa, giá vé, điểm chất lượng, source count hoặc kết quả Wikidata.
- Giữ cả 22 hồ sơ chờ duyệt ban đầu. Mâu thuẫn mới được ghi ngay vào hold journal; bằng chứng dương tính cũ không thể vượt qua hold mới khi retry.
- Bản xuất dở dang được phục hồi qua serving/cache/RAG trước khi nghiên cứu đợt mới. Bản xuất cũ đã có bằng chứng khóa có thể được hoàn tất mà không tìm kiếm lại bằng Brave.
- Không có thay đổi đủ căn cứ: `NO_ELIGIBLE_CHANGES`, không tạo bản phát hành mới. Nguồn lỗi hoặc bị chặn không trở thành bằng chứng.

Xem task logs/XCom và `runs/<job-id>/research/decisions.json` trong thư mục trạng thái. `state.json`, `observed-holds.json` và checkpoint có checksum; không sửa trực tiếp để xóa hold. Lịch sử lỗi nằm trong `pipeline_attempts` / `system_alerts`; chưa có kênh email/Slack tự động.

## Chế độ Brave cũ

Chỉ dùng khi chủ động chọn `--provider brave` hoặc đặt `TRIPMIND_RESEARCH_PROVIDER=brave` cho Airflow. Khi đó mới cần `BRAVE_SEARCH_API_KEY` hoặc password của Connection `tripmind_brave_search`. Mặc định `direct` không đọc hay dùng khóa này và không gọi API tìm kiếm. Không dùng chế độ Brave nếu yêu cầu là không phát sinh phí API.
