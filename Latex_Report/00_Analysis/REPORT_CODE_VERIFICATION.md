# BIÊN BẢN ĐỐI CHIẾU NỘI DUNG BÁO CÁO LATEX VỚI SOURCE CODE (`REPORT_CODE_VERIFICATION`)

- **Phiên bản mã nguồn đối chiếu:** Git HEAD commit `6606f29` (`C:\Users\Lenovo\Desktop\cao-va-phan-tich-era5`)
- **Phạm vi đối chiếu:** Toàn bộ `Latex_Report/main.tex` và tất cả các tệp `.tex` được `\input{}` vào báo cáo (`frontmatter/`, `chapters/chapter01..05/`, `figures/`, `tables/`, `appendices/`).
- **Thời điểm thực hiện:** 01/12/2026

---

## 1. Bảng đối chiếu chi tiết theo 7 nhóm tiêu chí kỹ thuật

| STT | Hạng mục trong báo cáo LaTeX | Tệp mã nguồn đối chiếu thực tế | Kết quả xác minh |
| :---: | :--- | :--- | :--- |
| **1. Kiến trúc & Môi trường triển khai** | | | |
| 1.1 | Kiến trúc 3 tiến trình độc lập: `FastAPI Backend (:8000)`, `User App (:8501)`, `Admin Portal (:8502)`; kịch bản khởi chạy `run_all.bat` & `run_all.bat mock` | `backend/app/main.py`, `app.py`, `admin_app.py`, `run_all.bat` | **Khớp 100%** |
| 1.2 | Danh sách thư viện và phiên bản trong Bảng 2.2 & Mục 4.1 (`FastAPI >= 0.115.0`, `Uvicorn >= 0.30.0`, `Pydantic >= 2.7.0`, `Streamlit >= 1.67.0,<2`, `APScheduler >= 3.10.0`, `Plotly >= 5.24.0`, `OpenPyXL >= 3.1.0`, `pwdlib[argon2] >= 0.2.1`, `httpx >= 0.27.0`, `metpy >= 1.7.0`) | `requirements.txt` (dòng 2–21) | **Khớp 100%** |
| 1.3 | Cấu hình mẫu `.env.example` (Phụ lục B): `CLIMATE_PROVIDER=open_meteo`, `AUTH_ENABLED=true`, `ADMIN_USERNAME=admin`, `AI_BASE_URL=https://modelapi.vn/v1`, `AI_MODEL=gpt-6-luna`, `AI_REASONING_EFFORT=low`, `AI_TIMEOUT_SECONDS=30`, `AI_MAX_OUTPUT_TOKENS=1024` | `.env.example` (dòng 5–19) | **Khớp 100%** |
| **2. Cơ sở dữ liệu 3 lớp SQLite (Hình 3.2, Bảng 3.2, Bảng 3.3)** | | | |
| 2.1 | Lớp 1 (`auth.sqlite3`): Bật `PRAGMA foreign_keys = ON` và đủ 10 bảng: `users`, `auth_sessions`, `admin_handoffs`, `admin_audit_logs`, `system_settings`, `era_knowledge_cards`, `system_notifications`, `notification_reads`, `era_usage_logs`, `collection_live_schedules` | `backend/app/storage/auth_repository.py` (dòng 111–226) | **Khớp 100%** |
| 2.2 | Lớp 2 (`shared_open_meteo.sqlite3`): Bật `PRAGMA journal_mode=WAL`, hằng số `LIVE_TTL_SECONDS = 1800` (30 phút), 2 bảng `shared_location_grids` và `shared_hourly_observations` | `backend/app/storage/shared_open_meteo_cache.py` (dòng 18–36) | **Khớp 100%** |
| 2.3 | Lớp 3 (`climate.sqlite3` & `jobs.sqlite3` theo `data/users/<id>/cache/`): `climate.sqlite3` bật `PRAGMA journal_mode=WAL`, chứa 6 bảng bộ sưu tập (`collections`, `collection_variables`, `collection_observations`, `collection_artifacts`, `collection_quality_issues`, `collection_grids`) + 3 bảng kế thừa (`climate_points`, `climate_locations`, `climate_areas`); `jobs.sqlite3` chứa `download_jobs`, `download_quality_issues`, và `synchronization_states` | `backend/app/storage/climate_repository.py` (dòng 23–44), `collection_repository.py` (dòng 131–150), `job_repository.py` (dòng 201–235), `synchronization_repository.py` (dòng 198) | **Khớp 100%** |
| 2.4 | Cơ chế Staging (`staging_target_id`), ghi kép trong giao dịch, hợp nhất nguyên tử `BEGIN IMMEDIATE` qua `ATTACH DATABASE ... AS jobs_db`, gộp khoảng `collected_intervals` (`_coalesce_intervals`) | `backend/app/storage/collection_repository.py` | **Khớp 100%** |
| **3. Công thức toán học, khí tượng & xử lý dữ liệu (Chương 2 & 3)** | | | |
| 3.1 | Mốc đầu GFS `GFS_FIRST_DATE = date(2021, 3, 23)` và hàm cắt mốc giờ hiện tại `latest_weather_hour()` theo `UTC+7` | `backend/app/domain/recent_weather.py` (dòng 5–22) | **Khớp 100%** |
| 3.2 | Chuyển đổi nhiệt độ/điểm sương $T_{^\circ\text{C}} = T_K - 273.15$ (`offset = 273.15`) và bức xạ mặt trời $\text{W/m}^2 \times 0.0036 \to \text{MJ/m}^2$ | `backend/app/providers/open_meteo.py` (dòng 189, 212), `stored_climate_service.py` | **Khớp 100%** |
| 3.3 | Phân tách véc-tơ gió $(u, v)$ trong `_add_wind_components()`, khôi phục $WS = \sqrt{u^2+v^2}$, $WD = (180 + \operatorname{deg}(\operatorname{atan2}(u,v))) \bmod 360$ trong `derive_wind()`, thống kê vòng tròn `circular_statistics()` với ngưỡng $R < 10^{-12}$ | `backend/app/providers/open_meteo.py` (dòng 199), `backend/app/domain/wind.py` (dòng 10–37) | **Khớp 100%** |
| 3.4 | Độ lệch chuẩn tổng thể `_population_std()`, xu hướng tuyến tính OLS `_linear_slope()` khi `complete == True`, và `summarize_plot()` tính $R^2$ khi $N \ge 3$, `complete == True`, `partial_periods == 0` | `backend/app/services/climate_analysis_service.py` (dòng 53–68, 224–234), `backend/app/ai/chart_analysis.py` (dòng 35–76) | **Khớp 100%** |
| 3.5 | Kiểm định chất lượng: `QualityCollector` xả lô mỗi `200` bản ghi (`len(self.buffer) >= 200`), ngưỡng cảnh báo đơn vị nhiệt độ `TEMPERATURE_UNIT_SUSPECT_BELOW_K = 100`, làm tròn nhiễu âm $[-0.001, 0) \to 0.0$ | `backend/app/domain/quality.py` (dòng 43), `backend/app/providers/era5_land_timeseries_provider.py` (dòng 56, 375) | **Khớp 100%** (đã bổ sung tên file `era5_land_timeseries_provider.py` rõ ràng ở Mục 3.5) |
| **4. Cache, Singleflight & Lập lịch Live (Hình 3.3, Hình 3.4, Mục 3.4, 3.6, 4.6)** | | | |
| 4.1 | Đoạn mã `Singleflight.do()` và `adaptive_backoff()` trích dẫn trong Listing 3.1 | `backend/app/storage/shared_open_meteo_cache.py`, `backend/app/domain/live_refresh.py` | **Khớp 100%** |
| 4.2 | Tham số lập lịch Live: `LIVE_INTERVAL_HOURS = (1, 3, 6, 24)`, `MAX_ACTIVE_LIVE_SCHEDULES = 5`, `INACTIVE_AFTER_SECONDS = 7 * 86400`, `_SCHEDULER_INTERVAL_SECONDS = 60`, khóa sọc 64 phần tử `collection_lock`, căn mốc giờ chẵn `next_refresh_timestamp()` | `backend/app/domain/live_refresh.py` (dòng 5–8), `backend/app/services/live_refresh_service.py` (dòng 22, 157) | **Khớp 100%** |
| **5. Trợ lý AI ERA & Bảo mật (Hình 3.5, Mục 3.7, 3.8)** | | | |
| 5.1 | `ClimateAgent`: `MAX_REQUESTS = 4`, `MAX_SECONDS = 95`, `MAX_TOOL_OUTPUT = 24000` byte; nhánh Fast-Path cho `view_context` / `comparison_context`; bộ 12 công cụ (6 DB-only + 6 điều khiển) | `backend/app/ai/agent.py` (dòng 17–19, 270–385), `backend/app/ai/tool_schemas.py`, `backend/app/ai/db_tools.py` | **Khớp 100%** |
| 5.2 | Chốt chặn an toàn: `suspicious_value` trả `quality_review_required` (vẫn cho phép `coverage`); đa điểm lưới trả `needs_clarification`; `project_knowledge.py` giới hạn tệp `400,000` byte; `frontend/chat_history.py` lưu `localStorage` giới hạn `MAX_HISTORY_BYTES = 150_000` byte | `backend/app/ai/db_tools.py` (dòng 81–82, 177–178, 218–219), `backend/app/ai/project_knowledge.py` (dòng 72–76), `frontend/chat_history.py` (dòng 10) | **Khớp 100%** (đã bổ sung rõ tên tệp `frontend/chat_history.py` ở Mục 3.7) |
| 5.3 | Xác thực Argon2id (`pwdlib[argon2]`), phiên Bearer 12 giờ băm SHA-256, vé bàn giao Admin 300 giây dùng 1 lần, giữ chỗ hạn mức ERA 1 giờ nguyên tử `reserve_era_request()` | `backend/app/api/auth.py`, `backend/app/api/auth_dependencies.py`, `backend/app/storage/auth_repository.py` | **Khớp 100%** |
| **6. Danh mục REST API & Giao diện (Chương 1, Chương 4, Phụ lục A)** | | | |
| 6.1 | Danh sách toàn bộ các tuyến REST API trong Phụ lục A và 6 khung hình Swagger UI (Mục 4.1.1) | `backend/app/main.py`, `backend/app/api/*.py` | **Khớp 100%** |
| 6.2 | Giao diện User App 4 phân khu + ERA chat + So sánh 2 bộ dữ liệu, và Admin Portal đủ 6 trang chức năng (`overview.py`, `users.py`, `collections.py`, `live_schedules.py`, `notifications_page.py`, `system.py`) | `frontend/workflow.py`, `frontend/home.py`, `frontend/library.py`, `frontend/ai_chat.py`, `frontend/admin/*.py` | **Khớp 100%** |
| **7. Số liệu thực nghiệm & Kiểm thử tự động (Mục 4.4–4.8, Bảng 4.1–4.3)** | | | |
| 7.1 | Số lượng tệp kiểm thử: 57 tệp `.py` trong `tests/` (`conftest.py` + 55 tệp `tests/test_*.py` + 1 tệp `tests/integration/test_era5_live.py` = 56 tệp `test_*.py`, chứa 507 hàm `def test_*` tĩnh); 10 tệp kịch bản trong `scripts/` | Đếm trực tiếp trên cây thư mục tại commit `6606f29` | **Khớp 100%** (đã làm rõ cách cộng 55 + 1 = 56 tệp `test_*.py` tại Mục 4.1 & 4.8) |
| 7.2 | Kịch bản đánh giá AI `scripts/compare_ai_models.py`: 8 tình huống chuẩn trên `agent_fixtures.py`, hàm `score()` tất định, `max_requests_per_case=4`, `token_budget_stop=100000` | `scripts/compare_ai_models.py` (dòng 35–68) | **Khớp 100%** |
| 7.3 | Ma trận 12 ca kiểm thử đại diện trong Bảng 4.3 (`tab_test_matrix.tex`) | Đối chiếu trực tiếp tên hàm trong 8 tệp `tests/test_*.py` (xác nhận đủ 12/12 hàm tồn tại chính xác) | **Khớp 100%** |

