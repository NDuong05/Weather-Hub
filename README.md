# Weather Hub

Weather Hub là ứng dụng web thu thập, lưu trữ và phân tích dữ liệu khí tượng từ Open-Meteo và ERA5/ERA5-Land, có trợ lý AI ERA. Hướng dẫn dưới đây dành cho người dùng và giảng viên chạy **bản cài mới bằng Docker Compose và PostgreSQL**.

## Chức năng chính

- Thu thập dữ liệu theo địa điểm hoặc vùng, quản lý bộ sưu tập, độ phủ và cảnh báo chất lượng; xuất CSV/Excel. Open-Meteo có cache dùng chung và cơ chế bổ sung khoảng dữ liệu thiếu.
- Phân tích trực quan bằng Plotly: chuỗi thời gian, hoa gió, dị thường nhiệt độ, khí hậu tháng, bản đồ thời tiết và thống kê/xu hướng; hỗ trợ so sánh chuỗi.
- Cập nhật Live theo lịch, có điều chỉnh chu kỳ theo mức độ hoạt động.
- Trợ lý ERA hỏi đáp dựa trên dữ liệu tài khoản, hỗ trợ phân tích biểu đồ và tra cứu kiến thức dự án; tính năng AI cần cấu hình nhà cung cấp phù hợp.
- Admin Portal quản lý người dùng, thu thập, lịch cập nhật, thông báo và cấu hình AI.

Các biến giao diện gồm nhiệt độ và điểm sương ở 2 m, lượng mưa, tốc độ và hướng gió ở 10 m, bức xạ mặt trời. Thời gian trên giao diện dùng UTC+7.

## Yêu cầu

- Docker Engine hoặc Docker Desktop đang chạy, có Docker Compose plugin (`docker compose`). Dùng Compose phiên bản hỗ trợ `env_file.required` (Compose 2.24 trở lên).
- Git để tải mã nguồn hoặc một bản sao thư mục dự án. Mở terminal tại thư mục chứa `docker-compose.yml`.
- Các cổng mặc định 8000, 8501 và 8502 còn trống; đủ dung lượng để tải image, build và lưu dữ liệu.
- Kết nối mạng để tải image và dependencies khi build. Thu thập dữ liệu thật và gọi AI còn cần kết nối tới nhà cung cấp tương ứng; ERA5 cần thông tin CDS hợp lệ.

Không cần cài Python trên máy để chạy ứng dụng bằng Compose. Các lệnh dưới đây dùng PowerShell; trên Linux/macOS, tạo cấu hình bằng `[ -f .env ] || cp .env.example .env` để không ghi đè file đã có.

## Cài đặt mới và khởi chạy

### 1. Tạo cấu hình

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

Lệnh trên chỉ tạo file khi chưa có `.env`, tránh ghi đè cấu hình và khóa đang dùng. Trên Linux/macOS, chỉ sao chép nếu `.env` chưa tồn tại. Nếu đã có dữ liệu, đọc mục **Dữ liệu và môi trường đã có sẵn** trước khi khởi chạy.

Mở `.env` bằng trình soạn thảo và điền các giá trị còn trống:

| Biến | Ý nghĩa |
| --- | --- |
| `POSTGRES_PASSWORD` | Bắt buộc cho Compose. Tạo mật khẩu ngẫu nhiên riêng, chỉ gồm chữ, số, dấu `-` hoặc `_` để an toàn trong URL kết nối. Không để trống. |
| `ADMIN_PASSWORD` | Đặt mật khẩu riêng từ 8 đến 128 ký tự để bootstrap tài khoản quản trị lần đầu. Giá trị cấu hình này vẫn phải hợp lệ khi tài khoản đã tồn tại; không đặt mật khẩu ngắn vào `.env`. |
| `ADMIN_USERNAME` | Tên admin bootstrap; mặc định `admin`. |
| `CLIMATE_PROVIDER` | Mặc định `open_meteo`; có thể dùng `mock` để thử dữ liệu giả lập. Mock không thay thế PostgreSQL. |
| `CDS_URL`, `CDS_API_KEY` | Cấu hình cho nguồn ERA5 khi sử dụng CDS. |
| `AI_BASE_URL`, `AI_MODEL`, `AI_API_KEY` | Tùy chọn theo nhà cung cấp AI; không cần để khởi động các dịch vụ cơ bản. |

