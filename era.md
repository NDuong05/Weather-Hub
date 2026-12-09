# ERA v2 — Kế hoạch xây dựng lại Trợ lý AI Khí tượng tự huấn luyện cho Weather-Hub

> **Mục tiêu:** Xây dựng lại trợ lý **ERA** trên kiến trúc **React 19 + FastAPI + PostgreSQL** hiện tại theo mô hình **Hybrid AI 2 tầng tự huấn luyện (Self-Trained ML + QLoRA LLM cục bộ)** — chạy **100% offline/miễn phí** trên máy hiện có (không phụ thuộc khóa API ngoài), chuyên sâu về **phân tích & đánh giá biểu đồ khí tượng**, **phát hiện bất thường**, **dự báo tham chiếu 24h**, và **hỗ trợ chức năng cơ bản của Weather-Hub**.

---

## 1. Hiện trạng đối chiếu thực tế (DB, Môi trường & Repo)

### 1.1. Dữ liệu thực tế trong PostgreSQL (`weatherhub_sqlite_20261202`)
Sau đợt cào bổ sung 8 trạm đủ 4 mùa bằng tài khoản `nduong2` (`user_id = 2`):
- **Toàn hệ thống (`weatherhub.collection_observations`):** **`1.596.738` bản ghi theo giờ** trên **`57` bộ dữ liệu**, **`20` biến khí tượng**, trải dài **`31/12/2024 → 07/12/2026`**.
- **Tập vàng 8 trạm 4 mùa của `nduong2` (`1.400.480` dòng, phủ 100.0% liên tục 365 ngày — mỗi trạm đúng `175.060` dòng = `8.753 giờ × 20 biến`, `07/12/2025 17:00 UTC → 07/12/2026 09:00 UTC`):**
  1. **Hà Nội, Việt Nam** (Đồng bằng Bắc Bộ — 4 mùa, rét đậm & nắng nóng)
  2. **Sa Pa, Lào Cai, Việt Nam** (Núi cao phía Bắc — lạnh sâu, sương mù, biên độ lớn)
  3. **Huế, Thừa Thiên Huế, Việt Nam** (Bắc Trung Bộ — mưa cực lớn thu–đông, gió Lào)
  4. **Đà Nẵng, Việt Nam** (Duyên hải miền Trung — mưa lớn, gió biển)
  5. **Đà Lạt, Lâm Đồng, Việt Nam** (Tây Nguyên cao nguyên mát — biên độ ngày–đêm rõ)
  6. **Nha Trang, Khánh Hòa, Việt Nam** (Nam Trung Bộ khô nắng — bức xạ cao)
  7. **TP. Hồ Chí Minh, Việt Nam** (Đông Nam Bộ — 2 mùa mưa/khô rõ, mưa chiều đột ngột)
  8. **Cần Thơ, Việt Nam** (Đồng bằng sông Cửu Long — độ ẩm cao, nhiệt ổn định)
- **Phân bố số lượng bản ghi theo biến (đã đồng đều và rất dày):**
  | Biến lưu trữ (`variable`) | Đơn vị lưu | Đơn vị hiển thị | Tổng dòng toàn DB |
  | :--- | :---: | :---: | ---: |
  | `2m_temperature` | `K` | `°C` (`- 273.15`) | `94.566` |
  | `total_precipitation` | `mm` | `mm` | `93.702` |
  | `2m_dewpoint_temperature` | `K` | `°C` (`- 273.15`) | `93.380` |
  | `surface_solar_radiation_downwards` | `MJ/m²` | `MJ/m²` | `93.308` |
  | `10m_u_component_of_wind` / `10m_v_component_of_wind` | `m/s` | `m/s` | `93.296` × 2 |
  | `wind_speed` / `wind_direction` | `m/s` / `°` | `m/s` / `°` | `82.109` × 2 |
  | `relative_humidity_2m`, `pressure_msl`, `cloud_cover*`, `wind_gusts_10m`, `showers`, `visibility`, `snow_depth`, `wind_*_80m` | chuẩn Open-Meteo | giữ nguyên | `72.581` / biến |

> **Kết luận dữ liệu:** Không cần cào thêm từ API ngoài nữa — tập 8 trạm 365 ngày (`1,4 triệu` bản ghi, 0% thiếu) đã đủ cân bằng 4 mùa × 7 vùng khí hậu để train Tầng 1 và sinh bộ `2.400` mẫu Tầng 2 ngay lập tức.

