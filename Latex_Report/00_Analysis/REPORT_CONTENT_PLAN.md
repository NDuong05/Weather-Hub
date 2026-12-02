# KẾ HOẠCH NỘI DUNG VÀ ĐỐI CHIẾU TÀI LIỆU (`REPORT_CONTENT_PLAN`)

## 1. Đối chiếu cấu trúc đề cương, quy định ĐACN và mã nguồn thực tế
1. **Quy định hình thức (`HD trinh bay ĐACN .docx.pdf`):**
   - Khổ A4, lề trên 3 cm, dưới 3 cm, trái 3.5 cm, phải 2 cm; font Times New Roman cỡ 13–14 pt, giãn dòng 1.5, căn đều hai bên.
   - Đánh số trang giữa phía trên; trang bìa và trang bìa phụ không đánh số; phần đầu (Lời cam đoan → Danh mục hình) dùng số La Mã (`i, ii, ...`); từ Phần Mở đầu đến hết dùng số Ả Rập (`1, 2, ...`).
   - Đánh số mục tối đa 4 chữ số; bảng biểu ghi tiêu đề phía trên (`Bảng 3.1. ...`), hình vẽ ghi tên phía dưới (`Hình 3.1. ...`), công thức đánh số theo chương `(2.1)`, trích dẫn chuẩn IEEE (`[1]`).
2. **Đề cương nội dung (`Suon_Bao_Cao_Weather_Hub_N11 (1).docx`) & Tài liệu tham khảo hình thức (`ktpm.pdf`):**
   - Bố cục 5 chương: Chương 1 (Tổng quan & Phân tích yêu cầu), Chương 2 (Cơ sở lý thuyết & Nền tảng công nghệ), Chương 3 (Thiết kế kiến trúc & Giải pháp kỹ thuật), Chương 4 (Triển khai thực nghiệm & Kiểm thử), Chương 5 (Kết luận & Hướng phát triển), cùng Phần Mở đầu, mục Phân công công việc thành viên, Tài liệu tham khảo IEEE và Phụ lục A–B.
   - Tham khảo cách trình bày hộp mã nguồn, bảng biểu sạch (`booktabs`/`longtable`), sơ đồ TikZ và cách phân tích đánh đổi kỹ thuật từ `ktpm.pdf` (tuyệt đối không sao chép nội dung SwiftRide).

## 2. Những điểm khác biệt giữa tài liệu cũ (`report.tex` / `BAO_CAO_CHI_TIET_DO_AN.md`) và mã nguồn `6606f29`
- `BAO_CAO_CHI_TIET_DO_AN.md` thuộc nguyên mẫu cũ (`core/collector.py`, `weather.db`, Text-to-SQL), không còn tồn tại trong mã nguồn hiện hành -> **loại bỏ hoàn toàn khỏi nội dung kỹ thuật**.
- `Nguon_bao_cao_ERA5/report.tex` cũ dừng ở commit `6033802`:
  - Gọi trợ lý AI là `ARE` (mã nguồn `6606f29` đã thống nhất là `ERA`, các tệp test là `test_era_*.py`).
  - Chưa có `OpenMeteoProvider`, `SharedOpenMeteoCache`, `Singleflight`, hợp nhất bộ dữ liệu theo địa điểm (`collected_intervals`), lịch cập nhật Live & `adaptive_backoff`, Admin Portal 6 trang (`Admin AI Studio`, `Notification Center`), xuất Excel `.xlsx` và chế độ So sánh 2 bộ dữ liệu.
- **Nguyên tắc xử lý:** Báo cáo mới phản ánh 100% mã nguồn `6606f29`, đồng thời ghi chú rõ nguồn gốc của 7 ảnh chụp kế thừa và danh sách ảnh cần chụp bổ sung trong `SCREENSHOT_NOTES.txt`.
