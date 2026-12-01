# DANH MỤC REST API HỆ THỐNG WEATHER HUB (`API_ANALYSIS`)

Xác minh trực tiếp từ các router trong `backend/app/api/`.

## 1. Hệ thống & Thông báo (`backend/app/api/routes.py`)
| Method | Endpoint | Phân quyền | Chức năng |
|---|---|---|---|
| `GET` | `/health` | Công khai | Kiểm tra trạng thái sống Backend (`{"status": "ok"}`). |
| `GET` | `/api/v1/system/announcement` | Công khai | Lấy biểu ngữ thông báo toàn hệ thống từ `system_settings`. |
| `GET` | `/api/v1/system/notifications` | Tùy chọn Bearer | Lấy danh sách thông báo đang hoạt động (tối đa 50) và `unread_count`. |
| `POST` | `/api/v1/system/notifications/read` | User | Đánh dấu đã đọc một hoặc toàn bộ thông báo đang hoạt động. |

## 2. Xác thực & Quản trị (`backend/app/api/auth.py`, prefix `/api/v1/auth`)
| Method | Endpoint | Phân quyền | Chức năng |
|---|---|---|---|
| `POST` | `/api/v1/auth/register` | Công khai | Đăng ký tài khoản mới (từ chối tên quản trị dự phòng), tạo phiên 12h. |
| `POST` | `/api/v1/auth/login` | Công khai | Xác thực Argon2id, tạo phiên SHA-256 12h, ghi nhận `last_login_at`/`last_active_at`. |
| `GET` | `/api/v1/auth/me` | User | Trả về thông tin tài khoản hiện tại `{id, username, is_admin}`. |
| `POST` | `/api/v1/auth/logout` | User | Thu hồi phiên hiện tại (`revoked_at`). |
| `POST` | `/api/v1/auth/admin/handoff` | Admin | Cấp vé bàn giao dùng 1 lần (hiệu lực 300s) để chuyển sang `:8502`. |
| `POST` | `/api/v1/auth/admin/handoff/redeem` | Công khai (vé) | Đổi vé bàn giao hợp lệ thành phiên Bearer 12h mới. |
| `GET` | `/api/v1/auth/users` | Admin | Liệt kê tài khoản kèm thời gian không hoạt động, số phiên, số lịch Live, dung lượng. |
| `POST` | `/api/v1/auth/users` | Admin | Tạo tài khoản mới (kèm tùy chọn quyền Admin), có ghi audit log. |
| `PATCH` | `/api/v1/auth/users/{user_id}` | Admin | Bật/tắt `is_admin`, `is_active` (chặn tự hạ quyền hoặc khóa admin gốc). |
| `DELETE` | `/api/v1/auth/users/{user_id}` | Admin | Xóa tài khoản và thư mục `data/users/{user_id}` (chặn xóa chính mình/admin gốc). |
| `POST` | `/api/v1/auth/users/{user_id}/reset-password` | Admin | Đặt lại mật khẩu, thu hồi vé handoff và tùy chọn thu hồi phiên. |
| `POST` | `/api/v1/auth/users/{user_id}/revoke-sessions` | Admin | Thu hồi toàn bộ phiên và vé handoff của tài khoản. |
| `GET` | `/api/v1/auth/admin/overview` | Admin | Thống kê tổng quan: người dùng, phiên, bộ dữ liệu, dung lượng, scheduler, Shared Cache, ERA AI, 15 audit log gần nhất. |
| `GET` | `/api/v1/auth/admin/era-control` | Admin | Đọc chính sách ERA, thống kê sử dụng 24h/7d, cấu hình hiệu lực và metadata khóa (đã che). |
| `PUT` | `/api/v1/auth/admin/era-control` | Admin | Cập nhật cấu hình AI, hạn mức/giờ, bật/tắt công cụ DB/UI, system prompt & hướng dẫn ghi đè. |
| `POST` | `/api/v1/auth/admin/era-control/test` | Admin | Kiểm tra kết nối nhà cung cấp AI qua `GET {base_url}/models` (timeout 5s). |
| `GET` | `/api/v1/auth/admin/era-knowledge` | Admin | Liệt kê thẻ tri thức mặc định (kèm bản ghi đè) và thẻ tùy chỉnh. |
| `POST` | `/api/v1/auth/admin/era-knowledge` | Admin | Tạo thẻ tri thức tùy chỉnh (`custom_<8hex>`). |
| `PUT` | `/api/v1/auth/admin/era-knowledge/{card_id}` | Admin | Cập nhật thẻ tùy chỉnh hoặc ghi đè thẻ mặc định. |
| `DELETE` | `/api/v1/auth/admin/era-knowledge/{card_id}` | Admin | Xóa thẻ tùy chỉnh hoặc khôi phục thẻ mặc định. |
| `PUT` | `/api/v1/auth/admin/announcement` | Admin | Cập nhật biểu ngữ thông báo hệ thống. |
| `GET` | `/api/v1/auth/admin/notifications` | Admin | Liệt kê toàn bộ thông báo kèm `read_count`. |
| `POST` | `/api/v1/auth/admin/notifications` | Admin | Tạo thông báo / changelog mới. |
| `PATCH` | `/api/v1/auth/admin/notifications/{notification_id}` | Admin | Bật/tắt `is_active` hoặc `pinned` trên thông báo. |
| `DELETE` | `/api/v1/auth/admin/notifications/{notification_id}` | Admin | Xóa thông báo. |
| `POST` | `/api/v1/auth/admin/shared-cache/prune` | Admin | Dọn các dòng Live hết hạn (`is_historical=0 AND fetched_at < now - 1800`). |
| `DELETE` | `/api/v1/auth/admin/shared-cache` | Admin | Xóa sạch Shared Open-Meteo Cache và đặt lại chỉ số đo. |
| `POST` | `/api/v1/auth/admin/health/ping` | Admin | Ping trực tiếp Open-Meteo Forecast (Hà Nội) và kiểm tra cấu hình khóa AI. |
| `GET` | `/api/v1/auth/admin/live-schedules` | Admin | Liệt kê toàn bộ lịch Live của mọi tài khoản kèm `adaptive_backoff` & `next_refresh_at`. |
| `POST` | `/api/v1/auth/admin/live-schedules/disable-all` | Admin | Tạm dừng tất cả lịch Live đang bật (`disabled_reason='disabled_by_admin'`). |
| `POST` | `/api/v1/auth/admin/live-schedules/enable-all` | Admin | Bật lại các lịch do admin tắt (tôn trọng giới hạn 5 lịch/tài khoản). |
| `DELETE` | `/api/v1/auth/admin/live-schedules/cleanup` | Admin | Dọn các bản ghi lịch đã tắt thủ công (`enabled=0 AND disabled_reason IS NULL`). |
| `POST` | `/api/v1/auth/admin/live-schedules/{user_id}/{collection_id}/enable` | Admin | Bật lịch Live cho bộ Open-Meteo của người dùng. |
| `POST` | `/api/v1/auth/admin/live-schedules/{user_id}/{collection_id}/disable` | Admin | Tắt lịch Live chỉ định (`disabled_reason='disabled_by_admin'`). |
| `POST` | `/api/v1/auth/admin/live-schedules/{user_id}/{collection_id}/refresh` | Admin | Chạy làm mới thủ công ngay cho bộ Open-Meteo của người dùng. |
| `POST` | `/api/v1/auth/admin/jobs/{user_id}/{job_id}/cancel` | Admin | Hủy tác vụ tải đang chạy của người dùng. |
| `DELETE` | `/api/v1/auth/admin/collections/{user_id}/{collection_id}` | Admin | Xóa bộ dữ liệu, tác vụ liên quan và lịch Live của người dùng. |
| `DELETE` | `/api/v1/auth/admin/collections/cleanup-failed` | Admin | Dọn hàng loạt bộ dữ liệu/tác vụ lỗi, bị hủy hoặc gián đoạn trên mọi tài khoản. |
| `GET` | `/api/v1/auth/admin/audit-logs` | Admin | Xem nhật ký thao tác quản trị (`limit` mặc định 50). |
| `GET` | `/api/v1/auth/admin/collection-history` | Admin | Xem lịch sử thu thập tổng hợp toàn hệ thống (tối đa 200/user, 1000 tổng). |

