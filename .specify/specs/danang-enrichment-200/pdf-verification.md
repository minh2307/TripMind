# PDF và nguồn đối chiếu miễn phí — kiểm chứng ngày 15/12/2026

Đã bổ sung bộ đọc PDF có giới hạn tài nguyên và tìm nguồn qua tìm kiếm công khai của Báo Đà Nẵng, Thanh Niên. Runtime là Python/Airflow, provider `direct`, không có agent/LLM hoặc khóa API tìm kiếm. Không thay đổi ngưỡng bằng chứng và không tự chấp nhận đối chiếu Wikidata.

## Kết quả thật

- Airflow run: `pdf-sources-20261215T153713Z`, SUCCESS; bắt đầu 22:37:47, kết thúc 22:52:35 ngày 15/12, giờ Việt Nam. Một lần thực thi thực tế (`recorded_attempts=1`; thuộc tính `try_number` sau khi hoàn tất là 2).
- Job: `c98c1408-0bce-59a2-9c6a-72c6a1ce7c41`; pipeline: `302abd83-2e87-5f43-bdb9-73993a489aaf`.
- Đủ 145 hồ sơ: **0 mô tả được sửa, 120 candidate-only, 25 chờ duyệt**. Kết quả `NO_ELIGIBLE_CHANGES`, không tạo bản phát hành mới. Giữ đủ 22 hold ban đầu và thêm 3 cờ cần duyệt.
- 288 bản ghi truy vấn website: 33 có kết quả, 254 không tìm được URL phù hợp, 1 `SEARCH_FAILED` (Thanh Niên, “Núi Khe Kha To”). Cả 145 hồ sơ đều có hai chẩn đoán tìm kiếm; cache được dùng chung khi câu truy vấn trùng nhau.
- Tìm được 178 URL qua tìm kiếm website, **170 URL chưa có trong catalog đóng băng**, 169 chưa có trong bằng chứng/index của lần chạy policy 4. Đây là URL ứng viên, chưa phải thông tin đã được chấp nhận.
- Đọc được 116 URL `OK` chưa đọc thành công ở lượt policy 4. Tổng cache trang: 307 URL, 273 `OK`; cache index: 35, trong đó 31 `OK`. Tổng tham chiếu trang trong 145 hồ sơ là 308 do có nguồn dùng chung. Các lỗi tải/HTTP/robots/định dạng vẫn có lý do riêng.
- **2 PDF thật, tổng 25 trang đều trích xuất được chữ**, raw SHA-256 đã kiểm tra. PDF quy chế di tích 19 trang không xác nhận được tên bảo tàng; bài DSVH 6 trang chưa có thông tin mới thuộc nhóm đang hỗ trợ cho Tháp Khương Mỹ. Không có trang PDF nào được dùng để sửa mô tả trong đợt này.
- Toàn bộ 24.242 business rows giữ nguyên, 2.996 địa điểm Đà Nẵng; 55 hồ sơ ngoài đợt 145 không đổi. Release vẫn là `4bfec88e24520935ef2b2254dab5ee116c598bd99a22d78e05b63f534dbe18c9`.

## Lý do từng hồ sơ

Các lý do chính dưới đây loại trừ lẫn nhau và cộng lại đúng 145. Lý do phụ/trạng thái trang có thể chồng lấp. `NO_APPROVED_SOURCE` là chưa có nguồn phù hợp trong phạm vi/budget lần chạy, không khẳng định Internet không có thông tin.

