# Weather Hub

Weather Hub là ứng dụng web thu thập, lưu trữ và phân tích dữ liệu khí tượng từ Open-Meteo và ERA5/ERA5-Land, có trợ lý AI ERA. Hướng dẫn dưới đây dành cho người dùng và giảng viên chạy **bản cài mới bằng Docker Compose và PostgreSQL**.

## Chức năng chính

- Thu thập dữ liệu theo địa điểm hoặc tọa độ, quản lý kho dữ liệu tách rõ **Dữ liệu vừa thu thập** & **Dữ liệu đã ghim** (không giới hạn ghim), kiểm tra độ phủ/chất lượng và xuất CSV/Excel. Open-Meteo có cache dùng chung và cơ chế bổ sung khoảng dữ liệu thiếu.
- Phân tích trực quan bằng Plotly: chuỗi thời gian, hoa gió, dị thường nhiệt độ, khí hậu tháng, bản đồ thời tiết và thống kê/xu hướng; bộ chọn biến khí hậu dạng chip có tìm kiếm nhanh.
- Cập nhật Live theo lịch (tối đa 5 bộ tự động gắn liền cơ chế ghim, có điều chỉnh chu kỳ theo mức độ hoạt động).
- Giao diện đồng bộ 2 chế độ **Sáng (xanh ngọc)** / **Tối (xanh dương)**, hệ thống Toast thông báo sự kiện toàn cục và Skeleton loading mượt cho cả User lẫn Admin.
- **Đăng nhập Google OAuth2/OIDC thật & Trang Thông tin cá nhân (`/profile`):** Đăng ký/đăng nhập lấy tên hiển thị từ Google, đặt/đổi mật khẩu, liên kết Google cho tài khoản đăng ký thường, đổi/gỡ tài khoản Google an toàn không mất dữ liệu và đăng xuất tất cả thiết bị khác.
- Admin Portal quản lý người dùng, thu thập, lịch cập nhật, thông báo, bộ nhớ đệm và **Quản lý Poster** (chọn ảnh riêng cho giao diện Sáng/Tối, xem trước 1:1 với Trang chủ và zoom/kéo căn chỉnh góc nhìn).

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

Không đưa `.env`, mật khẩu hoặc khóa thật vào Git hay chia sẻ công khai. Compose tự cung cấp `DATABASE_URL` cho API, trỏ tới dịch vụ PostgreSQL nội bộ; giá trị `DATABASE_URL` trong `.env` không thay thế giá trị Compose này. Runtime yêu cầu URL PostgreSQL hợp lệ và không fallback sang SQLite.

Khi xác thực bật, startup tạo admin nếu username chưa tồn tại; nếu đã tồn tại, mật khẩu băm trong database được giữ nguyên, **không reset theo `ADMIN_PASSWORD`**. Đổi mật khẩu qua Admin Portal được lưu trong database. Không đổi `ADMIN_USERNAME` tùy tiện trên database đang dùng: username mới có thể tạo thêm admin.

### 2. Khởi chạy

```powershell
docker compose up --build -d
docker compose ps
```

Compose khởi động PostgreSQL 16, đợi database sẵn sàng, rồi khởi động API, React User và React Admin. Lần đầu build/tải image có thể mất thời gian.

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

Mã lịch sử trong `Latex_Report/` giữ nguyên để phục vụ hồ sơ bàn giao; runtime hiện tại chỉ gồm React + FastAPI + PostgreSQL.


```text
Trình duyệt
  ├── User App :8501 ────┐
  └── Admin Portal :8502 ├── HTTP ── FastAPI :8000 ── PostgreSQL
                         │              ├── tác vụ nền / lịch Live
                         │              ├── Open-Meteo / CDS / nhà cung cấp AI
                         │              └── file thu thập: volume artifacts
```

Hai giao diện React dùng chung FastAPI; API dùng PostgreSQL. PostgreSQL lưu tài khoản, phiên, bộ sưu tập, lịch và cache dùng chung; dữ liệu theo tài khoản được giới hạn bằng `user_id` và row-level security. Các cổng trong sơ đồ là cổng mặc định trên host.

| Đường dẫn | Nội dung |
| --- | --- |
| `web/` | React + TypeScript User/Admin frontend |
| `backend/app/api/`, `backend/app/services/` | API, nghiệp vụ và tác vụ nền |
| `backend/app/providers/` | Nguồn Open-Meteo, ERA5 và mock |
| `backend/app/storage/` | Repository PostgreSQL, schema và adapter truy cập dữ liệu |
| `backend/app/core/`, `backend/app/domain/` | Cấu hình, context tenant, mô hình và quy tắc miền |
| `tests/`, `scripts/` | Kiểm thử và công cụ vận hành/chuyển dữ liệu |

## Đánh giá SOLID

Dự án đã hoàn tất tái cấu trúc và đạt đầy đủ **5/5 nguyên tắc SOLID** trên cả Backend (FastAPI + PostgreSQL) và Frontend (React + TypeScript). Chi tiết kiến trúc và bằng chứng nằm trong [`docs/SOLID_AUDIT.md`](docs/SOLID_AUDIT.md).

