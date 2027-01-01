# Nộp TripMind AI lên App Store và Google Play

Tài liệu này đi từ chỗ chưa có tài khoản nhà phát triển tới lúc bấm gửi duyệt. Không ai bảo đảm được một app được duyệt ngay lần đầu: quyết định thuộc về người duyệt của Apple và Google. Việc làm được là loại bỏ trước mọi lý do từ chối đã biết, và đó là mục đích của tài liệu này cùng lệnh `npm run check:store`.

Các quy định được đối chiếu vào tháng 1/2027. Một phần lấy từ nguồn thứ cấp (ghi rõ ở mục 9), nên hãy mở lại các trang chính thức ở cuối tài liệu trước ngày nộp.

## 1. Hiện trạng

Đã có trong mã nguồn:

- Một codebase Expo (SDK 58, React Native 0.88) cho cả iOS và Android.
- Xem điểm đến và bản đồ không cần đăng nhập; đăng ký, đăng nhập; hỏi đáp AI; lập lịch trình AI; chuyến đi (tạo, sửa điểm dừng, thời tiết, chia sẻ, lưu ngoại tuyến); mở chuyến đi được chia sẻ; tài khoản; chính sách và điều khoản.
- Xoá tài khoản trong app và trên web (`/account/delete`), kèm API `DELETE /api/v1/auth/me`.
- Màn hình xin đồng ý trước khi gửi câu hỏi cho nhà cung cấp AI, và nút thu hồi đồng ý.
- Nút "Báo cáo câu trả lời" dưới mỗi câu trả lời AI, kèm API `POST /api/v1/ai/answer-reports`.
- Cấu hình native đã siết: chỉ xin vị trí gần đúng khi dùng app, không chạy nền, không theo dõi, không quảng cáo, chỉ HTTPS.

Chưa có trong bản 1.0: công cụ cho hướng dẫn viên, cổng dữ liệu, ngân sách và chia tiền nhóm, liên kết đối tác. Đừng nhắc các tính năng này trong mô tả trên store.

Chưa làm được trên máy phát triển này: build native và chạy trên thiết bị thật (máy không có Android SDK và không có Mac). Mục 4 là bước kiểm thử bắt buộc trước khi gửi duyệt.

## 2. Việc chỉ bạn làm được

Chạy `npm run check:store` để xem danh sách còn thiếu. Mỗi dòng ứng với một mục dưới đây.

| Việc | Ghi chú |
| --- | --- |
| Tài khoản Apple Developer Program | 99 USD/năm. Cá nhân: cần Apple ID bật xác thực hai lớp. Tổ chức: cần mã D-U-N-S và pháp nhân, tên pháp nhân sẽ hiện trên App Store. |
| Tài khoản Google Play Console | 25 USD một lần, phải xác minh danh tính. Tài khoản **cá nhân** tạo sau 13/11/2023 phải chạy closed test với ít nhất 12 người thử trong 14 ngày liên tục rồi mới xin được quyền phát hành. Tài khoản tổ chức không bị yêu cầu này. |
| Mã định danh app | `com.tripmind.app` trong [app.config.ts](app.config.ts) là giá trị tạm. Mã này **không đổi được** sau lần tải lên đầu tiên. Nên dùng tên miền bạn sở hữu, viết ngược. |
| API production qua HTTPS | Đặt `EXPO_PUBLIC_API_URL`. Người duyệt dùng app thật, nên API phải chạy suốt thời gian duyệt và AI phải dùng mô hình thật, không phải `mock`. |
| Trang web công khai | Đặt `EXPO_PUBLIC_WEB_URL`. Phải mở được `/privacy`, `/terms`, `/account/delete` mà không cần đăng nhập. Liên kết chia sẻ chuyến đi cũng dùng địa chỉ này. |
| Email hỗ trợ | Đặt `EXPO_PUBLIC_SUPPORT_EMAIL` (app) và `NEXT_PUBLIC_SUPPORT_EMAIL` (web). Phải có người đọc. |
| Tên nhà cung cấp AI | Đặt `EXPO_PUBLIC_AI_PROVIDER_NAME`, ví dụ "Google (Gemini)" hoặc "OpenAI". Phải đúng với `LLM_PROVIDER` của API production. |
| Tên đơn vị vận hành | Điền `LEGAL_OPERATOR` trong [src/lib/legal.ts](src/lib/legal.ts) rồi chép file sang `apps/web/src/lib/legal.ts`. Dùng đúng tên trên tài khoản nhà phát triển. Nên nhờ người có chuyên môn pháp lý đọc lại hai văn bản. |
| Icon và màn hình chờ | Các file trong `assets/` vẫn là icon mẫu của Expo. Icon iOS: 1024×1024, không trong suốt, không bo góc. |
| Nhà cung cấp bản đồ | Mặc định dùng OpenFreeMap: miễn phí, cho phép app thương mại, nhưng không cam kết luôn hoạt động. Cần cam kết thì đặt `EXPO_PUBLIC_MAP_STYLE_URL` tới nhà cung cấp có hợp đồng (style theo schema OpenMapTiles). |
| Tài khoản demo cho người duyệt | Một tài khoản du khách trên production, có sẵn 1–2 chuyến đi. Không dùng tài khoản thật của ai. |