| Mã | Lý do | Hồ sơ |
| --- | --- | ---: |
| `NO_SUPPORTED_FACT_FOUND` | Trang chưa có nhóm thông tin mà bộ trích xuất hỗ trợ. | 9 |
| `PREVIOUS_CONFLICT_HOLD` | Giữ chờ duyệt vì mâu thuẫn đã ghi nhận trước đó. | 22 |
| `TYPE_OR_LOCALITY_NOT_CONFIRMED` | Chưa xác nhận đúng loại địa điểm và vị trí/chi nhánh. | 17 |
| `NAME_NOT_CONFIRMED` | Tiêu đề/đề mục chưa xác nhận đúng tên địa điểm. | 32 |
| `NO_APPROVED_SOURCE` | Các URL ứng viên chưa thuộc nguồn được phép. | 49 |
| `NO_READABLE_APPROVED_SOURCE` | Chưa đọc được nội dung từ nguồn được phép. | 8 |
| `FACT_SENTENCE_NOT_GROUNDED` | Có từ khóa nhưng chưa xác định được câu khẳng định đúng về địa điểm. | 2 |
| `SOURCE_CONFLICT` | Nguồn có mâu thuẫn về danh tính, địa chỉ, tọa độ hoặc hoạt động. | 3 |
| `UNSUPPORTED_FACT_CATEGORY` | Chưa có bộ trích xuất thông tin cho loại địa điểm này. | 2 |
| `EMPTY_CONTENT` | Chưa trích xuất được nội dung bài viết. | 1 |

Ba cờ mới được đọc lại từ bằng chứng đã lưu; chi tiết trong `pdf-review-flags.json`:

- Banh Mi Phuong: bài năm 2023 đề cập thời hạn đình chỉ đến đầu 2024. Đây không phải kết luận về tình trạng hoạt động hiện tại; không thêm thông tin đóng cửa vào mô tả.
- Nhà hàng Chay: tên chung, bài về một thương hiệu có nhiều chi nhánh; chưa xác nhận cùng cơ sở/địa chỉ.
- Non Nuoc Beach: bài về khu nghỉ dưỡng mang tên Non Nuoc Beach, khác loại thực thể của hồ sơ bãi biển. Cờ bảo thủ cần người duyệt, không phải xác nhận hồ sơ sai.

Không có mô tả/câu thông tin nào được chấp nhận; đã kiểm tra đủ 145 quyết định có `description=null`, `sources=[]`. Các đối chiếu Wikidata chưa được chấp nhận vẫn giữ nguyên.

## Kiểm chứng đã chạy

```bash
.venv/bin/python -m pytest tests/unit/test_pdf_sources.py tests/unit/test_destination_research.py tests/unit/test_direct_source_discovery.py tests/unit/test_scheduled_research.py -q
RUN_INTEGRATION_TESTS=0 make PYTHON=.venv/bin/python verify
RUN_INTEGRATION_TESTS=0 make PYTHON=.venv/bin/python test
docker build -f docker/airflow/Dockerfile -t tripmind-phase2-airflow:pdf-free .
docker run --rm --pull=never --network none -v '/home/nguyen-son-minh/Downloads/TripMind AI:/opt/tripmind:ro' -e PYTHONPATH=/opt/tripmind -e AIRFLOW_HOME=/tmp/airflow -w /opt/tripmind --entrypoint python tripmind-phase2-airflow:pdf-free -m pytest tests/unit/test_pdf_sources.py tests/unit/test_destination_research.py tests/unit/test_direct_source_discovery.py tests/unit/test_scheduled_research.py tests/airflow/test_dags.py -q -o cache_dir=/tmp/pytest_cache
```

Kết quả: focused **100 passed**; `verify` Ruff PASS, **417 passed**, 6 contracts/16 OpenAPI paths/5 Kafka schemas/8 star tables PASS; full test **417 passed, 55 skipped**; image build/pip-check PASS; image **106 passed**. Các live integration test opt-in không bật. Log cục bộ: `.data/destination-research/pdf-release-{verify,test,image,airflow-tests}.log`.

```bash
PYTHONPATH=. .venv/bin/python .data/destination-research/verify_pdf_run.py
PYTHONPATH=. .venv/bin/python -u .data/destination-research/verify_pdf_api.py
docker exec -w /opt/tripmind tripmind-airflow python .data/destination-research/verify_pdf_airflow.py
docker exec -w /opt/tripmind tripmind-airflow python .data/destination-research/replay_pdf_run.py
docker exec -w /opt/tripmind tripmind-airflow python .data/destination-research/replay_pdf_policy4.py
docker exec -w /opt/tripmind tripmind-airflow python .data/destination-research/replay_pdf_policy3.py
node .data/destination-research/check_pdf_ui.cjs
.venv/bin/python -m scripts.run_destination_research --export-report .data/destination-research/runs/c98c1408-0bce-59a2-9c6a-72c6a1ce7c41/research --output .data/destination-research/pdf-reasons.csv
```

