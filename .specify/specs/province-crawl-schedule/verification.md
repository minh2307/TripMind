# Kết quả thu thập toàn quốc

Đã hoàn thành và công bố nối tiếp **34 lượt tỉnh/thành**. Hàng đợi có trạng thái `completed`; tiến trình chạy kết thúc với mã 0. Không tạo automation định kỳ.

| Kết quả | Số lượng |
| --- | ---: |
| Địa điểm đang hiển thị | 24.242 |
| Địa điểm trước lượt chạy | 2.578 |
| Tăng thêm | 21.664 |
| Đà Nẵng hiện tại | 2.996 |
| Đà Nẵng tăng thêm | 422 |
| Bản ghi đang bị giữ ở Silver | 0 |

[Kết quả từng tỉnh/thành](results.csv) · [Mở giao diện](http://localhost:3000/explore)

## Công bố và đối chiếu dữ liệu

Lệnh thực tế: `PYTHONPATH=.data/province-crawl/tools:. .venv/bin/python -m scripts.crawl_provinces --limit 1` cho lượt Hà Nội; bỏ `--limit 1` để chạy liên tục. Sau gián đoạn máy, tiếp tục cùng hàng đợi/checkpoint với `DBT_SEND_ANONYMOUS_USAGE_STATS=false`. Không chạy lại các tỉnh đã hoàn thành.

Cả 34 lượt đều có bằng chứng dbt `PASS`: mỗi lượt 10 model và 52 kiểm tra (62 kết quả), Silver không có bản ghi bị giữ hiện tại, đồng bộ phục vụ `SUCCESS`. Các cache và RAG đã được đồng bộ. Giữ chốt giảm số lượng mặc định 0,2; không dùng ngoại lệ. Dữ liệu Bronze và toàn bộ 2.578 ID địa điểm ban đầu được giữ nguyên. Lịch sử bản ghi từng bị giữ vẫn được lưu.

Lệnh `.venv/bin/python .data/province-crawl/verify_all.py` kết thúc 0, kết quả `PASS`. Tập ID đang hoạt động trong PostGIS trùng chính xác với các snapshot Silver/Gold và toàn bộ 243 trang API. Đã kiểm tra thêm 34 bộ lọc tỉnh/thành và 34 trang chi tiết mẫu. Toàn bộ 441 định danh nguồn bổ sung của Đà Nẵng ánh xạ tới địa điểm đang hoạt động; sau gộp trùng tăng 422 địa điểm.

Release cuối: `c77dc0fe8866ed71ba1be0a5fa0b6ca59437f847b98f8c5d2a9f5e61a6f26454`.

SHA256 tập ID: `1bf358a835f211898992ec0d0c0ea681e6b21fe0faf28c82c73ecf898521dff2`.

## Phạm vi và bảo toàn

Dùng tệp công khai có ngày `vietnam-261213.osm.pbf`, 335.640.986 byte; MD5 khớp công bố `81a4a997e6a68ec2426c7ddccca68bd7`; SHA256 `fc36f230256fd4976afb099940aef5ae3c1879baf64dc5993f89847ecfa64c07`. Không gọi lại Overpass đã từ chối truy cập. Chỉ dùng nguồn được duyệt và ranh giới hành chính snapshot `643319607236529530`.

Chọn 25.249 đối tượng có tên thuộc nhóm địa điểm được hỗ trợ, giữ tham chiếu hình học đầy đủ; 24.811 đối tượng nằm trong polygon được duyệt, loại 438 đối tượng ở ngoài. Đây là số đối tượng nguồn, không phải số địa điểm sau gộp. Không khẳng định bao phủ mọi địa điểm thực tế hay mọi lớp dữ liệu OSM. Giữ thuộc tính gốc được cung cấp; không tự tạo tên chính thức, giá hoặc giờ mở cửa.

Thay đổi mã giới hạn ở bộ đọc và runner có checkpoint/khóa, lọc polygon nhanh trước predicate chính xác, chỉ mục ứng viên gộp trùng giữ nguyên thứ tự và ngưỡng cũ. Không đổi schema hay hợp đồng API; bộ đọc osmium được cài riêng dưới `.data`, không thêm vào môi trường API. Đã đọc từng phần diff có liên quan, so sánh với bản lưu trước sửa và kiểm tra độc lập không còn phát hiện cần xử lý. `git diff --check` kết thúc 0.

## Kiểm tra mã

- `RUN_INTEGRATION_TESTS=0 make PYTHON=.venv/bin/python verify`: Ruff đạt; **296 unit test đạt**, 26 cảnh báo; xác thực 6 data contract, 16 OpenAPI path, 5 Kafka schema và 8 bảng Star Schema đạt. Log: `.data/province-crawl/verify-completion.log`.
- `.venv/bin/python -m pytest -q tests/unit/test_province_crawl.py tests/unit/test_national_spatial_scaling.py`: **7 đạt** với extension có sẵn. Khi dùng thư mục extension rỗng: **4 đạt, 3 bỏ qua**, xác nhận kiểm tra thuần Python vẫn chạy. Lỗi metadata và hiệu năng đã có bằng chứng kiểm tra thất bại trước sửa rồi đạt sau sửa.
- `RUN_DUCKDB_EXTENSION_TESTS=1 DUCKDB_EXTENSION_DIRECTORY=/home/nguyen-son-minh/.duckdb/extensions .venv/bin/python -m pytest -q tests/integration/test_duckdb_spatial_e2e.py::test_native_predicates_axis_order_boundary_hole_and_multipolygon tests/integration/test_phase2_admin_geometry.py`: **2 đạt**, kiểm tra predicate/biên thực tế, không ghi fixture vào dịch vụ đang chứa dữ liệu.
- Lượt discovery offline trước đó: **291 đạt, 55 bỏ qua**, 26 cảnh báo. Không bật toàn bộ live integration suite có ghi fixture trên các dịch vụ người dùng. Lượt kiểm tra cuối ở trên chạy lại toàn bộ unit suite mới nhất.

## Giao diện

Đã mở `http://localhost:3000/explore` bằng trình duyệt thực và quan sát ảnh. Toàn quốc hiển thị **24.242**, Đà Nẵng **2.996**, TP.HCM **5.354**. Mỗi lựa chọn có 30 thẻ và 30 điểm bản đồ ở trang đầu; nền bản đồ hiển thị. Giao diện cuối để ở bộ lọc toàn quốc. Không xuất hiện các nhãn nguồn/trường kỹ thuật đã kiểm tra; giữ thông tin ghi công bản đồ bắt buộc.

Ảnh xác nhận: `.playwright-mcp/tripmind-country-final.png`. Có favicon 404 và cảnh báo hiệu năng WebGL không liên quan; không khẳng định toàn bộ console không có cảnh báo. Web/API đã kiểm tra HTTP 200; giữ các dịch vụ và web đang chạy.

## Phục hồi và giới hạn truy cập

Máy gián đoạn sau 23 tỉnh, trong lượt Đắk Lắk. Khôi phục đúng container/volume và bản web đang có, xác minh 13.580 địa điểm cùng snapshot Bronze đã lưu; đánh dấu duy nhất Silver run bị ngắt của tác vụ này là thất bại rồi tiếp tục checkpoint. Không nạp lại các batch hay tỉnh hoàn thành; 11 lượt còn lại đã chạy xong.

Bước kiểm tra API ban đầu gửi quá nhanh nên gặp HTTP 429. Giữ nguyên giới hạn 120 yêu cầu/phút, sửa riêng trình xác minh để giãn 0,7 giây và tuân thủ `Retry-After`; chạy lại toàn bộ thành công. Trình duyệt sau đó tải dữ liệu bình thường.

## Bằng chứng lưu trên máy

- Hàng đợi và kết quả: `.specify/specs/province-crawl-schedule/queue.json`, `results.csv`.
- Đối chiếu cuối: `.data/province-crawl/verification.json`, `verification.log`, `verify_all.py`.
- Bằng chứng từng tỉnh: `.data/province-crawl/<mã tỉnh>/{checkpoint,silver,release,serving,result}.json`.
- Nguồn/checksum và bản chuẩn bị: `.data/province-crawl/extract.json`, `prepared.json`.
- Tiến trình: `.data/province-crawl/pilot.log`, `continuous.log`.

Các tệp dữ liệu lớn và bằng chứng vận hành nằm trong `.data` được Git/Docker bỏ qua. Không dừng hoặc xóa các dịch vụ sau hoàn tất.