Các biến `EXPO_PUBLIC_*` cho bản store được đặt trong môi trường `production` của EAS, không ghi vào file trong repo:

```bash
npx eas-cli@latest env:create --environment production --name EXPO_PUBLIC_API_URL --value https://api.ten-mien-cua-ban.vn --visibility plaintext
```

Lặp lại cho từng biến. Để `check:store` đọc được cùng giá trị trên máy:

```bash
npx eas-cli@latest env:pull --environment production
```

## 3. Quy định và cách app đáp ứng

### App Store (Apple)

| Quy định | App đáp ứng thế nào |
| --- | --- |
| 5.1.1(v): app cho tạo tài khoản phải cho xoá tài khoản ngay trong app | Tài khoản › Xoá tài khoản. Xoá hẳn dữ liệu, không chỉ vô hiệu hoá. |
| 5.1.1(v): không bắt đăng nhập cho tính năng không cần tài khoản | Khám phá, bản đồ, chi tiết điểm đến và chuyến đi được chia sẻ dùng được khi chưa đăng nhập. |
| 5.1.1(ii), 5.1.1(iii): chỉ xin quyền cần thiết, giải thích rõ | Chỉ một quyền: vị trí khi đang dùng app, hỏi lúc bấm "Gần tôi". Từ chối vẫn dùng app bình thường. |
| 5.1.2(i): nói rõ và xin phép trước khi chia sẻ dữ liệu cá nhân cho AI bên thứ ba | Màn hình đồng ý nêu tên nhà cung cấp, hiện trước câu hỏi đầu tiên; thu hồi được trong Tài khoản. |
| 1.2: nội dung do AI tạo cần cách báo cáo | Nút báo cáo dưới mỗi câu trả lời. Bạn phải đọc và xử lý các báo cáo (mục 7). |
| 2.1: app hoàn chỉnh, không lỗi, không nội dung giữ chỗ | Cần bạn kiểm thử trên thiết bị thật (mục 4) và thay icon mẫu. |
| 2.3: mô tả và ảnh chụp đúng với app | Chỉ mô tả các tính năng ở mục 1. |
| 2.5.19 (theo nguồn thứ cấp, bản cập nhật 10/2026): không có tính năng ẩn | App không có cờ bật tính năng từ xa hay màn hình ẩn. |
| 3.1.1: hàng hoá số phải bán qua In-App Purchase | App không bán gì. |
| 4.8: Sign in with Apple | Không bắt buộc vì app chỉ đăng nhập bằng email và mật khẩu. Nếu sau này thêm đăng nhập Google/Facebook thì phải thêm. |
| Privacy manifest, khai báo mã hoá | Khai trong [app.config.ts](app.config.ts): `privacyManifests`, `ITSAppUsesNonExemptEncryption=false`. |
| SDK tối thiểu khi tải lên | Build bằng EAS với image mặc định của SDK 58. Kiểm tra trang "Upcoming Requirements" trước khi build. |

### Google Play