Tất cả kiểm chứng cuối PASS:

- Đủ 200 mô tả và thời gian nguồn khớp giữa serving/RAG; không còn cache invalidation PENDING. Danh tính, nguồn, tọa độ, loại địa điểm và các business field không đổi.
- API thật: 200 chi tiết, 30 trang danh sách; mô tả list/detail khớp. Playwright nhập tìm kiếm bằng bàn phím thật: 11 thẻ, gồm các mô tả có sẵn, hồ sơ đọc PDF, hold cũ và cả ba cờ mới; bản đồ và credits hiện đúng. Đã xem ảnh `.data/destination-research/pdf-ui.png`.
- Replay tuần tự policy 5/4/3 trả lại đúng kết quả đã khóa, 0 HTTP request và state byte-for-byte không đổi, giữ đủ 25 hold.
- Airflow healthy, DAG không paused, `0 3 * * *`, `Asia/Ho_Chi_Minh`; lịch kế tiếp được ghi trong metadata là **03:00 ngày 16/12/2026**. Không đổi trạng thái các DAG khác.
- Kiểm tra CSV qua CLI xuất đủ 145 dòng. Bản commit dùng LF thay cho CRLF; so sánh bằng CSV parser chứng minh mọi ô giữ nguyên.

Lần kiểm tra lịch ngay sau khi task hoàn tất gặp `next_dagrun_create_after=null`; đọc metadata sau heartbeat scheduler xác nhận giá trị 20:00 UTC 15/12 (03:00 Việt Nam 16/12), rồi chạy lại nguyên kiểm tra PASS. Không sửa lịch hay metadata. Replay đầu tiên gọi từ host thiếu đường dẫn `/opt/tripmind` đã khóa trong state; chạy đúng trong container PASS, không sửa bằng chứng. Cảnh báo collation PostgreSQL 2.31/2.41 có sẵn vẫn còn; không thay cấu hình DB/OS trong phạm vi này.

## Bằng chứng và vận hành

`pdf-reasons.csv`/`pdf-reasons.json` có đủ 145 lý do; `pdf-manifest.json` khóa checksum JSON và raw PDF; `pdf-query-records.json` lưu đủ 288 bản ghi truy vấn/checksum; `pdf-files.json` liệt kê hai PDF/số trang/SHA-256. Các file `pdf-*-verification.json` ghi kết quả kiểm chứng; `pdf-review-flags.json` giải thích ba cờ mới. Raw PDF/nội dung bài đọc đầy đủ nằm cục bộ dưới `.data/destination-research/runs/<job>/research/`, không đưa vào Git.

Image triển khai: `tripmind-phase2-airflow:pdf-free`, pypdf 7.4.0, policy 5. Image manifest digest: `sha256:0f9d329b7b1fb8cfa9b99798d31d1883812ace6ca52895548d74f93716402833`. `.env.airflow.local` chỉ đổi image/provider không bí mật; file vẫn ignored và không vào commit.

Giới hạn: chưa OCR ảnh scan; PDF mã hóa/hỏng hoặc vượt 2 MB/40 trang/giới hạn bộ nhớ-thời gian được giữ lại với lý do. Nguồn mới vẫn hữu hạn và bộ trích xuất chỉ hỗ trợ các nhóm thông tin đã định nghĩa; đọc thêm nguồn không bảo đảm có mô tả mới. Máy/Docker phải hoạt động lúc 03:00 để chạy lịch. Xem `docs/operations/destination-research.md` để khởi động/chạy lại; chế độ direct không cần cấu hình khóa API.

Các phần mã đã commit: `f39ae5a` (PDF), `5c431e2` (tìm nguồn miễn phí). Phần bằng chứng này là commit tiếp theo; không push. Giữ nguyên thay đổi riêng của người dùng trong AGENTS.md.
