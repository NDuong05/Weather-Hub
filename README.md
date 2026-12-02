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

### Docker + PostgreSQL

Không đặt `DATABASE_URL` để tiếp tục dùng SQLite cục bộ. Khi có `DATABASE_URL`, các repository dùng PostgreSQL tập trung; dữ liệu từng tài khoản được giới hạn bằng row-level security và `user_id`.

Để chạy Docker, đặt `POSTGRES_PASSWORD` ngẫu nhiên, chỉ gồm chữ, số, dấu `-` hoặc `_` trong `.env`. Với hệ thống mới, đặt thêm `ADMIN_PASSWORD` (ít nhất 8 ký tự) để tạo tài khoản quản trị, rồi chạy:

```powershell
docker compose up --build -d
```

Compose chạy PostgreSQL 16, API, User App và Admin Portal tại các cổng trong bảng trên. Named volume `pgdata` lưu database, `artifacts` lưu file thu thập. Không dùng `docker compose down -v` nếu cần giữ dữ liệu.

**Chuyển dữ liệu SQLite có sẵn:** dừng API/worker cũ và sao lưu toàn bộ `data/` trước. Khởi động riêng PostgreSQL và chạy migrate **trước khi API tạo admin** để tránh xung đột ID/username. PostgreSQL mặc định chỉ truy cập nội bộ Docker, vì vậy chạy script trong container API với dữ liệu nguồn mount chỉ đọc:

```powershell
docker compose build
docker compose up -d postgres
docker compose run --rm --no-deps -v "${PWD}/data:/source:ro" api python -m scripts.migrate_sqlite_to_postgres --data-dir /source --dry-run
docker compose run --rm --no-deps -v "${PWD}/data:/source:ro" api python -m scripts.migrate_sqlite_to_postgres --data-dir /source
docker compose up -d
```

Migrate không sửa SQLite nguồn và không ghi đè bản ghi đích có nội dung khác. Mặc định chỉ chuyển database. Để chuyển cả file được tham chiếu bởi artifact/job và đổi đường dẫn artifact Windows sang Linux, thêm đủ ba tùy chọn sau vào **cả lệnh dry-run và lệnh migrate thật**, thay `C:\old-project\data` bằng đường dẫn tuyệt đối của thư mục data gốc đã ghi trong database:

```text
--original-data-root 'C:\old-project\data' --container-data-root /app/data --artifact-destination /app/data
```

Nguồn vẫn mount tại `/source:ro`; file được sao chép vào volume `artifacts` tại `/app/data`. Đường dẫn job tương đối được giữ nguyên. Chỉ các file được tham chiếu mới được sao chép, không phải toàn bộ thư mục data. File đích giống nguồn được giữ lại; file khác nội dung, file thiếu, đường dẫn vượt thư mục hoặc symlink bị phát hiện sẽ làm lệnh dừng. `--dry-run` kiểm tra nhưng không sao chép. Các file đã sao chép trước một lỗi sau đó **không rollback cùng database**; không xóa chúng tự động. Dừng các tiến trình ghi cả nguồn và đích trong lúc chuyển. Quan trắc trong database không cần mở lại artifact để xem bảng/biểu đồ.

`ADMIN_PASSWORD` (ít nhất 8 ký tự) chỉ dùng để tạo admin khi tài khoản chưa tồn tại. Mật khẩu được lưu dưới dạng băm trong database; đổi mật khẩu qua Admin Portal được giữ nguyên sau khi khởi động lại, không bị cấu hình này ghi đè.

Integration test PostgreSQL chỉ chạy khi đặt `TEST_POSTGRES_URL` trỏ tới **database test riêng**; fixture xóa schema `weatherhub` trước và sau khi chạy:

```powershell
$env:TEST_POSTGRES_URL = 'postgresql://USER:PASSWORD@HOST:PORT/TEST_DATABASE'
python -m pytest tests/test_postgres_storage.py -q
# Bộ test migrate cũng cần database test riêng và sẽ xóa schema weatherhub:
$env:TEST_MIGRATION_POSTGRES_URL = 'postgresql://USER:PASSWORD@HOST:PORT/MIGRATION_TEST_DATABASE'
python -m pytest tests/test_postgres_migration.py -q
```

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