| Quy định | App đáp ứng thế nào |
| --- | --- |
| App mới phải nhắm API level theo yêu cầu hiện hành | Expo SDK 58 đặt target mặc định đủ mới; xem số cụ thể trong log build và đối chiếu trang yêu cầu target API. |
| Hỗ trợ trang nhớ 16 KB | React Native 0.88 đáp ứng; app không có thư viện native tự viết. |
| Xoá tài khoản: trong app **và** một địa chỉ web | Trong app như trên; web tại `/account/delete`. |
| Biểu mẫu Data safety khớp với hành vi thật | Câu trả lời ở mục 6. |
| Quyền tối thiểu | Manifest chỉ còn INTERNET, VIBRATE, ACCESS_COARSE_LOCATION. Các quyền thư viện tự thêm bị chặn trong `blockedPermissions`. |
| Nội dung do AI tạo: có cách để người dùng báo cáo | Nút báo cáo dưới mỗi câu trả lời. |
| App access: người duyệt phải vào được phần cần đăng nhập | Khai tài khoản demo trong Play Console. |
| Định dạng AAB | Build production của EAS tạo AAB. |

`npm run check:store` kiểm tra lại các dòng liên quan tới cấu hình mỗi lần chạy, để một thư viện thêm sau này không lặng lẽ thêm quyền hay SDK theo dõi.

## 4. Build và kiểm thử

Mọi lệnh chạy trong `apps/mobile`. Không cần cài gì toàn cục: EAS CLI chạy qua `npx`.

```bash
npm ci
```

```bash
npm run typecheck && npm test && npm run check:store
```

Đăng nhập Expo và gắn dự án (một lần; lệnh thứ hai ghi `extra.eas.projectId`, hãy thêm nó vào `app.config.ts` theo hướng dẫn lệnh in ra):

```bash
npx eas-cli@latest login
```

```bash
npx eas-cli@latest init
```

Bản thử cài trực tiếp lên máy (Android: file APK; iOS: cần đăng ký thiết bị bằng `npx eas-cli@latest device:create` trước):

```bash
npx eas-cli@latest build --profile preview --platform all
```

Những gì cần tự tay thử trên một máy Android và một iPhone trước khi gửi duyệt. Đây là các đường đi chưa được kiểm chứng trên thiết bị:

1. Mở app khi chưa đăng nhập, tìm điểm đến, mở bản đồ, bấm "Cả nước" để thấy Hoàng Sa và Trường Sa, bấm một điểm trên bản đồ, rồi bấm "Chỉ đường" và mở thử từng app.
2. Bấm "Gần tôi": hộp thoại quyền hiện chuỗi tiếng Việt; thử cả Cho phép và Từ chối. Trên Android app chỉ có quyền vị trí gần đúng, hãy xác nhận vẫn ra kết quả.
3. Đăng ký, đăng xuất, đăng nhập lại; tắt hẳn app rồi mở lại vẫn còn đăng nhập.
4. Trợ lý AI: màn hình đồng ý hiện trước câu hỏi đầu tiên và có đúng tên nhà cung cấp; hỏi một câu; báo cáo câu trả lời.
5. Lập lịch trình AI, lưu thành chuyến đi, đổi thứ tự điểm dừng, lưu.
6. Chia sẻ chuyến đi (bảng chia sẻ của hệ điều hành), mở liên kết đó ở mục Tài khoản.
7. Lưu ngoại tuyến, bật chế độ máy bay, mở lại chuyến đi.
8. Xoá tài khoản: sai mật khẩu bị từ chối; đúng mật khẩu thì về trạng thái chưa đăng nhập và không đăng nhập lại được.
9. Bàn phím không che ô nhập; nút quay lại của Android hoạt động ở mọi màn hình; cỡ chữ hệ thống lớn không làm vỡ bố cục.

Khi mọi thứ ổn:

```bash
npm run check:store -- --release
```

```bash
npx eas-cli@latest build --profile production --platform all
```

```bash
npx eas-cli@latest submit --profile production --platform ios
```

```bash
npx eas-cli@latest submit --profile production --platform android
```

Lệnh submit đưa bản iOS lên TestFlight và bản Android vào nhánh internal ở dạng nháp. Gửi duyệt là thao tác bạn tự bấm trong App Store Connect và Play Console sau khi điền hồ sơ ở mục 5 và 6. Lần tải Android đầu tiên có thể phải làm bằng tay trong Play Console trước khi EAS submit dùng được; EAS sẽ báo nếu vậy.

## 5. Hồ sơ App Store Connect