### 1.2. Bảng CSDL ERA đã có sẵn & Quyền truy cập
Kiểm tra trực tiếp `backend/app/storage/postgres_schema.sql`:
- `weatherhub.era_knowledge_cards (id TEXT PK, title TEXT, keywords TEXT, summary TEXT, is_active BIGINT DEFAULT 1, is_builtin BIGINT DEFAULT 0, updated_at BIGINT)` — hiện có `0` dòng (cần seed tự động ~10 thẻ builtin trong `EraRepository`).
- `weatherhub.era_usage_logs (id BIGINT IDENTITY PK, user_id BIGINT, username TEXT, latency_ms BIGINT DEFAULT 0, ok BIGINT DEFAULT 1, error TEXT, created_at BIGINT)` — đã có sẵn 2 index `ix_era_usage_logs_created_at` và `ix_era_usage_logs_user_created_at`.
- **Quyền & RLS:** Cả 2 bảng đều là bảng dùng chung toàn hệ thống (không bật tenant RLS) và đã được `GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA weatherhub TO weatherhub_runtime;` — **không cần viết migration SQL mới cho Chặng 0–2**.

### 1.3. Đối chiếu hạ tầng máy cục bộ & Docker (các điểm kỹ thuật bắt buộc lưu ý)
- **Phần cứng:** Intel Core `i7-12700H` · `RTX 3050 Ti 4 GB VRAM` · `16 GB RAM` (`~14 GB` đang dùng khi chạy Docker + Chrome) · trống `~68 GB SSD`.
- **Python trên máy Windows hiện tại:**
  - Đã có sẵn: `pandas 3.1.2`, `numpy 2.5.5`, `scipy 1.18.1`, `pyarrow 26.0.1`, `psycopg 3.3.9`, `httpx 0.29.0`.
  - **Cần cài thêm đúng 3 gói nhẹ:** `pip install scikit-learn lightgbm joblib`.
- **Cảnh báo `Dockerfile` (`python:3.12-slim`):**
  - `lightgbm` trên Linux slim **bắt buộc cần thư viện hệ thống `libgomp1`** — nếu thiếu sẽ lỗi `OSError: libgomp.so.1` khi `api` container khởi động.
  - Phải cập nhật `Dockerfile`: cài `libgomp1` qua `apt-get` + cài `requirements-ml.txt` (`scikit-learn`, `lightgbm`, `joblib`). Tuyệt đối **không** cài `torch`/`transformers`/`unsloth` vào Docker `api`.
- **Cảnh báo kết nối PostgreSQL từ Windows Host:**
  - `docker-compose.yml` **không mở cổng `5432`** ra Windows host và DB đang chạy thực tế là `weatherhub_sqlite_20261202` (theo `DATABASE_URL` trong `.env`).
  - Vì vậy `ml/data_loader.py` phải hỗ trợ **2 chế độ**: đọc trực tiếp `DATABASE_URL` (khi chạy trong container) **và** chế độ `--via-docker` xuất CSV stream từ `docker compose exec -T postgres psql -U weatherhub -d weatherhub_sqlite_20261202 -c "COPY (...) TO STDOUT WITH CSV HEADER"` sang `ml/data/hourly_clean.parquet`.
- **Trạng thái Ollama:** Chưa cài trên Windows. Ở **Chặng 0–2 chưa cần cài Ollama** (ERA chạy ngay ở chế độ **ML Core Fallback**). Tới **Chặng 4** cài 1 lệnh (`winget install Ollama.Ollama`), thêm `extra_hosts: ["host.docker.internal:host-gateway"]` và `OLLAMA_BASE_URL` vào `docker-compose.yml` + `backend/app/core/config.py`.
- **Cập nhật `.gitignore` (làm ngay ở Chặng 0):** Thêm `ml/data/`, `ml/datasets/`, `*.parquet`, `*.gguf` để không bao giờ commit nhầm tập dữ liệu lớn hoặc file model 2 GB lên Git.

---

## 2. Kiến trúc tổng thể ERA v2 (Hybrid 2 tầng + Kho tri thức)