Không đưa `.env`, mật khẩu hoặc khóa thật vào Git hay chia sẻ công khai. Compose tự cung cấp `DATABASE_URL` cho API, trỏ tới dịch vụ PostgreSQL nội bộ; giá trị `DATABASE_URL` trong `.env` không thay thế giá trị Compose này. Runtime yêu cầu URL PostgreSQL hợp lệ và không fallback sang SQLite.

Khi xác thực bật, startup tạo admin nếu username chưa tồn tại; nếu đã tồn tại, mật khẩu băm trong database được giữ nguyên, **không reset theo `ADMIN_PASSWORD`**. Đổi mật khẩu qua Admin Portal được lưu trong database. Không đổi `ADMIN_USERNAME` tùy tiện trên database đang dùng: username mới có thể tạo thêm admin.

### 2. Khởi chạy

```powershell
docker compose up --build -d
docker compose ps
```

Compose khởi động PostgreSQL 16, đợi database sẵn sàng, rồi khởi động API và hai giao diện. Lần đầu build/tải image có thể mất thời gian.

Địa chỉ mặc định cho cả bản cài mới và cấu hình máy hiện tại:

| Dịch vụ | Địa chỉ trên máy chạy Docker |
| --- | --- |
| User App | http://localhost:8501 |
| Admin Portal | http://localhost:8502 |
| Tài liệu API | http://localhost:8000/docs |
| Kiểm tra API | http://localhost:8000/health |

Các cổng này chỉ bind vào `127.0.0.1`; PostgreSQL không được publish ra host trong Compose cơ sở. Có thể đặt `APP_PORT`, `ADMIN_PORT`, `API_PORT` trong `.env` để đổi cổng host; khi đổi cổng giao diện, đồng thời đặt `MAIN_APP_URL` và/hoặc `ADMIN_BASE_URL` tương ứng để liên kết giữa hai giao diện đúng địa chỉ trình duyệt.

### 3. Xem log và dừng

```powershell
docker compose logs -f
docker compose logs -f api
docker compose stop
```

Nhấn `Ctrl+C` để thoát chế độ xem log. `docker compose stop` dừng container; chạy lại bằng `docker compose up -d`. Có thể dùng `docker compose down` để gỡ container và mạng mà vẫn giữ named volume mặc định. **Không dùng `docker compose down -v` khi cần giữ dữ liệu**: tùy chọn này xóa volume của Compose.

## Dữ liệu và môi trường đã có sẵn

Compose cơ sở khai báo named volume `pgdata` cho dữ liệu PostgreSQL và `artifacts` cho file thu thập tại `/app/data`. Dữ liệu tồn tại qua việc dừng hoặc tạo lại container, nhưng không thay thế việc sao lưu. Thay `POSTGRES_PASSWORD` trong `.env` không tự đổi mật khẩu của database đã được khởi tạo; thông tin kết nối phải khớp database hiện có.

Hướng dẫn cài mới ở trên dùng database và volume do **Compose project hiện tại** quản lý; không mặc định kết nối tới dữ liệu đã migrate trong một project, database hoặc volume khác. Với môi trường đã có dữ liệu, xác định và sao lưu database, artifacts và cấu hình triển khai hiện hành trước khi thay đổi; tiếp tục dùng đúng cấu hình kết nối và volume của môi trường đó. Không chạy cài mới rồi kết luận dữ liệu cũ đã mất hoặc đã được chuyển sang volume mới.

### Cấu hình triển khai riêng trên máy hiện tại

Nếu `.env` có `COMPOSE_PROJECT_NAME`, `COMPOSE_FILE` và `COMPOSE_PATH_SEPARATOR`, Compose sẽ chọn project và các file triển khai đã chỉ định thay vì chỉ dùng cấu hình cơ sở. File `docker-compose.local.yml` là cấu hình riêng cho máy có dữ liệu cũ, được bỏ qua bởi Git; giữ file này cùng `.env` khi sao lưu cấu hình. File local này không cần cho bản cài mới từ `.env.example`.

Với môi trường đã cấu hình như trên, vẫn dùng `docker compose up --build -d` và `docker compose ps`. Các cổng thực tế lấy từ `.env`, không nhất thiết là các cổng mặc định trong bảng. Không xóa các biến chọn project/file hoặc file local khi chưa xác định lại database và volume đang dùng.

Biến `$env:...` đã đặt trong PowerShell được ưu tiên hơn `.env`. Nếu đã thử cấu hình khác trong terminal cũ, mở terminal mới trước khi chạy. Kiểm tra cấu hình mà không in mật khẩu bằng `docker compose config --quiet`, rồi kiểm tra dịch vụ bằng `docker compose ps`.

