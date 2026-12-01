# PHÂN TÍCH KIỂM THỬ VÀ KỊCH BẢN THỰC NGHIỆM (`TEST_ANALYSIS`)

## 1. Thống kê mã nguồn kiểm thử (`tests/`)
Kiểm tra tĩnh trực tiếp trên thư mục `tests/` tại commit `6606f29`:
- Tổng số tệp kiểm thử: **56 tệp `test_*.py`** (+ `conftest.py`; lưu ý `test_dashboard_live.py` là module hàm phụ trợ Plotly, có 0 hàm `test_*`).
- Tổng số hàm kiểm thử tĩnh (`def test_*`): **507 hàm** (chưa tính nhân bản qua `@pytest.mark.parametrize`; tổng số ca pytest thu thập thực tế cao hơn — theo `README.md` và đề cương tại commit `c455256`, `pytest` ghi nhận **704 ca**, gồm **703 đạt** và **1 ca tích hợp CDS bỏ qua**).

| Nhóm kiểm thử | Số tệp | Số hàm `def test_*` | Tệp tiêu biểu |
|---|---|---|---|
| Xác thực & Quản trị (Auth / Admin) | 3 | 53 | `test_auth_api.py`, `test_admin_backend_api.py`, `test_admin_site.py` |
| Shared Cache & Singleflight | 2 | 17 | `test_open_meteo_shared_cache.py`, `test_missing_ranges.py` |
| Cập nhật tự động & Đồng bộ | 3 | 39 | `test_collection_live_refresh.py`, `test_live_updates.py`, `test_synchronization.py` |
| Trợ lý AI ERA | 10 | 104 | `test_ai_agent.py`, `test_ai_db_tools.py`, `test_chart_analysis.py`, `test_chat_actions.py`, `test_era_conversation.py` |
| Dữ liệu khí tượng, Tổng hợp & Phân tích | 14 | 113 | `test_aggregation.py`, `test_climate_analysis_service.py`, `test_weather_variables.py`, `test_era5_provider.py`, `test_stored_queries.py` |
| Lưu trữ, Bộ dữ liệu, Tác vụ & Xuất Excel | 12 | 91 | `test_collection_snapshots.py`, `test_collection_quality.py`, `test_job_cancellation.py`, `test_excel_export.py`, `test_phase4_reliability.py` |
| Giao diện Frontend / AppTest / Schema | 11 | 89 | `test_phase3_workflow.py`, `test_frontend_api_client.py`, `test_comparison_view.py`, `test_frontend_auth.py` |
| Tích hợp ngoài (CDS Live) | 1 | 1 | `tests/integration/test_era5_live.py` |

## 2. Phân tách bằng chứng thực nghiệm và các phần chưa chạy cục bộ
- **Số liệu ghi nhận từ đề cương / `README.md` (chưa tái chạy cục bộ do môi trường hiện tại không có `.venv`):**
  - Mốc kiểm thử tự động `c455256`: **704 ca pytest (703 đạt, 1 ca tích hợp CDS bỏ qua)**.
  - Thử nghiệm cache 30 ngày / HTTP giả lập 100 ms (5 lần lặp): cache đủ giảm 1 xuống 0 lượt HTTP, trung vị thời gian giảm từ **148,664 ms xuống 19,354 ms**; cache có 24 ngày chỉ tải bù **6 ngày**; 5 yêu cầu giống nhau đồng thời giảm **5 xuống 1 lượt HTTP** nhờ Singleflight.
  - Mô phỏng lịch cập nhật: bộ đã đủ dữ liệu ghi nhận **9 lần kiểm tra, 0 lượt HTTP**.
- **Các kịch bản có sẵn trong `scripts/` nhưng chưa có đầu ra lưu trong repo (`output/` không tồn tại):**
  - `scripts/compare_ai_models.py` (8 tình huống đánh giá LLM có giới hạn 100k token): `inventory`, `statistics`, `missing_parameters`, `no_data`, `quality_warning`, `coverage`, `guide`, `injection`. Trong báo cáo cần trình bày rõ cấu trúc 8 tình huống, tiêu chí chấm tất định `score()`, và đánh dấu `[Cần bổ sung từ output/report.json]` cho các ô số liệu đo trực tuyến chưa chạy.
  - `scripts/baseline_offline.py`, `scripts/browser_review.py`, `scripts/review_ai_chat.py`, `scripts/review_era_dialogue.py`, `scripts/check_era_conversation.py`, `scripts/check_era_actions.py`.
