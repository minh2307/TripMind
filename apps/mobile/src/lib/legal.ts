/**
 * Privacy policy and terms shown in the app and on the website.
 * apps/web/src/lib/legal.ts is a byte-for-byte copy; `npm run check:store` fails when they differ,
 * because both stores compare the in-app text with the public URL.
 * Any change to what the app collects must be made here, in the App Store privacy answers
 * and in the Google Play Data safety form together.
 */

export const LEGAL_UPDATED = "01/01/2027";

/**
 * Who answers for the user's data: the legal name of the person or company that publishes the app,
 * with a postal address. Both stores expect the policy to identify its publisher, and it must be
 * the same name as on the developer accounts. `npm run check:store -- --release` fails while this is empty.
 */
export const LEGAL_OPERATOR = "";

export interface LegalSection {
  title: string;
  paragraphs: string[];
}

export const PRIVACY_SECTIONS: LegalSection[] = [
  {
    title: "1. Chúng tôi thu thập những gì",
    paragraphs: [
      "Thông tin tài khoản: email, tên hiển thị và mật khẩu của bạn. Mật khẩu chỉ được lưu dưới dạng mã băm một chiều, chúng tôi không đọc được mật khẩu gốc.",
      "Nội dung bạn tạo: chuyến đi, ngày đi, điểm dừng, ghi chú, và các báo cáo bạn gửi về thông tin điểm đến hoặc câu trả lời của AI.",
      "Câu hỏi gửi cho trợ lý AI và yêu cầu lập lịch trình. Trước khi lưu, hệ thống tự động che email, số điện thoại và các chuỗi giống thông tin đăng nhập có trong câu hỏi.",
      "Vị trí của thiết bị, chỉ khi bạn bấm “Gần tôi” và cho phép. Toạ độ được gửi một lần để tìm điểm đến quanh bạn, không được lưu vào tài khoản và không được thu thập khi ứng dụng chạy nền.",
      "Dữ liệu kỹ thuật tối thiểu để vận hành và bảo vệ dịch vụ: địa chỉ IP, thời điểm truy cập và mã lỗi. Thống kê tìm kiếm được ghi không kèm danh tính người dùng.",
    ],
  },
  {
    title: "2. Chúng tôi không thu thập",
    paragraphs: [
      "Ứng dụng không đọc danh bạ, ảnh, micro, máy ảnh hay mã định danh quảng cáo. Ứng dụng không hiển thị quảng cáo, không theo dõi bạn qua ứng dụng hoặc trang web khác và không bán dữ liệu cá nhân.",
    ],
  },
  {
    title: "3. Dữ liệu được dùng để làm gì",
    paragraphs: [
      "Để đăng nhập, lưu và đồng bộ chuyến đi của bạn, trả lời câu hỏi, lập lịch trình, hiển thị thời tiết cho các điểm dừng, sửa thông tin điểm đến sai và ngăn lạm dụng dịch vụ.",
    ],
  },
  {
    title: "4. Chia sẻ với bên thứ ba",
    paragraphs: [
      "Nhà cung cấp mô hình AI: khi bạn dùng trợ lý AI hoặc lập lịch trình bằng AI, nội dung câu hỏi được gửi tới nhà cung cấp mô hình ngôn ngữ để tạo câu trả lời. Ứng dụng nêu tên nhà cung cấp và xin bạn đồng ý trước lần gửi đầu tiên. Email, tên và mật khẩu của bạn không được gửi kèm. Bạn có thể thu hồi đồng ý trong mục Tài khoản.",
      "Nhà cung cấp bản đồ: khi bản đồ hiển thị, thiết bị tải ảnh bản đồ trực tiếp từ máy chủ bản đồ, nên máy chủ đó thấy địa chỉ IP của thiết bị.",
      "Dịch vụ thời tiết và chỉ đường chỉ nhận toạ độ của điểm đến, không nhận thông tin về bạn.",
      "Liên kết chia sẻ: khi bạn tạo liên kết chia sẻ chuyến đi, bất kỳ ai có liên kết đều xem được lịch trình đó cho tới khi liên kết hết hạn.",
      "Chúng tôi chỉ cung cấp dữ liệu cho cơ quan có thẩm quyền khi pháp luật yêu cầu.",
    ],
  },
  {
    title: "5. Lưu trữ và xoá dữ liệu",
    paragraphs: [
      "Dữ liệu được giữ chừng nào tài khoản còn tồn tại. Bạn có thể xoá tài khoản bất cứ lúc nào trong ứng dụng tại Tài khoản › Xoá tài khoản, hoặc trên trang web tại đường dẫn /account/delete.",
      "Khi xoá tài khoản, hồ sơ, chuyến đi, liên kết chia sẻ, dữ liệu chi tiêu và lịch sử hỏi đáp AI gắn với bạn bị xoá ngay và không khôi phục được. Số liệu thống kê không còn gắn với danh tính có thể được giữ lại. Bản sao lưu hệ thống có thể còn chứa dữ liệu cho tới khi được ghi đè theo chu kỳ sao lưu.",
      "Bản lưu ngoại tuyến của chuyến đi nằm trên thiết bị của bạn và bị xoá khi bạn đăng xuất hoặc xoá tài khoản.",
    ],
  },
  {
    title: "6. Bảo mật",
    paragraphs: [
      "Kết nối giữa ứng dụng và máy chủ được mã hoá bằng HTTPS. Phiên đăng nhập được lưu trong kho khoá bảo mật của hệ điều hành (Keychain trên iOS, Keystore trên Android).",
    ],
  },
  {
    title: "7. Trẻ em",
    paragraphs: [
      "Dịch vụ không dành cho trẻ dưới 13 tuổi và chúng tôi không cố ý thu thập dữ liệu của trẻ dưới 13 tuổi. Nếu bạn cho rằng một trẻ đã tạo tài khoản, hãy liên hệ để chúng tôi xoá.",
    ],
  },
  {
    title: "8. Quyền của bạn và liên hệ",
    paragraphs: [
      "Bạn có quyền xem, sửa và xoá dữ liệu của mình, và thu hồi các đồng ý đã cấp. Khi chính sách thay đổi đáng kể, chúng tôi sẽ thông báo trong ứng dụng trước khi áp dụng.",
    ],
  },
];