```mermaid
flowchart TB
    subgraph UI["Frontend React 19 (web/src)"]
        STORE["eraChartStore.ts (Pub/Sub đồng bộ biểu đồ đang xem & anomaly markers)"]
        CH["Charts.tsx (Biểu đồ Plotly + Chấm đỏ bất thường + Nút Phân tích ERA)"]
        DR["EraDrawer.tsx (Nút ERA nổi ở App.tsx + Thẻ đánh giá ML + Chat)"]
        CH <--> STORE
        STORE <--> DR
    end

    subgraph API["Backend FastAPI (backend/app/api/era.py)"]
        E1["POST /api/v1/era/analyze-chart"]
        E2["POST /api/v1/era/chat"]
        E3["GET /api/v1/era/status"]
        E4["/api/v1/admin/era/* (Quản lý thẻ tri thức & usage logs)"]
    end

    subgraph L1["Tầng 1: ML Engine & Deterministic Core (CPU < 100ms)"]
        NORM["Unit Normalizer (K→°C, Pa→hPa, m→mm, u/v→wind)"]
        M1["Model 1A: Anomaly Detector (Diurnal MAD + IsolationForest)"]
        M2["Model 1B: Trend & Quality Scorer (Theil-Sen + Mann-Kendall + Hạng A-D)"]
        M3["Model 1C: 24h Reference Forecaster (LightGBM + P10/P90)"]
        KB["Knowledge Retriever (BM25/Keyword tiếng Việt trên era_knowledge_cards)"]
        CTX["EraChartContext JSON (~450 tokens, 100% số chuẩn)"]
    end

    subgraph L2["Tầng 2: ERA-VN-3B QLoRA (Ollama trên RTX 3050 Ti 4GB)"]
        LLM["Qwen2.5-3B-Instruct + LoRA Weather-Hub (Q4_K_M ~2GB)"]
        AUDIT["Numeric Faithfulness Guard + Graceful ML Fallback"]
    end

    PG[("PostgreSQL (collection_observations, era_knowledge_cards, era_usage_logs)")]

    DR --> E1 & E2 & E3
    E1 --> PG
    E2 --> PG
    PG --> NORM
    NORM --> M1 & M2 & M3
    M1 & M2 & M3 --> CTX
    PG --> KB
    CTX --> LLM
    KB --> LLM
    LLM --> AUDIT
    CTX -. "Fallback < 50ms nếu Ollama tắt" .-> AUDIT
    AUDIT --> DR
```

### Nguyên tắc cốt lõi chống ảo giác & chống lan man
1. **Python/ML tính 100% số liệu, LLM chỉ diễn giải:** Model `3B` không bao giờ phải cộng trừ hay đọc chuỗi 8.753 giờ thô; nó chỉ đọc gói `EraChartContext JSON` đã tính sẵn.
2. **Dữ liệu mới dùng được ngay, không cần train lại:** Khi user thu thập trạm mới hoặc chạy *Tự động cập nhật*, Backend truy vấn trực tiếp qua `CollectionService` (tôn trọng 100% RLS người dùng), Tầng 1 tính lại JSON trong `< 100 ms` rồi bơm ngay vào prompt.
3. **Graceful Fallback thông minh:** Khi Ollama tắt hoặc chưa cài, `era_llm_service.py` kiểm tra health cache trong `< 50 ms` và chuyển sang bộ diễn giải tiếng Việt có cấu trúc từ Tầng 1 + `era_knowledge_cards` — giao diện vẫn chạy mượt 100%.

---

## 3. Thiết kế chi tiết Tầng 1 — ML Engine tự huấn luyện (`ml/`)

### 3.1. Chuẩn hóa dữ liệu & Đặc trưng (`ml/data_loader.py`, `ml/features.py`)
1. **Hàm chuẩn hóa đơn vị dùng chung (`normalize_unit_value(variable, unit, value)`):**
   - `unit.upper() == "K"` → `value - 273.15` (`°C`)
   - `unit == "Pa"` và `"pressure" in variable` → `value / 100.0` (`hPa`)
   - `unit == "m"` với mưa (`total_precipitation`, `precipitation`, `rain`, `tp`) → `value * 1000.0` (`mm`)
   - Dẫn xuất `wind_speed = hypot(u10, v10)` khi chỉ có 2 thành phần `u/v`.
