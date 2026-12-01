# PHÂN TÍCH CÔNG THỨC TOÁN HỌC VÀ THUẬT TOÁN (`FORMULA_ANALYSIS`)

Mọi công thức dưới đây đều được kiểm chứng trực tiếp từ mã nguồn tại commit `6606f29`.

## 1. Chuẩn hóa đơn vị và biến khí tượng
1. **Nhiệt độ và điểm sương ở 2 m (`2m_temperature`, `2m_dewpoint_temperature`):**
   - Khi thu thập từ Open-Meteo (`providers/open_meteo.py:189-190`): API trả °C, hệ thống đổi sang Kelvin để lưu thống nhất: $T_K = T_{^\circ C} + 273.15$.
   - Khi xuất ra giao diện/API (`services/climate_service.py:24-34`, `services/stored_climate_service.py:77-79`): đổi ngược từ Kelvin sang độ Celsius:
     $$T_{^\circ C} = \operatorname{round}(T_K - 273.15,\; 6)$$
2. **Lượng mưa (`total_precipitation`):**
   - Open-Meteo (`providers/open_meteo.py:26`): `precipitation` giữ nguyên đơn vị $\text{mm}$ (`scale = 1`).
   - ERA5/ERA5-Land (`providers/era5_provider.py:68-79`): quy đổi từ $\text{m}$ sang $\text{mm}$ với hệ số $1000$: $P_{\text{mm}} = \operatorname{round}(P_{\text{m}} \times 1000,\; 6)$.
3. **Bức xạ mặt trời (`surface_solar_radiation_downwards`):**
   - Open-Meteo (`providers/open_meteo.py:28, 34, 190`): `shortwave_radiation` ($\text{W/m}^2$) quy đổi sang năng lượng tích lũy cho bước 1 giờ ($\text{MJ/m}^2$) bằng hệ số `scale = 0.0036` (vì $1\text{ W/m}^2 \times 3600\text{ s} / 10^6 = 0.0036\text{ MJ/m}^2$).
   - ERA5/ERA5-Land (`providers/era5_provider.py:85-87`): quy đổi từ $\text{J/m}^2$ sang $\text{MJ/m}^2$ bằng hệ số $10^{-6}$.
4. **Thành phần gió $(u, v)$, tốc độ gió và hướng gió ở 10 m:**
   - Khi nạp từ Open-Meteo (`OpenMeteoProvider._add_wind_components`, `providers/open_meteo.py:199-205`), từ tốc độ $V$ ($\text{m/s}$) và hướng gió khí tượng $\theta$ (độ, hướng gió thổi *từ* đó tới):
     $$u = -V \cdot \sin(\operatorname{rad}(\theta)), \qquad v = -V \cdot \cos(\operatorname{rad}(\theta))$$
   - Khi suy diễn từ $(u, v)$ (`domain/wind.py:10-29`):
     $$WS = \sqrt{u^2 + v^2}$$
     Nếu $WS == 0$, điểm hướng gió bị bỏ qua (tính vào `undefined_count`); ngược lại:
     $$WD = \big((180 + \operatorname{deg}(\operatorname{atan2}(u, v))) \bmod 360\big)$$
5. **Thống kê vòng tròn cho hướng gió (`circular_statistics`, `domain/wind.py:32-40`):**
   - Với $N$ góc $\theta_i$ (độ):
     $$\bar{s} = \frac{1}{N}\sum_{i=1}^{N}\sin(\operatorname{rad}(\theta_i)), \quad \bar{c} = \frac{1}{N}\sum_{i=1}^{N}\cos(\operatorname{rad}(\theta_i)), \quad R = \min\!\big(1.0,\; \sqrt{\bar{s}^2 + \bar{c}^2}\big)$$
   - Nếu $R < 10^{-12}$, trung bình vòng tròn không xác định (`(None, None)`). Ngược lại:
     $$\bar{\theta} = \operatorname{deg}(\operatorname{atan2}(\bar{s}, \bar{c})) \bmod 360, \qquad \sigma_{\text{circ}} = \operatorname{deg}\!\left(\sqrt{-2\ln R}\right)$$
   - Ví dụ minh họa: với $\theta_1 = 359^\circ$ và $\theta_2 = 1^\circ$, trung bình số học sai lệch thành $180^\circ$, trong khi trung bình vòng tròn cho đúng $\bar{\theta} = 0^\circ$.