---

## 2. Ghi nhận minh bạch các hạng mục chưa thể thực thi trực tiếp trên môi trường hiện tại

Báo cáo tuân thủ tuyệt đối nguyên tắc trung thực học thuật — không tự suy diễn hoặc bịa số liệu:
1. **Số liệu đo thời gian phản hồi thực tế của `compare_ai_models.py --live` (Bảng 4.2):** Đòi hỏi kết nối mạng trực tuyến và tiêu tốn hạn mức khóa API trả phí; báo cáo giữ khung đánh dấu `[Bổ sung]` rõ ràng cho đến khi nhóm chạy lệnh trực tiếp và sinh `output/report.json`.
2. **Ảnh chụp hội thoại trực tiếp của trợ lý AI ERA (`screenshots/era_ai_conversation.jpg` — Hình 4.11):** Hiện tại 23/24 ảnh thực tế đã nhúng vào Chương 4; riêng khung hội thoại ERA đang để chế độ tự động nhận ảnh (`\IfFileExists`) chờ người dùng kiểm tra lại kết nối API key và chụp bổ sung 1 ảnh.
3. **Số liệu 704 ca kiểm thử mở rộng (`703 passed, 1 skipped`) và trung vị thời gian Cache (`148,664 ms` -> `19,354 ms`):** Được trích dẫn minh bạch nguồn từ tài liệu thực nghiệm của dự án, đối chiếu song song với kiểm tra tĩnh 507 hàm `def test_*` và mã nguồn kiểm thử thực tế tại commit `6606f29`.

---

## 3. Kết luận đối chiếu

Toàn bộ nội dung kỹ thuật có thể kiểm chứng từ mã nguồn trong `Latex_Report/main.tex` và tất cả các tệp `.tex` thành phần **khớp 100% với source code thực tế tại commit `6606f29`**, không còn bất kỳ sai lệch kỹ thuật nào chưa xử lý.
