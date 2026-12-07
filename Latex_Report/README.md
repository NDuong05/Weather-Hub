# Báo cáo Seminar chuyên đề Weather Hub (`Latex_Report`)

Thư mục chứa mã nguồn LaTeX biên soạn báo cáo Seminar chuyên đề theo quy chuẩn trình bày Trường Đại học Sài Gòn (A4, font Times New Roman / Arial / Consolas, biên dịch bằng XeLaTeX + BibTeX).

## Cấu trúc thư mục
- `main.tex` — Tệp gốc điều phối toàn bộ báo cáo.
- `config/` — Cấu hình gói lệnh (`packages.tex`), bảng màu học thuật (`colors.tex`), định dạng SGU (`formatting.tex`), lệnh tiện ích (`commands.tex`) và trích dẫn IEEE (`bibliography.tex`).
- `frontmatter/` — Trang bìa (`cover.tex`), lời cam đoan, lời cảm ơn, tóm tắt, phân công thành viên, danh mục viết tắt và phần Mở đầu.
- `chapters/chapter01..05/` — 5 chương nội dung chính đồng bộ 100% với kiến trúc React 19 + Nginx + FastAPI (SOLID) + PostgreSQL 16 (RLS) + 18 biến Open-Meteo + Google OAuth2/OIDC + Thông báo riêng/tự động + Cổng Quản trị 7 trang.
- `figures/` — 6 sơ đồ TikZ (Use Case, Kiến trúc 4 dịch vụ Docker, ERD 3 vùng PostgreSQL 16, Shared Cache/Singleflight, Live Refresh Adaptive Backoff, Google OAuth2/OIDC).
- `tables/` — 9 bảng biểu (yêu cầu, công nghệ, đủ 18 biến Open-Meteo, kiến trúc, CSDL, số liệu benchmark thực nghiệm 18 biến, ma trận kiểm thử 111 ca).
- `screenshots/` — Bộ 20 ảnh chụp thực tế giao diện React 19 (`:8501`, `:8502`) và Swagger OpenAPI (`:8000/docs`).
- `references/references.bib` — 10 tài liệu tham khảo chuẩn IEEE.
- `appendices/` — Phụ lục A (Danh mục REST API 17 mô-đun) và Phụ lục B (Triển khai Docker, `switch_env` và kiểm thử).

## Biên dịch PDF
```powershell
cmd /c "Latex_Report\run.bat"
```
Tệp kết quả được xuất tại `Latex_Report/main.pdf`, nhật ký biên dịch lưu trong `Latex_Report/logs/`.
