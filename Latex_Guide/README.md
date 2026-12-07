# Latex_Guide — Tài liệu Hướng dẫn User & Developer (Weather Hub)

Thư mục này chứa mã nguồn LaTeX (biên dịch bằng **XeLaTeX**) cho tài liệu hướng dẫn **User & Developer** của hệ thống **Weather Hub** (React 19 + FastAPI + PostgreSQL 16), tổ chức theo đúng **2 chương lớn**:
- **CHƯƠNG 1. HƯỚNG DẪN SỬ DỤNG (USER GUIDE)**
- **CHƯƠNG 2. HƯỚNG DẪN PHÁT TRIỂN (DEVELOPER GUIDE)**

## Cấu trúc thư mục

```text
Latex_Guide/
├── main.tex                          # File điều phối chính (ghép bìa, mục lục, 2 chương)
├── main.pdf                          # Tài liệu PDF đầu ra (biên dịch bằng XeLaTeX)
├── preamble.tex                      # Khai báo các gói lệnh XeLaTeX
├── run.bat                           # Script biên dịch 2 lượt XeLaTeX và lưu log
├── config/
│   └── settings.tex                  # Màu sắc, font chữ, margin, danh sách không chấm đen, macro
├── chapters/
│   ├── 00_cover.tex                  # Trang bìa chuẩn SGU
│   ├── chapter1_user_guide.tex       # Chương 1: Hướng dẫn sử dụng (User, Google/Profile, 7 trang Admin, Xử lý sự cố)
│   └── chapter2_developer_guide.tex  # Chương 2: Hướng dẫn phát triển (Kiến trúc 4 dịch vụ, SOLID, OAuth, Notifications, Test)
├── figures/
│   ├── sgu_logo.jpg                  # Logo Trường ĐH Sài Gòn
│   └── arch_overview.tex             # Sơ đồ TikZ kiến trúc 4 dịch vụ Docker (React/Nginx + FastAPI + PostgreSQL 16)
├── tables/
│   ├── tab_user_variables.tex        # Bảng 18 biến khí hậu theo giờ từ Open-Meteo
│   ├── tab_chart_types.tex           # Bảng Chuỗi thời gian, Thống kê và 6 loại biểu đồ phân tích Plotly
│   ├── tab_env_vars.tex              # Bảng biến môi trường (Docker, PostgreSQL, Google OAuth, PUBLIC_APP_URL)
│   └── tab_api_summary.tex           # Bảng tóm tắt các nhóm REST API hiện hành (17 module)
└── logs/
    └── main.log                      # Log biên dịch XeLaTeX lần chạy gần nhất
```

## Yêu cầu và cách biên dịch

- **Công cụ:** MiKTeX hoặc TeX Live có `xelatex` trong `PATH`.
- **Font hệ thống (Windows):** `Times New Roman`, `Arial`, `Consolas`.
- **Biên dịch:** Mở terminal tại `Latex_Guide/` và chạy `run.bat`.