export const TERMS_SECTIONS: LegalSection[] = [
  {
    title: "1. Dịch vụ",
    paragraphs: [
      "TripMind AI giúp bạn tìm điểm đến tại Việt Nam, hỏi đáp về du lịch và lập, lưu, chia sẻ lịch trình. Bạn có thể xem điểm đến mà không cần tài khoản; các tính năng lưu chuyến đi và trợ lý AI cần đăng nhập.",
    ],
  },
  {
    title: "2. Nội dung do AI tạo",
    paragraphs: [
      "Câu trả lời và lịch trình do AI tạo ra có thể thiếu hoặc sai. Giờ mở cửa, giá vé, thời tiết và đường đi có thể thay đổi. Hãy kiểm tra lại thông tin quan trọng trước khi đi và đừng dựa vào ứng dụng cho các quyết định về an toàn, sức khoẻ hay pháp lý.",
      "Nếu một câu trả lời sai, gây hại hoặc phản cảm, hãy dùng nút “Báo cáo” ngay dưới câu trả lời đó.",
    ],
  },
  {
    title: "3. Tài khoản của bạn",
    paragraphs: [
      "Bạn chịu trách nhiệm giữ bí mật mật khẩu và về hoạt động trong tài khoản của mình. Bạn có thể xoá tài khoản bất cứ lúc nào trong ứng dụng.",
    ],
  },
  {
    title: "4. Sử dụng hợp lệ",
    paragraphs: [
      "Không dùng dịch vụ để vi phạm pháp luật, quấy rối người khác, gửi nội dung độc hại, thu thập dữ liệu tự động trái phép hoặc can thiệp vào hoạt động của hệ thống. Chúng tôi có thể tạm khoá tài khoản vi phạm.",
    ],
  },
  {
    title: "5. Liên kết và dịch vụ bên ngoài",
    paragraphs: [
      "Ứng dụng có thể mở trang web của bên thứ ba. Chúng tôi không kiểm soát và không chịu trách nhiệm về nội dung hay giao dịch trên các trang đó.",
    ],
  },
  {
    title: "6. Giới hạn trách nhiệm",
    paragraphs: [
      "Dịch vụ được cung cấp theo hiện trạng. Trong phạm vi pháp luật cho phép, chúng tôi không chịu trách nhiệm về thiệt hại phát sinh từ việc bạn dựa vào thông tin trong ứng dụng mà không kiểm tra lại.",
    ],
  },
  {
    title: "7. Thay đổi",
    paragraphs: [
      "Chúng tôi có thể cập nhật điều khoản này. Nếu thay đổi đáng kể, ứng dụng sẽ thông báo trước khi điều khoản mới có hiệu lực.",
    ],
  },
];
