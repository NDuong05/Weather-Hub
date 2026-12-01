# Báo cáo Seminar chuyên đề Weather Hub (`Latex_Report`)

Thư mục này chứa toàn bộ mã nguồn LaTeX, sơ đồ vector TikZ, bảng biểu, tài liệu phân tích mã nguồn và kết quả biên dịch `main.pdf` cho báo cáo Seminar chuyên đề **Weather Hub** của **Nhóm 11** (phân tích và xác minh trực tiếp từ mã nguồn tại commit `6606f29`, Giảng viên hướng dẫn: **GV: Phạm Thế Bảo**).

## 1. Cấu trúc thư mục
- `main.tex`, `main.pdf`, `run.bat`: File gốc điều phối báo cáo, bản PDF hoàn chỉnh và kịch bản biên dịch chuẩn Windows (XeLaTeX + BibTeX).
- `config/`: Gói lệnh (`packages.tex`), bảng màu (`colors.tex`), định dạng trình bày SGU (`formatting.tex` -- đánh số trang ở cuối trang, đồng nhất font Times New Roman), macro (`commands.tex`) và cấu hình trích dẫn IEEE (`bibliography.tex`).
- `frontmatter/`: Trang bìa chính (`cover.tex`), trang bìa phụ (`cover_secondary.tex`), lời cam đoan, lời cảm ơn, tóm tắt Seminar chuyên đề, mục tích hợp phân công công việc thành viên (`team_allocation.tex`), danh mục chữ viết tắt và Phần Mở đầu (`introduction.tex`).
- `chapters/chapter01/` – `chapters/chapter05/`: Nội dung 5 chương chính bám sát mã nguồn thực tế.
- `figures/`: 6 sơ đồ vector TikZ đã căn chỉnh chống chồng lấn (`use_case_diagram`, `system_architecture`, `database_erd`, `cache_singleflight_sequence`, `live_backoff_workflow`, `era_ai_sequence`).
- `tables/`: Các bảng đặc tả yêu cầu, biến khí tượng, ngăn xếp công nghệ, kiến trúc, schema 3 lớp SQLite, đánh giá Cache/Singleflight và ma trận 12 ca kiểm thử.
- `screenshots/`: Lưu trực tiếp 23 ảnh chụp thực tế phiên bản hiện hành (17 `.jpg` + 6 `.png`, dùng hậu tố `.1`, `.2`..`.6` cho các nhóm ảnh bổ trợ) cùng tệp theo dõi `screenshots/SCREENSHOT_NOTES.txt`.
- `logs/`: Lưu `main.log` và `main.blg` sau khi chạy `run.bat` để hỗ trợ kiểm tra/debug mà không làm rối thư mục gốc.
- `references/references.bib`: Danh mục tài liệu tham khảo chuẩn IEEE.
- `appendices/`: Phụ lục A (danh sách REST API) và Phụ lục B (hướng dẫn cài đặt & vận hành); toàn bộ 23 ảnh chụp thực tế đã được tích hợp trực tiếp vào Chương 4.
- `00_Analysis/`: 8 tài liệu phân tích và đối chiếu mã nguồn nội bộ (`PROJECT_CODE_MAP.md`, `ARCHITECTURE_ANALYSIS.md`, `DATABASE_ANALYSIS.md`, `API_ANALYSIS.md`, `FORMULA_ANALYSIS.md`, `TEST_ANALYSIS.md`, `REPORT_CONTENT_PLAN.md`, `REPORT_CODE_VERIFICATION.md`).

## 2. Danh sách thành viên Nhóm 11 đã cập nhật
1. **Nguyễn Dương** – MSSV: `3123560011`
2. **Hồ Quốc Đạt** – MSSV: `3123560016`
3. **Đỗ Hữu Lộc** – MSSV: `3123410201`
4. **Nguyễn Đức Minh** – MSSV: `3123410218`
5. **Nguyễn Tuấn Kiệt** – MSSV: `3123560044`
- **Giảng viên hướng dẫn:** GV: Phạm Thế Bảo

## 3. Các mục còn để mở cho nhóm xác nhận (đánh dấu màu cam trong PDF)
- **Lời cam đoan & Phân công công việc thành viên:** Ngày/tháng ký tên đại diện và nhiệm vụ cụ thể kèm tỷ lệ đóng góp (`%`) của từng thành viên.
- **Thực nghiệm & Ảnh chụp giao diện:** Đã nhúng trực tiếp 23 ảnh chụp thực tế phiên bản hiện hành trong `Latex_Report/screenshots/` (không chia thư mục con). Khung hình còn thiếu duy nhất (`era_ai_conversation.jpg`) sử dụng lệnh tự động nhận ảnh (`\screenshotfigure` dùng `\IfFileExists`): nhóm chỉ cần chụp bổ sung và lưu đúng tên vào `Latex_Report/screenshots/` theo hướng dẫn tại `screenshots/SCREENSHOT_NOTES.txt`, sau đó chạy lại `.\run.bat` để nhúng tự động vào `main.pdf`. Số liệu đo độ trễ bổ sung và kết quả chạy `scripts/compare_ai_models.py --live` (`Bảng 4.2`) cũng được đánh dấu sẵn để điền sau khi chạy thực tế.

## 4. Cách biên dịch lại báo cáo
Mở PowerShell hoặc Command Prompt tại `Latex_Report/` và chạy:
```bat
.\run.bat
```
