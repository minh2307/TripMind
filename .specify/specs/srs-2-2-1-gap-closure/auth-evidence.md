# T002 và T003 — Phiên đăng nhập và rate limit

## Phạm vi xác minh

- Login/signup cấp JWT có `jti` riêng, lưu user ID và role trong Redis với TTL khớp thời hạn JWT. Mọi resolver Bearer xác minh trạng thái `ACTIVE` và role hiện tại trong DB. Logout thu hồi đúng phiên và giữ các phiên khác. Token phát hành trước thay đổi cần đăng nhập lại.
- `POST /api/v1/auth/logout` trả 204 khi Redis đã xóa phiên. Web xóa phiên local khi API xác nhận thu hồi hoặc trả 401 cho token không còn dùng được. UI cho phép thử lại nếu mạng hoặc dịch vụ lỗi. Refresh profile giữ token local khi lỗi tạm thời.
- Redis áp cửa sổ cố định 60 giây theo peer đã HMAC cho login, signup, feedback và public. Login và signup có ngân sách riêng. Feedback dùng thêm ngân sách public, Bearer hoặc B2B theo caller. Bearer dùng cùng hạn mức theo user ID qua các phiên. B2B giữ sliding window theo key đã băm. Các giới hạn API có biến cấu hình riêng. Redis lỗi trả 503 trước khi thao tác ghi được phép chạy.
- Địa chỉ peer lấy từ ASGI `request.client`. Thiết lập trusted proxy của Uvicorn xác định khi nào peer đến từ forwarded header. Helper không đọc forwarded header trực tiếp và không ghi địa chỉ thô vào log.
- Production loại credential defaults và đọc credential từ môi trường triển khai hoặc file secret. `.env` có thể chọn production và đặt cấu hình thường, nhưng credential trong đó không cấp quyền chạy production.

## Kết quả

| Check | Lệnh | Kết quả |
|---|---|---|
| API RED trước middleware | `timeout 30s .venv/bin/pytest -q tests/unit/test_auth_sessions.py` | Exit 1, 5 failed và 21 passed. Login, signup, feedback, public và Bearer trả trạng thái bình thường khi vượt ngưỡng. Chạy có phê duyệt vì bản sandbox timeout ở TestClient. |
| Config RED trước sửa | `.venv/bin/pytest -q tests/unit/test_auth_sessions.py -k dotenv_production --tb=short` | Exit 1. `.env` chọn production nhưng thiết lập rơi về development và không từ chối defaults. |
| Config GREEN | `.venv/bin/pytest -q tests/unit/test_auth_sessions.py -k production --tb=short` | 2 passed. Thông báo validation ẩn giá trị credential. |
| API GREEN | `timeout 40s .venv/bin/pytest -q tests/unit/test_auth_sessions.py --tb=short` | 29 passed, hai deprecation warnings, 7.48 giây. Chạy có phê duyệt với các dependency fake. |
| Browser RED | `npm run test:e2e -- --config=/tmp/tripmind-auth.nAha9r/playwright.config.cjs --output=/tmp/tripmind-auth.nAha9r/red` từ `apps/web` | Exit 1, 1 failed. Build trước thay đổi không hiện lỗi thu hồi. Config tạm chọn riêng auth test và port 3178 vì port 3100 đang dùng. |
| Kiểm tra kiểu Web | `npm run typecheck` từ `apps/web` | Exit 0. |
| Ruff và diff | `.venv/bin/ruff check services/api/app/core/config.py services/api/app/core/security.py services/api/app/db/redis_store.py services/api/app/modules/auth/router.py tests/unit/test_auth_sessions.py` và `git diff --check` | Cả hai exit 0. Đã đọc hunks auth/config/Redis/web. |

API tests đi qua ASGI routes với DB và Redis fake. Chưa chạy live Redis/Postgres hoặc ghi vào dịch vụ dùng chung. Kiểm tra browser GREEN nằm trong lượt build và Playwright chung của frontend.
