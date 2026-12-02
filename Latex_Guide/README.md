# Latex_Guide — Tài liệu Hướng dẫn User & Developer (Weather Hub)

Thư mục này chứa mã nguồn LaTeX (biên dịch bằng **XeLaTeX**) cho tài liệu hướng dẫn **User & Developer** của hệ thống **Weather Hub**, tổ chức theo đúng **2 chương lớn**:
- **CHƯƠNG 1. HƯỚNG DẪN SỬ DỤNG (USER GUIDE)**
- **CHƯƠNG 2. HƯỚNG DẪN PHÁT TRIỂN (DEVELOPER GUIDE)**

## Cấu trúc thư mục

```text
Latex_Guide/
├── main.tex                          # File điều phối chính (ghép bìa, mục lục, 2 chương)
├── main.pdf                          # Tài liệu PDF đầu ra (<= 20 trang, tính cả bìa)
├── preamble.tex                      # Khai báo các gói lệnh XeLaTeX
├── run.bat                           # Script biên dịch 2 lượt XeLaTeX và lưu log
├── config/
│   └── settings.tex                  # Màu sắc, font chữ, margin, danh sách không chấm đen, macro
├── chapters/
│   ├── 00_cover.tex                  # Trang bìa chuẩn SGU
│   ├── chapter1_user_guide.tex       # Chương 1: Hướng dẫn sử dụng (User & Admin + Xử lý sự cố)
│   └── chapter2_developer_guide.tex  # Chương 2: Hướng dẫn phát triển (Kiến trúc, Docker/PG, API, Test, Debug)
├── figures/
│   ├── sgu_logo.jpg                  # Logo Trường ĐH Sài Gòn
│   └── arch_overview.tex             # Sơ đồ TikZ kiến trúc 3 tiến trình & SQLite/PostgreSQL
├── tables/
│   ├── tab_user_variables.tex        # Bảng 6 chỉ số thời tiết
│   ├── tab_chart_types.tex           # Bảng 6 loại biểu đồ Plotly
│   ├── tab_env_vars.tex              # Bảng biến môi trường đã kiểm chứng từ mã nguồn
│   └── tab_api_summary.tex           # Bảng tóm tắt 8 nhóm REST API
└── logs/
    └── main.log                      # Log biên dịch XeLaTeX lần chạy gần nhất
```

## Yêu cầu và cách biên dịch

- **Công cụ:** MiKTeX hoặc TeX Live có `xelatex` trong `PATH`.
- **Font hệ thống (Windows):** `Times New Roman`, `Arial`, `Consolas`.
- **Biên dịch:** Mở terminal tại `Latex_Guide/` và chạy `run.bat`.