- **Tên**: TripMind AI (tối đa 30 ký tự). **Ngôn ngữ chính**: Tiếng Việt. **Danh mục**: Travel.
- **Privacy Policy URL**: `<web>/privacy`. **Support URL**: một trang có thông tin liên hệ thật.
- **App Privacy**. Chọn "Yes, we collect data", rồi khai đúng như privacy manifest:

  | Loại dữ liệu | Gắn với danh tính | Mục đích | Theo dõi |
  | --- | --- | --- | --- |
  | Contact Info › Email Address | Có | App Functionality | Không |
  | Contact Info › Name | Có | App Functionality | Không |
  | User Content › Other User Content (chuyến đi, câu hỏi, báo cáo) | Có | App Functionality | Không |
  | Location › Coarse Location | Không | App Functionality | Không |
  | Search History | Không | Analytics | Không |

- **Age Rating**: trả lời bảng hỏi đúng thực tế. App không có nội dung người lớn, cờ bạc, mua bán; có nội dung do AI tạo. Chính sách ghi app không dành cho trẻ dưới 13 tuổi.
- **Export compliance**: đã trả lời sẵn trong bản build, không cần làm gì thêm.
- **Ảnh chụp màn hình**: bắt buộc bộ iPhone 6,9 inch (1320×2868 hoặc 1290×2796). Không cần bộ iPad vì app không khai hỗ trợ iPad. Chụp từ app thật, không ghép cảnh không có trong app.
- **Phân phối**: nếu phát hành ở Liên minh châu Âu, Apple yêu cầu khai tư cách thương nhân (DSA). Phát hành riêng ở Việt Nam trước thì không cần.
- **App Review Information**: điền tài khoản demo và ghi chú. Mẫu ghi chú:

  ```text
  TripMind AI helps travelers find places in Vietnam, ask travel questions and plan trips.

  Demo account: <email> / <password>
  - Browsing places and the map works without signing in.
  - AI features (tab "Trợ lý AI" and "Lập lịch trình bằng AI") need sign-in. Before the first
    request the app shows a consent screen naming the third-party AI provider (<provider>).
    Consent can be withdrawn in Tài khoản > Quyền riêng tư.
  - Each AI answer has a "Báo cáo câu trả lời" (report) button.
  - Account deletion: Tài khoản > Xoá tài khoản. It deletes the account and its data at once.
  - Location is requested only when the user taps "Gần tôi" and is not stored.
  - The app has no purchases, ads or tracking.
  ```

## 6. Hồ sơ Google Play Console

- **App access**: chọn "All or some functionality is restricted", điền tài khoản demo.
- **Ads**: No. **Content rating**: trả lời bảng hỏi IARC đúng thực tế. **Target audience**: từ 13 tuổi trở lên. **News app**: No.
- **Data safety**:
  - Thu thập dữ liệu: Có. Mã hoá khi truyền: Có. Người dùng yêu cầu xoá được: Có.
  - Personal info › Name, Email address: thu thập, không chia sẻ, mục đích App functionality và Account management, bắt buộc.
  - Location › Approximate location: thu thập, xử lý tức thời (ephemeral), tuỳ chọn, mục đích App functionality.
  - App activity › In-app search history: thu thập, mục đích Analytics. App activity › Other user-generated content (chuyến đi, câu hỏi cho AI): thu thập, mục đích App functionality.
  - Về mục "chia sẻ": câu hỏi được chuyển cho nhà cung cấp AI để tạo câu trả lời. Google coi việc chuyển cho bên xử lý thay mặt bạn là không phải "sharing", với điều kiện bạn có thoả thuận xử lý dữ liệu với nhà cung cấp đó. Nếu không có thoả thuận như vậy, hãy khai là có chia sẻ.
- **Account deletion**: điền `<web>/account/delete`.
- **Privacy policy**: `<web>/privacy`.
- **Store listing**: icon 512×512, ảnh bìa 1024×500, ít nhất 2 ảnh chụp điện thoại. Tiêu đề tối đa 30 ký tự, không dùng từ kiểu "tốt nhất", "số 1".
- **Closed testing** (tài khoản cá nhân): tạo nhánh closed test, mời ít nhất 12 người bằng email Google, họ phải cài và giữ app trong 14 ngày liên tục. Sau đó mới có nút "Apply for production".

## 7. Việc vận hành sau khi phát hành

Cả hai store xét cả cách bạn vận hành, không chỉ bản build.

