# Lịch thu thập lần lượt từng tỉnh/thành

Trạng thái: đã hoàn thành nối tiếp 34 lượt tỉnh/thành trong chat hiện tại, xử lý và công bố từng tỉnh trước khi chuyển tỉnh; không tạo lịch nhắc theo giờ. Hiện có 24.242 địa điểm, tăng 21.664 so với đầu lượt. Đà Nẵng được bổ sung ở lượt cuối và hiện có 2.996 địa điểm. Kết quả cuối cùng: verification.md và results.csv. Các phần dưới ghi lại thiết kế ban đầu.

## Phạm vi

Thu thập lần lượt theo 34 tỉnh/thành hiện hành trong danh mục được duyệt. Đà Nẵng đã hoàn tất lượt hiện tại với 2.574 địa điểm, nên còn 33 tỉnh/thành trong hàng đợi theo mã hành chính. Mục tiêu là các nhóm địa điểm hệ thống hỗ trợ: ăn uống, biển, núi, văn hóa và vui chơi. Không cam kết lấy mọi đối tượng trên Internet hoặc mọi lớp dữ liệu OSM.

## Cách chạy

Hai cách có thể dùng: lịch công việc local gắn với chat này, hoặc phát triển thêm tác vụ thu thập toàn tỉnh cho Airflow. Cách thứ nhất phù hợp để tiếp tục công việc đã thực hiện, không cần triển khai lại bộ điều phối. Airflow phù hợp khi cần vận hành thành một dịch vụ riêng nhưng hiện chỉ có đầu vào OSM giới hạn theo ô bản đồ, chưa có tác vụ thu thập toàn quốc từ tệp trích xuất. Đề xuất dùng lịch local trước; giữ nguyên các DAG hiện có.

Mỗi lượt chọn tỉnh chưa hoàn thành đầu tiên, tiếp tục từ tiến độ đã lưu và chỉ xử lý một tỉnh. Dùng tệp trích xuất công khai đã kiểm checksum, lọc bằng ranh giới hành chính được duyệt; lưu bản tải và checkpoint trong thư mục bền vững của workspace, không chỉ trong /tmp. Tận dụng các hàm nạp Bronze, Silver, dbt và đồng bộ phục vụ đang có. Không gửi lại yêu cầu tới máy chủ Overpass đã từ chối truy cập. Không đổi nhà cung cấp để né hạn chế. Luôn kiểm tra lại điều khoản/nguồn đang được duyệt trước khi thu thập.

Chỉ đánh dấu tỉnh hoàn thành khi dữ liệu đã qua schema/DQ/dbt, được công bố qua chốt giảm số lượng mặc định, đồng bộ cache thành công và được đối chiếu trên API/giao diện. Giữ nguyên các tỉnh cũ và Bronze gốc. Không tạo dữ liệu mẫu thay cho dữ liệu thật; không đặt tên, giá hoặc giờ mở cửa thiếu căn cứ. Mục thiếu thông tin vẫn đi qua quy trình kiểm tra/review đang có. Giao diện du khách không hiển thị thông tin kỹ thuật.

Không chạy chồng hai lượt. Nếu lỗi, giữ nguyên tỉnh hiện tại và checkpoint để thử lại; không đánh dấu hoàn tất hay chuyển tỉnh vì tác vụ hết thời gian. Sau khi hàng đợi hoàn tất thì tắt lịch. Lịch local cần máy và Codex hoạt động; không sửa chế độ ngủ hoặc cấu hình hệ thống.

## Các nhịp chạy đã cân nhắc

- Đề xuất: mỗi đêm 02:00, giờ Việt Nam; một tỉnh mỗi lượt.
- Lựa chọn khác: mỗi giờ một tỉnh, hoặc xử lý liên tục nối tiếp đến khi xong.

Người dùng đã chọn chạy liên tục. Đã thực hiện trong chat hiện tại đến khi hàng đợi hoàn tất, không tạo automation theo giờ.
