# Tests: PostgreSQL backend + React

Bộ test này kiểm thử backend PostgreSQL và React; mã giao diện legacy đã được loại bỏ khỏi runtime. Không khôi phục các giả định SQLite và không gọi CDS, Google hoặc Open-Meteo thật.

## Backend offline

Cài dependencies từ requirements.txt rồi chạy tại root:

```sh
python -m pytest -q
```

- `test_auth_service.py`: đăng ký, đăng nhập, khóa tài khoản, phân quyền admin và vòng đời phiên.
- `test_climate_and_collection_service.py`: thu thập dữ liệu, tạo/xóa bộ sưu tập và điều phối job.
- `test_download_contract.py`: thu thập mọi biến, khoảng giờ UTC+7, validation, bỏ nhãn địa điểm khi sửa tọa độ.
- `test_export_aggregation_regressions.py`: xuất CSV/Excel và hồi quy phép tổng hợp chuỗi thời gian.
- `test_live_refresh_and_google_auth.py`: lịch cập nhật tự động, adaptive backoff và luồng Google OAuth.
- `test_open_meteo_catalog.py`: catalog động vượt 6 biến, parse bundle/null, alias gió và aggregation.
- `test_poster_api.py`: cấu hình Poster (ảnh giao diện Sáng/Tối, zoom/vị trí `light_transform`/`dark_transform`, upload chữ ký ảnh, phân quyền admin).
- `test_profile_and_google_linking.py`: cấu hình `PUBLIC_APP_URL` 1 bước, sinh username tiếng Việt từ tên Google, tạo/đổi mật khẩu, liên kết/đổi/gỡ tài khoản Google giữ nguyên `user_id`, chặn chiếm dụng Google của user khác, chặn admin liên kết Google và thu hồi các phiên khác.
- `test_providers_retry_and_open_meteo.py`: retry/backoff và xử lý lỗi upstream Open-Meteo/ERA5.
- `test_security_regressions.py`: kiểm tra bảo mật header, phân quyền và chống injection.
- `test_stored_climate_and_analysis.py`: truy vấn dữ liệu đã lưu, thống kê mô tả và tính xu hướng.
- `test_synchronization_service.py`: đồng bộ dữ liệu khoảng thiếu và xử lý lỗi đồng bộ.
- `test_web_support_api.py`: HTTP geocoding với upstream giả lập, validation, phản hồi hỏng, lỗi mạng, Excel nhiều biến và ánh xạ lỗi domain.
- `conftest.py`: thay DATABASE_URL bằng địa chỉ không kết nối được và cấm pool PostgreSQL trong test offline. Không gọi lifespan ứng dụng.

Có thể dùng image Python của dự án, không cần khởi động API/PostgreSQL:

```sh
docker run --rm --network none --entrypoint python -v "${PWD}:/workspace:ro" -w /workspace weatherhub:local -m pytest -p no:cacheprovider -q
```

## Frontend

Không thêm framework test hoặc dependency mới; dùng Node built-in test runner và TypeScript hiện có:

```sh
npm --prefix web test
npm --prefix web run typecheck
npm --prefix web run build
```

Bộ test frontend gồm 4 module (24 test case) transpile TypeScript trong bộ nhớ:
- `web/tests/api.test.mjs`: session theo surface, expiry, bearer/passive headers, 401/403, 204 và lỗi mạng.
- `web/tests/pins.test.mjs`: lưu/đọc danh sách ghim không giới hạn, khử trùng lặp và fallback an toàn khi `localStorage` lỗi.
- `web/tests/toast.test.mjs`: store thông báo toàn cục (4 trạng thái, chống spam trùng, giới hạn hàng đợi `MAX_TOASTS` và thông báo subscriber).
- `web/tests/variableCatalog.test.mjs`: danh mục biến, lọc dữ liệu số, định dạng giờ UTC+7, làm sạch tiêu đề địa điểm và giãn nhãn trục biểu đồ `buildAxisTicks`.

## Phạm vi chưa có

Admin CRUD trực tiếp trên PostgreSQL thật, Google OAuth callback thật, ERA và E2E trình duyệt chưa nằm trong bộ test offline này. Test không thay thế smoke check trình duyệt hoặc kiểm chứng nguồn thời tiết thật.