- Báo cáo câu trả lời AI nằm trong bảng `audit_logs` với `action = 'AI_ANSWER_REPORTED'`. Hiện chưa có màn hình quản trị cho chúng; hãy đọc định kỳ:

  ```sql
  SELECT created_at, metadata_json FROM audit_logs WHERE action = 'AI_ANSWER_REPORTED' ORDER BY created_at DESC LIMIT 50;
  ```

- Email hỗ trợ phải được trả lời. Yêu cầu xoá tài khoản gửi qua email phải được xử lý.
- Khi app thu thập thêm loại dữ liệu mới, sửa cùng lúc: `legal.ts` (hai bản), privacy manifest, App Privacy và Data safety.
- Mỗi bản cập nhật chạy lại `npm run check:store -- --release`.

## 8. Cài thử lên iPhone từ Linux bằng xtool

[xtool](https://github.com/xtool-org/xtool) ký và cài file `.ipa` lên iPhone qua cáp USB mà không cần Mac. Trong dự án này nó chỉ dùng để cài thử:

- xtool **không build được** app Expo/React Native (issue #364 còn mở) nên file `.ipa` vẫn do EAS tạo.
- xtool **chưa tải được** bản build lên App Store (các PR liên quan chưa được gộp) nên việc nộp vẫn qua `eas submit`.

Ngoài xtool, bản `preview` của EAS đã cài được qua đường dẫn EAS cung cấp, và TestFlight là cách đơn giản nhất cho người thử. Dùng xtool khi bạn muốn cài lại nhanh qua cáp.

Theo yêu cầu không cài gì ra ngoài dự án, hãy để xtool trong thư mục `tools/` của `apps/mobile` (thư mục này đã được git bỏ qua):

1. Tải file AppImage của bản phát hành ổn định từ trang Releases của xtool về `apps/mobile/tools/xtool`, rồi `chmod +x tools/xtool`.
2. Cắm iPhone, bấm "Tin cậy máy tính này". Máy đã có sẵn `usbmuxd`.
3. Đăng nhập Apple ID trong xtool. Bạn tự nhập mật khẩu và mã xác thực; xem `./tools/xtool --help` để biết đúng tên lệnh của bản bạn tải.
4. Cài: `./tools/xtool install duong-dan/TripMind.ipa`.

Lưu ý: với Apple ID miễn phí, app cài kiểu này hết hạn sau 7 ngày. Phần dựng app Swift của xtool cần bạn tự tải Xcode.xip (nhiều GB); việc chỉ cài `.ipa` không cần bước đó, nhưng tôi chưa chạy thử trên máy này.

## 9. Những gì chưa được kiểm chứng

- Chưa có bản build native nào được tạo hay chạy trên thiết bị. Đã kiểm chứng: kiểm tra kiểu, test, đóng gói JavaScript cho Android, iOS và web, `expo-doctor`, và toàn bộ luồng chính trên bản web của app với API thật chạy trên bản sao dữ liệu.
- Bản đồ (có Hoàng Sa, Trường Sa) và nút chỉ đường mới chạy thử trên bản web của app. Cần thử trên iPhone và Android thật: bản đồ hiện đủ nền, kéo bằng hai ngón, và nút chỉ đường mở đúng Google Maps, Apple Maps, Waze.
- Các mốc sau lấy từ nguồn thứ cấp, cần xem lại trang chính thức: nội dung bản cập nhật App Review Guidelines tháng 10/2026 (AI thuộc 1.2, mục 2.5.19), yêu cầu SDK iOS từ tháng 4/2027, và mức API level Google Play đang yêu cầu.
- Văn bản chính sách và điều khoản do kỹ sư soạn theo đúng hành vi của hệ thống, chưa qua luật sư.

## 10. Nguồn chính thức

- App Review Guidelines: https://developer.apple.com/app-store/review/guidelines/
- Apple, yêu cầu sắp áp dụng: https://developer.apple.com/news/upcoming-requirements/
- Google Play, yêu cầu thử nghiệm với tài khoản cá nhân mới: https://support.google.com/googleplay/android-developer/answer/14151465
- Google Play, yêu cầu target API level: https://support.google.com/googleplay/android-developer/answer/11926878
- Android, trang nhớ 16 KB: https://developer.android.com/guide/practices/page-sizes
- Google Play, trung tâm chính sách: https://play.google.com/about/developer-content-policy/
- Expo, build và submit: https://docs.expo.dev/eas/
- xtool: https://github.com/xtool-org/xtool