Công cụ `scripts/migrate_sqlite_to_postgres.py` vẫn tồn tại cho trường hợp chuyển dữ liệu SQLite lịch sử, không phải đường chạy runtime thông thường. Chỉ xử lý ngoại lệ này ngoại tuyến: dừng các tiến trình ghi nguồn và đích, sao lưu trước, kiểm tra hướng dẫn/tùy chọn của công cụ và chạy thử `--dry-run` trước khi chuyển thật. Cần xem xét cả artifact và đường dẫn cũ; không xóa nguồn hoặc volume. Các nhánh tương thích SQLite và công cụ lịch sử vẫn còn trong mã nguồn; đuôi `.sqlite3` ở một số đường dẫn cache còn được dùng làm định danh tương thích để suy ra tenant, không biểu thị database runtime.

## Sử dụng cơ bản

1. Mở User App, đăng ký/đăng nhập, chọn địa điểm và khoảng thời gian tại mục thu thập.
2. Mở kho dữ liệu để xem bộ sưu tập, độ phủ và chất lượng; xuất dữ liệu hoặc bật Live nếu phù hợp.
3. Dùng mục biểu đồ để phân tích, so sánh; dùng ERA khi đã cấu hình AI.
4. Đăng nhập Admin Portal bằng tài khoản quản trị đã bootstrap để quản lý hệ thống.

## Kiến trúc và mã nguồn

```text
Trình duyệt
  ├── User App :8501 ────┐
  └── Admin Portal :8502 ├── HTTP ── FastAPI :8000 ── PostgreSQL
                         │              ├── tác vụ nền / lịch Live
                         │              ├── Open-Meteo / CDS / nhà cung cấp AI
                         │              └── file thu thập: volume artifacts
```

Hai giao diện dùng Streamlit; API dùng FastAPI. PostgreSQL lưu tài khoản, phiên, bộ sưu tập, lịch và cache dùng chung; dữ liệu theo tài khoản được giới hạn bằng `user_id` và row-level security. Các cổng trong sơ đồ là cổng mặc định trên host.

| Đường dẫn | Nội dung |
| --- | --- |
| `app.py`, `admin_app.py`, `frontend/` | Giao diện người dùng và quản trị |
| `backend/app/api/`, `backend/app/services/` | API, nghiệp vụ và tác vụ nền |
| `backend/app/providers/` | Nguồn Open-Meteo, ERA5 và mock |
| `backend/app/storage/` | Lưu trữ và tương thích dữ liệu |
| `backend/app/ai/` | Điều phối trợ lý ERA và công cụ |
| `tests/`, `scripts/` | Kiểm thử và công cụ vận hành/chuyển dữ liệu |

## Kiểm thử

Các lệnh sau chạy trên máy chủ, không chạy qua Compose; cần Python 3.11+ và dependencies trong `requirements.txt`. Ví dụ PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:RUN_CDS_INTEGRATION = '0'
.\.venv\Scripts\python.exe -m pytest -q
```

Test CDS trực tiếp chỉ được bật với `RUN_CDS_INTEGRATION=1` và cần cấu hình/kết nối ngoài. Các test tích hợp PostgreSQL được chọn riêng qua biến môi trường bên dưới; nếu không đặt, các fixture tương ứng sẽ bỏ qua. Một số test cũ có thể vẫn giả định nhánh lưu trữ lịch sử, nên không coi việc chạy toàn bộ suite là bằng chứng tất cả test tương thích runtime PostgreSQL mới.

**Cảnh báo:** fixture của hai nhóm tích hợp dưới đây xóa schema `weatherhub` trước và sau test. Chỉ dùng các database test riêng có thể xóa, tuyệt đối không trỏ tới database ứng dụng hoặc database đã migrate.

```powershell
$env:TEST_POSTGRES_URL = 'postgresql://USER:PASSWORD@HOST:PORT/TEST_DATABASE'
.\.venv\Scripts\python.exe -m pytest tests/test_postgres_storage.py -q

$env:TEST_MIGRATION_POSTGRES_URL = 'postgresql://USER:PASSWORD@HOST:PORT/MIGRATION_TEST_DATABASE'
.\.venv\Scripts\python.exe -m pytest tests/test_postgres_migration.py -q
```

Thay các giá trị mẫu bằng thông tin database test riêng; không lưu thông tin thật vào README hoặc Git.