2. **Xuất dataset huấn luyện sạch (`ml/data/hourly_clean.parquet`):**
   - Mặc định lọc các bộ dữ liệu đủ chuẩn từ `user_id = 2` (8 trạm 365 ngày = `1.400.480` dòng sạch, không trùng lặp toạ độ/thời gian) hoặc `--all-users` có khử trùng `(grid_latitude, grid_longitude, time_utc, variable)`.
   - Chuyển `time_utc` sang giờ Việt Nam (`UTC+7`) để tính đặc trưng giờ trong ngày chính xác theo chu kỳ mặt trời Việt Nam.
3. **Bộ đặc trưng (`ml/features.py` — dùng chung 100% giữa lúc train và lúc inference trong backend!):**
   - **Thời gian tuần hoàn:** `hour_sin`, `hour_cos`, `doy_sin`, `doy_cos`.
   - **Chu kỳ ngày–đêm cục bộ:** `diurnal_median` (trung vị theo giờ `0..23`), `diurnal_mad`, `diurnal_residual = value - diurnal_median`, `diurnal_robust_z = 0.6745 * diurnal_residual / max(diurnal_mad, eps)`.
   - **Biến thiên ngắn hạn:** `delta_1h`, `delta_3h`, `delta_24h`.
   - **Thống kê trượt (chỉ nhìn quá khứ, chống rò rỉ dữ liệu):** `roll_mean_6h`, `roll_mean_24h`, `roll_std_24h`, `roll_max_24h`, `zscore_24h`.
   - **Độ trễ (cho Model 1C):** `lag_1h`, `lag_2h`, `lag_3h`, `lag_6h`, `lag_12h`, `lag_24h`, `lag_48h`, `lag_168h` + biến ngoại sinh cùng thời điểm `t` (độ ẩm, áp suất, mây, bức xạ) để tăng mạnh độ chính xác dự báo nhiệt độ/mưa.

### 3.2. Model 1A — Phát hiện bất thường (`ml/train_anomaly.py`)
- **Kiến trúc Ensemble 2 lớp (tránh báo nhầm nắng trưa 14:00 hay lạnh sáng 05:00):**
  1. **Lớp thống kê bền vững (`Diurnal Modified Z-Score`):** Chuẩn hóa độ lệch theo đúng khung giờ `0..23`.
  2. **Lớp học máy (`IsolationForest` riêng cho từng nhóm biến):** `temperature` (`2m_temperature`, `2m_dewpoint_temperature`), `precipitation` (`total_precipitation`, `showers`), `wind` (`wind_speed`, `wind_gusts_10m`), `general` (áp suất, độ ẩm, bức xạ, mây). Vector đầu vào: `[diurnal_residual, diurnal_robust_z, delta_1h, delta_3h, zscore_24h]`.
- **Hậu xử lý gọn gàng cho Plotly:**
  - Gộp các giờ bất thường liền kề trong cửa sổ `≤ 3 giờ` thành 1 sự kiện đại diện (lấy điểm cực trị nhất) và giới hạn tối đa **8 điểm nổi bật nhất** để biểu đồ không bị rối chấm đỏ.
  - Phân cấp `severity`: `moderate` (`score 0.65–0.78`), `high` (`0.78–0.90`), `extreme` (`≥ 0.90`).
  - Gắn mã lý do tiếng Việt tự nhiên (`sudden_jump`, `sudden_drop`, `diurnal_high`, `diurnal_low`, `heavy_rain`, `strong_wind`).
- **Benchmark đánh giá (`ml/eval_layer1.py`):** Tiêm 120 sự kiện đột biến có kiểm soát trên 2 trạm giữ riêng chưa từng train (ví dụ `Đà Nẵng` & `Sa Pa` tháng cuối) để đo **Precision / Recall / F1-score**.

### 3.3. Model 1B — Xu hướng bền vững & Chấm điểm chất lượng (`backend/app/services/era_ml_service.py`)
- **Xu hướng (`scipy.stats.theilslopes` + `scipy.stats.kendalltau` — `scipy 1.18.1` đã có sẵn!):**
  - Tính `slope_per_day` (bền vững trước nhiễu spike) và `p_value` (có ý nghĩa thống kê khi `p < 0.05` và chuỗi đủ `≥ 48 giờ` với `coverage ≥ 75%`).
  - Nếu chuỗi là `wind_direction` (dữ liệu góc vòng tròn `0–360°`): tự động bỏ qua xu hướng tuyến tính và chỉ phân tích hướng gió thịnh hành.