## 2. Độ phủ, tổng hợp theo chu kỳ, độ lệch chuẩn và hồi quy OLS
- **Độ phủ theo giờ (`StoredClimateService.timeseries`, `CollectionRepository._summarize`):**
  $$\text{coverage} = \frac{N_{\text{available}}}{N_{\text{expected}}}$$
- **Tổng hợp theo chu kỳ (`services/aggregation.py`, `services/stored_climate_service.py`):**
  - Biến tích lũy (`total_precipitation`, `surface_solar_radiation_downwards`) mặc định dùng phép `sum` và dịch cửa sổ đọc nguồn `+1h` rồi dịch nhãn giờ về `-1h` (`time_basis = "hour_start"`).
  - Các biến trạng thái (`2m_temperature`, `2m_dewpoint_temperature`, `wind_speed`) mặc định dùng `mean`; `wind_direction` dùng `circular_mean`.
  - Mọi khung giờ được gom nhóm theo múi giờ Việt Nam (`UTC+7`).
- **Độ lệch chuẩn tổng thể (`ClimateAnalysisService._population_std`, `services/climate_analysis_service.py:224-225`):**
  $$\sigma = \sqrt{\frac{1}{N}\sum_{i=1}^{N}(y_i - \bar{y})^2}$$
- **Hồi quy tuyến tính OLS (`ClimateAnalysisService._linear_slope`, `services/climate_analysis_service.py:227-240`):**
  - Áp dụng trên chuỗi hoàn chỉnh (`series.complete == True`) với ít nhất $N \ge 2$ quan sát (từ chối `wind_direction`), sử dụng chỉ số quan sát $x_i = i \in \{0, \dots, N-1\}$ và $\bar{x} = (N-1)/2$:
    $$\text{slope} = \frac{\sum_{i=0}^{N-1}(i - \bar{x})(y_i - \bar{y})}{\sum_{i=0}^{N-1}(i - \bar{x})^2}$$
  - Riêng trong phân tích biểu đồ của trợ lý AI (`backend/app/ai/chart_analysis.py:summarize_plot`), hệ thống tính thêm hệ số xác định $R^2$ trên trục thời gian thực tính theo ngày trôi qua (yêu cầu $N \ge 3$, `complete == True`, `partial_periods == 0`).

## 3. Lập lịch căn mốc giờ chẵn & Adaptive Backoff (`domain/live_refresh.py`)
- **Căn mốc giờ chẵn (`next_refresh_timestamp`, dòng 36–41):**
  $$\text{floored\_hour} = \left\lfloor \frac{t_{\text{last}}}{3600} \right\rfloor \times 3600, \qquad t_{\text{next}} = \text{floored\_hour} + \Delta_{\text{eff}} \times 3600$$
- **Chính sách giãn chu kỳ (`adaptive_backoff`, dòng 19–33):**
  - Cho phép $\Delta_{\text{req}} \in \{1, 3, 6, 24\}$ giờ, tối đa 5 lịch bật/tài khoản.
  - Nếu $t_{\text{idle}} \ge 7 \times 86400\text{ s}$ (7 ngày): tắt lịch (`effective_enabled = False`, `disabled_reason = "inactive_7_days"`).
  - Ngược lại: $\Delta_{\min} = 24$ nếu $t_{\text{idle}} \ge 86400$, $\Delta_{\min} = 6$ nếu $t_{\text{idle}} \ge 21600$ (6 giờ), $\Delta_{\min} = 1$ trong trường hợp còn lại; chu kỳ hiệu lực $\Delta_{\text{eff}} = \max(\Delta_{\text{req}}, \Delta_{\min})$.
