# Weather Hub — Nền tảng hỗ trợ thu thập, phân tích dữ liệu khí tượng có tích hợp trợ lý AI

**Weather Hub** là nền tảng web phục vụ thu thập, lưu trữ, kiểm định chất lượng, phân tích trực quan chuỗi thời gian khí tượng từ **Open-Meteo** (Historical Forecast / Forecast API — GFS Global) và **ERA5 / ERA5-Land**, tích hợp trợ lý AI **ERA** (hoạt động theo nguyên tắc *DB-Only Grounding*).

**Chạy thử nhanh trên Windows:** cài môi trường theo mục 3, chạy `.\run_all.bat mock` và mở [User App](http://localhost:8501) hoặc [Admin Portal](http://localhost:8502). Chế độ `mock` dùng dữ liệu giả lập để thử toàn bộ quy trình thu thập, xem biểu đồ, xuất CSV/Excel và quản trị mà không cần kết nối nguồn ngoài.

- [1. Tính năng chính](#1-tính-năng-chính)
- [2. Kiến trúc & mã nguồn](#2-kiến-trúc--mã-nguồn)
- [3. Cài đặt & chạy ứng dụng](#3-cài-đặt--chạy-ứng-dụng)
- [4. Hướng dẫn sử dụng & kiểm thử](#4-hướng-dẫn-sử-dụng--kiểm-thử)

---

## 1. Tính năng chính

| Phân hệ | Mô tả chức năng |
| --- | --- |
| **Thu thập dữ liệu** | Tạo tác vụ nền theo tọa độ/vùng, hợp nhất theo địa điểm (*Location-Merged Collections*), tái sử dụng dữ liệu qua **Shared Cache**, **Gap-Filling** và **Singleflight**. |
| **Kho dữ liệu** | Quản lý bộ sưu tập theo từng tài khoản, kiểm tra điểm lưới, độ phủ theo giờ, cảnh báo chất lượng và xuất **CSV / Excel**. |
| **Phân tích & Biểu đồ** | 6 chế độ trực quan hóa Plotly (Chuỗi thời gian, Hoa gió, Heatmap dị thường nhiệt độ, Khí hậu tháng, Bản đồ thời tiết, Thống kê & xu hướng OLS), so sánh đa chuỗi. |
| **Cập nhật tự động (Live)** | Lịch cập nhật tự động căn theo **mốc giờ chẵn** (chu kỳ 1, 3, 6, 24 giờ) kết hợp **Adaptive Backoff** tự giãn chu kỳ theo độ không hoạt động (6h / 24h / tự tắt sau 7 ngày). |
| **Trợ lý AI ERA** | Hỏi đáp tiếng Việt có căn cứ từ SQLite tài khoản (*DB-Only Grounding*), phân tích biểu đồ đang xem, tra cứu kho tri thức dự án và giới hạn tần suất theo cửa sổ trượt 1 giờ. |
| **Admin Portal (6 trang)** | **Tổng quan**, **Quản lý người dùng** (kèm xếp hạng dùng ERA), **Quản lý thu thập**, **Quản lý cập nhật**, **Quản lý thông báo**, **Cấu hình AI** (*ERA Training & Knowledge Studio*). |

Sáu biến khí tượng hiển thị trên giao diện gồm **nhiệt độ (2 m)**, **điểm sương (2 m)**, **tổng lượng mưa**, **tốc độ gió (10 m)**, **hướng gió (10 m)** và **bức xạ mặt trời** (hai thành phần gió `u`, `v` được xử lý nội bộ). Giao diện hiển thị theo giờ Việt Nam (**UTC+7**).

---

## 2. Kiến trúc & mã nguồn

```text
User App (:8501) & Admin Portal (:8502)  [Streamlit]
                  │ HTTP JSON + Bearer Token (SHA-256)
                  ▼
       FastAPI Backend (:8000)  +  Background Workers (Live Scheduler)
          ├── Open-Meteo / CDS API & AI Providers (ModelAPI, Gemini, OpenAI...)
          └── 3 lớp SQLite WAL:
                ├─ data/cache/auth.sqlite3               (Tài khoản, phiên, lịch Live, ERA Knowledge)
                ├─ data/cache/shared_open_meteo.sqlite3  (Bộ nhớ đệm Open-Meteo dùng chung)
                └─ data/users/<id>/cache/                (climate.sqlite3 & jobs.sqlite3 riêng từng tài khoản)
```

| Đường dẫn | Vai trò |
| --- | --- |
| [app.py](app.py), [admin_app.py](admin_app.py) | Điểm khởi chạy User App (`:8501`) và Admin Portal (`:8502`) |
| [frontend/](frontend/) | Giao diện User App, HTTP client, biểu đồ Plotly và khung chat ERA |
| [frontend/admin/](frontend/admin/) | 6 trang quản trị Admin Portal (`overview`, `users`, `collections`, `live_schedules`, `notifications_page`, `system`) |
| [backend/app/api/](backend/app/api/) | Tuyến REST API FastAPI, xác thực Argon2id & vé chuyển phiên quản trị 1 lần |
| [backend/app/domain/](backend/app/domain/) | Quy tắc khí tượng, biến công khai và chính sách Adaptive Backoff |
| [backend/app/services/](backend/app/services/) | Tác vụ thu thập nền, Live Scheduler và dịch vụ phân tích |
| [backend/app/providers/](backend/app/providers/) | Provider Open-Meteo (Shared Cache/Gap-Filling/Singleflight), ERA5 và mock |
| [backend/app/storage/](backend/app/storage/) | Kho lưu trữ SQLite 3 lớp và hợp nhất giao dịch từ vùng tạm |
| [backend/app/ai/](backend/app/ai/) | Bộ điều phối ERA, 6 công cụ DB-only, `analyze_chart` và `project_knowledge` |
| [tests/](tests/), [scripts/](scripts/) | Bộ kiểm thử tự động (704 ca pytest / 55 tệp) và công cụ kiểm tra kết nối |

---

## 3. Cài đặt & chạy ứng dụng

Yêu cầu **Git** và **Python 3.11+**. Mở PowerShell tại thư mục gốc dự án:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Sao chép `.env.example` thành `.env` và điền thông tin cấu hình cục bộ (tuyệt đối không commit tệp `.env` chứa khóa thật):

```powershell
Copy-Item .env.example .env
```

Khởi chạy đồng thời cả 3 dịch vụ:

```powershell
.\run_all.bat
```

*(Hoặc chạy chế độ giả lập ngoại tuyến: `.\run_all.bat mock`)*

| Dịch vụ | Địa chỉ |
| --- | --- |
| User App (Dashboard) | http://localhost:8501 |
| Admin Portal | http://localhost:8502 |
| Tài liệu API (OpenAPI) | http://localhost:8000/docs |
| Kiểm tra sức khỏe Backend | http://localhost:8000/health |

### Chạy từng dịch vụ riêng để gỡ lỗi

```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
.\.venv\Scripts\python.exe -m streamlit run app.py --server.port 8501
.\.venv\Scripts\python.exe -m streamlit run admin_app.py --server.port 8502
```

---

## 4. Hướng dẫn sử dụng & kiểm thử

### Luồng sử dụng cơ bản
1. **Đăng nhập & Thu thập:** Đăng ký/đăng nhập tại User App → vào **Thu thập**, chọn tọa độ/địa điểm và khoảng ngày → bấm **Bắt đầu thu thập**.
2. **Kho dữ liệu & Biểu đồ:** Mở **Kho dữ liệu** để xem độ phủ giờ, cảnh báo chất lượng, bật **Cập nhật tự động (Live)** hoặc xuất CSV/Excel → chuyển sang **Biểu đồ** để phân tích và so sánh.
3. **Trợ lý AI ERA:** Nhấn biểu tượng đám mây góc dưới phải để hỏi về kho dữ liệu, phân tích biểu đồ đang xem hoặc tra cứu kiến thức hệ thống.
4. **Admin Portal:** Đăng nhập bằng tài khoản quản trị để giám sát trạng thái dịch vụ, lọc người dùng, điều hành lịch Live, phát thông báo và tùy biến ERA Training / Knowledge Studio.

### Chạy bộ kiểm thử tự động

```powershell
$env:RUN_CDS_INTEGRATION = "0"
.\.venv\Scripts\python.exe -m pytest -q
```