- **Chấm hạng độ tin cậy (`A / B / C / D`):**
  - `A`: `coverage ≥ 98%` và `max_gap_hours ≤ 2`.
  - `B`: `coverage ≥ 90%` và `max_gap_hours ≤ 12`.
  - `C`: `75% ≤ coverage < 90%` hoặc `max_gap_hours > 12`.
  - `D`: `coverage < 75%` (ép ERA phát cảnh báo độ tin cậy trước mọi nhận xét).

### 3.4. Model 1C — Dự báo tham chiếu 24h (`ml/train_forecast.py`)
- **Chiến lược:** `LightGBM Regressor` (nhẹ, huấn luyện `< 60 giây` trên 8 trạm × 8.753 giờ ≈ `70.000` mẫu/biến trên `i7-12700H`), huấn luyện theo **multi-horizon trực tiếp** cho `h ∈ {1, 3, 6, 12, 24}` trên 3 biến chủ lực (`2m_temperature`, `wind_speed`, `total_precipitation`) kèm dải bất định `P10 / P90` (`objective="quantile"`).
- **Chia tập chuẩn chống rò rỉ tương lai:**
  - **Train:** `08/12/2025 → 30/09/2026` (~10 tháng, đủ đông–xuân–hè–đầu thu).
  - **Validation:** `01/10/2026 → 31/10/2026`.
  - **Test giữ kín (Hold-out):** `01/11/2026 → 07/12/2026` (37 ngày cuối, đo `MAE`, `RMSE`, `R²` so sánh trực tiếp với 2 baseline `Persistence t` và `Diurnal Naive t-24h`).
- **Artifacts lưu tại `ml/artifacts/`:** `anomaly_models.joblib`, `forecast_24h.joblib`, `layer1_metrics.json` (tổng dung lượng dự kiến `< 15 MB`).

---

## 4. Hợp đồng kỹ thuật chuẩn (Lock trước khi chạy `cline-orchestrator`)

### 4.1. JSON Contract `EraChartContext` v1 (Tầng 1 → Tầng 2 & Frontend)
```json
{
  "schema_version": "era.chart.v1",
  "mode": "single",
  "place": "Đà Nẵng, Việt Nam",
  "source": "open_meteo",
  "variable": "2m_temperature",
  "variable_label": "Nhiệt độ ở độ cao 2 m",
  "unit": "°C",
  "frequency": "hourly",
  "period": { "start_vn": "01/11/2026 00:00", "end_vn": "30/11/2026 23:00", "hours": 720 },
  "quality": {
    "coverage_pct": 100.0,
    "missing_count": 0,
    "max_gap_hours": 0,
    "grade": "A",
    "warnings": []
  },
  "stats": {
    "min": { "value": 21.4, "time_vn": "05:00 18/11/2026" },
    "max": { "value": 31.8, "time_vn": "14:00 04/11/2026" },
    "mean": 26.2,
    "median": 26.0,
    "std": 2.3,
    "p10": 23.1,
    "p90": 29.4,
    "diurnal_range_avg": 5.8
  },
  "trend": {
    "direction": "decreasing_slight",
    "slope_per_day": -0.06,
    "p_value": 0.008,
    "significant": true,
    "summary_vi": "giảm nhẹ khoảng 0.06 °C/ngày (có ý nghĩa thống kê)"
  },
  "anomalies": [
    {
      "time_utc": "2026-11-12T07:00:00+00:00",
      "time_vn": "14:00 12/11/2026",
      "plot_x": "2026-11-12 14:00",
      "value": 33.1,
      "expected": 28.5,
      "delta": 4.6,
      "score": 0.87,
      "severity": "high",
      "reason_code": "diurnal_high",
      "reason_vi": "Cao hơn rõ rệt mức trung bình cùng khung giờ 14:00 (+4.6 °C)"
    }
  ],
  "suggested_alert": {
    "variable": "temperature_2m",
    "operator": ">=",
    "threshold": 31.0,
    "rationale": "Ngưỡng P95 của giai đoạn đang xem"
  },
  "ml_forecast_24h": {
    "available": true,
    "horizons": [
      { "step_hours": 1, "time_vn": "00:00 01/12/2026", "pred": 24.5, "p10": 23.8, "p90": 25.2 }
    ],
    "next_24h_min": 23.4,
    "next_24h_max": 29.8
  }
}
```
Với chế độ `mode: "compare"`, bổ sung trường `comparison`: `{ place_a, place_b, overlap_hours, delta_mean, delta_max, delta_min, correlation_r, summary_vi }`.