- **S:** Đã tách `backend/app/api/auth.py` thành 5 router theo domain (`auth`, `admin_common`, `admin_users`, `admin_system`, `admin_operations`), tách `storage/auth_repository.py` thành 4 repository chuyên biệt, và tách gọn các màn hình lớn ở `web/src/features/`.
- **O/L:** Provider thật (`OpenMeteo`, `ERA5`) và `Mock` dùng chung contract `ClimateDataProvider`; có thể mở rộng nguồn dữ liệu hoặc nhóm API admin mà không sửa lõi hiện có.
- **I/D:** Tầng `api/` và `main.py` chỉ làm việc qua public interface của tầng `services/`, không truy cập `._repository` trực tiếp.

## Frontend React

Mã React + TypeScript duy nhất nằm trong `web/`, dùng lại FastAPI và PostgreSQL. User App và Admin Portal dùng chung component/API client, chỉ khác surface và quyền truy cập.

### Cách chạy thống nhất

Chỉ dùng Docker cho backend và hai frontend. Không chạy backend trực tiếp bằng Python, không mở thêm Vite ở 5175/5176, không cần chạy `npm ci` trên Windows.

```powershell
docker compose up --build -d
```

- User App: http://localhost:8501
- Admin Portal: http://localhost:8502
- FastAPI trong Docker: http://localhost:8000/docs

Hai frontend cùng build từ `web/Dockerfile`, lấy mã nguồn trong `web/`. Cấu hình runtime phân biệt User/Admin; Nginx chuyển tiếp API tới dịch vụ `api:8000`. Hai phiên đăng nhập lưu riêng trong `sessionStorage`.

### Cập nhật sau khi sửa frontend

```powershell
docker compose up -d --build --no-deps app admin
```

Phải build lại hai dịch vụ này để các thay đổi trong `web/src/` xuất hiện ở **8501/8502**. Đây là bản build production, không có tự cập nhật mã nguồn như Vite. Lệnh build kiểm tra TypeScript nhưng không chạy test; không khởi động lại backend hoặc PostgreSQL.

Khi sửa backend:

```powershell
docker compose up -d --build --no-deps api
```

Giữ nguyên `.env`, `COMPOSE_PROJECT_NAME`, `COMPOSE_FILE` và cấu hình local (`docker-compose.local.yml`) của môi trường có dữ liệu. Không dùng `down -v`.

### Cấu hình Đăng nhập Google (Local & Chuyển lên Production bằng 1 bước)

Hệ thống dùng **Google OAuth2 / OIDC thật** cho cả môi trường Local lẫn Production, đi qua cùng origin Nginx (`/api/v1/auth/google/callback`) để cookie `HttpOnly` hoạt động ổn định và bảo mật:

1. **Tạo OAuth Client trên Google Cloud Console** (*APIs & Services → Credentials → Create OAuth client ID → Web application*):
   - Thêm Authorized JavaScript origins: `http://localhost:8501`
   - Thêm Authorized redirect URIs: `http://localhost:8501/api/v1/auth/google/callback`
2. **Điền vào `.env` ở máy Local:**
   ```env
   PUBLIC_APP_URL=http://localhost:8501
   GOOGLE_CLIENT_ID=<Client ID của bạn>
   GOOGLE_CLIENT_SECRET=<Client Secret của bạn>
   GOOGLE_REDIRECT_URI=
   ```
   Sau đó chạy `docker compose up -d --build --no-deps api app`.
3. **Khi deploy lên Internet chính thức (chuyển bằng ĐÚNG 1 bước):**
   - Dùng script tự động cập nhật `.env` và kiểm tra Docker Compose:
     ```powershell
     # Windows (Local -> Production)
     .\scripts\switch_env.ps1 -Mode prod -Domain https://tenmien-cua-ban.com -Apply
     # Quay lại Local khi cần
     .\scripts\switch_env.ps1 -Mode local -Apply
     ```
     *(Trên server Linux/macOS dùng `./scripts/switch_env.sh prod https://tenmien-cua-ban.com --apply`)*
   - Hoặc sửa thủ công **1 dòng** trong `.env`: `PUBLIC_APP_URL=https://tenmien-cua-ban.com` (backend tự suy ra `https://tenmien-cua-ban.com/api/v1/auth/google/callback` và tự bật cờ cookie `Secure`).
   - Dán đúng dòng Authorized redirect URI mà script in ra vào Google Cloud Console. Không cần sửa bất kỳ dòng code nào.

Không đưa bí mật vào biến `VITE_*` hoặc `web/public/config.js` vì frontend là nội dung công khai.

## Kiểm thử

Các lệnh sau chạy trên máy phát triển (không cần khởi động API/PostgreSQL cho bộ test offline); chi tiết đầy đủ xem tại [`tests/README.md`](tests/README.md).

### Backend (`pytest` — 82 test offline)

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pytest -q
```

### Frontend (`web/` — TypeScript + Vite build + 24 unit test)

```powershell
npm --prefix web run typecheck
npm --prefix web run build
npm --prefix web test
```

Không đặt URL hoặc mật khẩu database thật vào README, test hay Git.