## 3. Thu thập, Bộ dữ liệu, Lưu trữ, Phân tích & Trợ lý AI
| Router | Method | Endpoint | Phân quyền | Chức năng |
|---|---|---|---|---|
| `downloads` | `POST` | `/api/v1/downloads` | User | Tạo tác vụ tải dữ liệu nền (202 Accepted). |
| `downloads` | `GET` | `/api/v1/jobs`, `/api/v1/jobs/{job_id}`, `/api/v1/jobs/{job_id}/quality` | User | Danh sách, chi tiết và báo cáo chất lượng tác vụ tải. |
| `downloads` | `POST` | `/api/v1/jobs/{job_id}/cancel` | User | Hủy hợp tác tác vụ đang chờ hoặc đang chạy. |
| `collections` | `GET` | `/api/v1/collections`, `/api/v1/collections/{id}` | User | Liệt kê (ẩn bản staging đang chạy) và xem chi tiết bộ dữ liệu. |
| `collections` | `DELETE` | `/api/v1/collections/{id}` | User | Xóa bộ dữ liệu đã kết thúc, tác vụ và lịch Live dưới `collection_lock`. |
| `collections` | `GET/PUT` | `/api/v1/collections/live`, `/api/v1/collections/{id}/live` | LiveUser | Xem và cấu hình lịch cập nhật tự động (chu kỳ 1/3/6/24h, tối đa 5 lịch). |
| `collections` | `POST` | `/api/v1/collections/{id}/refresh` | LiveUser | Làm mới thủ công hoặc tự động bộ Open-Meteo. |
| `collections` | `GET` | `/api/v1/collections/{id}/quality` | User | Xem tóm tắt và danh sách vấn đề chất lượng của bộ dữ liệu. |
| `collections` | `GET` | `/api/v1/collections/{id}/{operation}` | User | Truy vấn snapshot: `timeseries`, `aggregate`, `statistics`, `trend`, `heatmap`, `map`, `timeseries.csv`. |
| `stored_climate` | `GET` | `/api/v1/stored/climate/{timeseries,catalog,timeseries.csv,aggregate,statistics,trend,heatmap,map}` | User | Truy vấn và phân tích chỉ trên dữ liệu đã lưu trong `climate_points` (kèm `missing_ranges`). |
| `climate` | `GET` | `/api/v1/climate/{timeseries,statistics,aggregate,trend,anomaly,compare,heatmap,map}` | User | Tuyến phân tích/truy vấn kế thừa qua `ClimateService` & `ClimateAnalysisService`. |
| `synchronization` | `GET/POST` | `/api/v1/synchronization`, `/config`, `/run`, `/status/{sync_id}` | User | Đồng bộ ERA5 cận thời gian thực kế thừa (trả 409 nếu provider là `open_meteo`). |
| `agent` | `GET` | `/api/v1/agent/status` | User | Trạng thái ERA AI, quyền công cụ và hạn mức câu hỏi trong 1 giờ. |
| `agent` | `POST` | `/api/v1/agent/chat` | User + ERA bật | Hỏi đáp ERA AI (giữ chỗ hạn mức nguyên tử, trả về HTTP 429 nếu vượt ngưỡng). |
| `agent` | `POST` | `/api/v1/agent/resolve-action` | User + ERA bật | Xác thực lại `UIAction` trên dữ liệu SQLite hiện hành trước khi điều hướng UI. |