### 4.2. Hợp đồng HTTP API (`backend/app/api/era.py`)
Tất cả endpoint user gắn vào `protected_routers` trong `backend/app/main.py` (`Depends(require_current_user)`):
- `GET /api/v1/era/status` → `{ ml_ready, ml_models, llm_ready, llm_model, mode: "hybrid" | "ml_fallback", knowledge_cards_count }`
- `POST /api/v1/era/analyze-chart`
  - Request: `{ mode: "single"|"compare", collection_id, compare_collection_id?, variable, latitude?, longitude?, compare_latitude?, compare_longitude?, start?, end?, frequency: "hourly"|"daily"|"monthly", aggregation: "auto"|"mean"|"sum"|"min"|"max" }`
  - Response: `{ context: EraChartContext, narrative: string, engine: "era_llm"|"ml_fallback", latency_ms: number, suggested_questions: string[] }`
- `POST /api/v1/era/chat`
  - Request: `{ message: string, history?: { role: "user"|"assistant", content: string }[], chart_context?: EraChartContext | null }`
  - Response: `{ reply: string, engine: "era_llm"|"ml_fallback", matched_cards: { id, title }[], latency_ms: number }` (ghi log tự động vào `era_usage_logs`)
- Admin endpoints (`require_admin`, đăng ký chung pattern `admin_poster_router`):
  - `GET /api/v1/admin/era/knowledge-cards` · `POST` · `PUT /{card_id}` · `DELETE /{card_id}`
  - `GET /api/v1/admin/era/usage` (thống kê 7 ngày: tổng lượt, tỷ lệ thành công, độ trễ trung bình)

### 4.3. Hợp đồng Frontend Store (`web/src/features/user/eraChartStore.ts`)
- Theo đúng pattern `web/src/toastStore.ts`:
  - `setActiveChartRequest(req)` — `Charts.tsx` cập nhật mỗi khi user đổi bộ dữ liệu / biến / khung ngày / chế độ so sánh.
  - `setChartAnomalies(points, visible)` — `EraDrawer.tsx` đẩy danh sách điểm bất thường và trạng thái bật/tắt về cho `Charts.tsx` vẽ trực tiếp 1 trace Plotly `mode: 'markers'` màu đỏ (`#ef4444`, viền trắng, hover hiện `reason_vi`).
  - `openEraDrawer(autoAnalyze?: boolean)` — nút **"Phân tích bằng ERA"** ngay trong thanh công cụ `Charts.tsx` kích hoạt mở drawer và chạy phân tích ngay.

---

## 5. Thiết kế chi tiết Tầng 2 — Fine-tune QLoRA `ERA-VN-3B`

### 5.1. Dataset `2.400` mẫu (`ml/build_era_dataset.py` + `ml/validate_dataset.py`)
Tách tập **theo trạm & thời gian** (không để rò rỉ cùng cửa sổ giữa train/test): `2.000 train` / `200 val` / `200 test`.

| Nhóm nhiệm vụ | Tỷ trọng | Số mẫu | Nội dung huấn luyện |
| :--- | :---: | ---: | :--- |
| **A. Phân tích biểu đồ đơn** | 40% | 960 | Nhận `EraChartContext` → viết đúng 4 mục gọn (`120–280 từ`): *Tổng quan · Cực trị & Xu hướng · Bất thường & Độ tin cậy · Gợi ý ngưỡng cảnh báo* |
| **B. Đánh giá biểu đồ so sánh** | 20% | 480 | So sánh cặp giữa 8 trạm khác vùng khí hậu (vd: Hà Nội vs TP. HCM, Sa Pa vs Nha Trang, Huế vs Đà Lạt) hoặc 2 mùa khác nhau |
| **C. Hỏi đáp bám sát biểu đồ** | 15% | 360 | Hội thoại 2–3 lượt về điểm bất thường, giờ cực trị, chất lượng độ phủ, dự báo 24h |
| **D. Hỗ trợ chức năng Weather-Hub** | 15% | 360 | Bám sát 10 thẻ `era_knowledge_cards` (thu thập, độ phủ, tự động cập nhật, cảnh báo ngưỡng, xuất CSV/Excel, múi giờ UTC+7) |
| **E. Từ chối chống bịa (Refusal)** | 10% | 240 | Hỏi biến không có trên biểu đồ / dữ liệu tương lai xa / ngoài phạm vi khí tượng → từ chối ngắn gọn, nêu rõ thiếu dữ liệu |

**Bộ lọc kiểm định tự động (`ml/validate_dataset.py`):**
- Trích xuất mọi con số đo lường trong câu trả lời mẫu và đối chiếu với `EraChartContext JSON` (sai số `≤ ±0.15`), loại mọi mẫu sai số hoặc vượt quá `380 từ`.

### 5.2. Huấn luyện QLoRA trên Kaggle / Colab GPU T4 (`ml/notebooks/train_era_qwen25_3b.ipynb`)
- **Base model:** `unsloth/Qwen2.5-3B-Instruct-bnb-4bit`
- **LoRA:** `r = 16`, `lora_alpha = 32`, `lora_dropout = 0.05`, target 7 lớp linear (`q/k/v/o/gate/up/down_proj`), bật `train_on_responses_only` để chỉ tính loss trên phần trả lời của ERA.
- **Siêu tham số:** `max_seq_length = 2048`, `batch_size = 2 × grad_accum 8 = 16`, `lr = 2e-4`, `cosine`, `warmup_ratio = 0.06`, `epochs = 3`, `adamw_8bit`. Thời gian ước tính trên T4: **25–40 phút**.
- **Xuất GGUF & Nạp Ollama trên RTX 3050 Ti:**
  - `save_pretrained_gguf("era-vn-3b", tokenizer, quantization_method="q4_k_m")` → 1 file `~2.0 GB`.
  - `ml/ollama/Modelfile`: `temperature 0.2`, `top_p 0.85`, `repeat_penalty 1.08`, `num_ctx 4096`, `num_predict 450`.
  - Cài Ollama Windows (`winget install Ollama.Ollama`) → `ollama create weatherhub-era -f ml/ollama/Modelfile` → chạy gọn trong `~2.4 GB / 4 GB VRAM` RTX 3050 Ti (`35–60 token/s`).

---

## 6. Lộ trình thực thi chi tiết & Phân công `cline-orchestrator`

| Chặng | Mục tiêu & Sản phẩm kiểm chứng được ngay | Cách chia worker `cline-orchestrator` (file không chồng lấn) | Model Antigravity gợi ý |
| :--- | :--- | :--- | :--- |
| **Chặng 0 — Dữ liệu & Hạ tầng ML (`0.5 ngày`)** | Cập nhật `.gitignore`, tạo `requirements-ml.txt`, cài `scikit-learn`/`lightgbm`/`joblib` trên máy, viết `ml/data_loader.py` (hỗ trợ `--via-docker`) + `ml/features.py` + xuất `ml/data/hourly_clean.parquet` (`1.4M` dòng sạch từ 8 trạm `nduong2`) + unit test chuẩn hóa đơn vị | **2 worker song song:**<br>• W1: `ml/__init__.py`, `ml/units.py`, `ml/data_loader.py`, `ml/features.py`<br>• W2: `tests/test_ml_features.py`<br>*(Antigravity cập nhật `.gitignore`, `requirements-ml.txt`, chạy export thật)* | `Gemini 4 Carbon Medium` |
| **Chặng 1 — Train & Benchmark Tầng 1 ML (`1 ngày`)** | Train thật trên `i7-12700H`: tạo `ml/artifacts/anomaly_models.joblib`, `forecast_24h.joblib`, `layer1_metrics.json` với bảng so sánh `F1` và `MAE/RMSE` vượt baseline `Diurnal Naive` | **2 worker song song:**<br>• W1: `ml/train_anomaly.py`, `tests/test_ml_anomaly.py`<br>• W2: `ml/train_forecast.py`, `ml/eval_layer1.py` | `Gemini 4 Carbon Medium` |
| **Chặng 2 — Backend ERA + UI Biểu đồ chạy thật (`1.5 ngày`)** | Nút **Phân tích bằng ERA** + Drawer nổi ở mọi trang user + chấm điểm bất thường đỏ lên Plotly + kho tri thức `era_knowledge_cards` + `era_usage_logs` + cập nhật `Dockerfile` (`libgomp1` + `requirements-ml.txt`) & `docker-compose.yml` (`host.docker.internal`). Chạy thật 100% ở chế độ ML Core Fallback và sẵn cổng Ollama! | **3 worker song song:**<br>• W1: `backend/app/storage/era_repository.py`, `backend/app/services/era_ml_service.py`, `backend/app/services/era_llm_service.py`, `backend/app/api/era.py`<br>• W2: `web/src/features/user/eraChartStore.ts`, `web/src/features/user/EraDrawer.tsx`<br>• W3: `tests/test_era_api.py`<br>*(Antigravity nối dây `main.py`, `config.py`, `App.tsx`, `Charts.tsx`, `styles.css`, `Dockerfile`, `docker-compose.yml` + rebuild & test Chrome)* | `Gemini 4 Carbon Medium` (điều phối & ghép) → `Gemini 4 Neon Low` (test & push) |
| **Chặng 3 — Sinh & Kiểm duyệt Dataset Tầng 2 (`1 ngày`)** | Sinh `2.400` mẫu `era_dataset_{train,val,test}.jsonl` trực tiếp từ `era_ml_service.py` (dùng đúng schema production) + chạy `validate_dataset.py` đạt 100% đúng số liệu | **2 worker song song:**<br>• W1: `ml/build_era_dataset.py`<br>• W2: `ml/validate_dataset.py` + `tests/test_era_dataset.py` | `Gemini 4 Neon High` (chốt 50 mẫu vàng & chất lượng prompt) |
| **Chặng 4 — Train QLoRA trên Kaggle/Colab T4 & Nạp Ollama (`0.5 ngày`)** | Xuất notebook chạy trên T4 (`~35 phút`), tải `era-vn-3b-Q4_K_M.gguf`, cài Ollama Windows + nạp `weatherhub-era`, bật chế độ `hybrid` live trên Weather-Hub | **1 worker:** `ml/notebooks/train_era_qwen25_3b.ipynb`, `ml/ollama/Modelfile`, `ml/ollama/setup_era_ollama.ps1` | `Gemini 4 Carbon Medium` |
| **Chặng 5 — Benchmark định lượng & Quản trị Admin (`1 ngày`)** | Chạy benchmark trên 200 mẫu hold-out (`Numeric Faithfulness`, `Coverage Warning`, `Latency`, `VRAM`), thêm quản lý `era_knowledge_cards` cho Admin & xuất bảng số liệu đưa vào báo cáo LaTeX | **2 worker song song:**<br>• W1: `ml/eval/benchmark_era.py`<br>• W2: `web/src/features/admin/EraAdminPage.tsx` | `Gemini 4 Neon Low` |

---

## 7. Bộ tiêu chí nghiệm thu & Số liệu bảo vệ đồ án

| Thành phần | Chỉ số đo lường | Mục tiêu tối thiểu |
| :--- | :--- | :---: |
| **Model 1A (Anomaly)** | F1-score trên tập kiểm thử sự kiện cực đoan (trạm/tháng giữ kín) | `≥ 0.80` |
| **Model 1C (Forecast 24h)** | `MAE` nhiệt độ 24h so với baseline `Diurnal Naive` | Cải thiện `≥ 15%` |
| **Tầng 1 End-to-End** | Thời gian tính `EraChartContext` cho chuỗi 720 giờ trên CPU | `< 150 ms` |
| **Tầng 2 (`ERA-VN-3B`)** | `Numeric Faithfulness` (mọi số khớp JSON Tầng 1 trong `±0.15`) | `≥ 97%` |
| **Tầng 2 (`ERA-VN-3B`)** | Độ chính xác cảnh báo độ phủ `< 90%` & từ chối câu hỏi thiếu dữ liệu | `≥ 95%` |
| **Triển khai RTX 3050 Ti** | VRAM tiêu thụ / Thời gian ra token đầu tiên (TTFT) | `≤ 3.2 GB VRAM` / `< 1.5s` |
