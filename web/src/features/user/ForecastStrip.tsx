import { useCallback, useEffect, useRef, useState } from 'react';
import {
  ChevronDown,
  ChevronRight,
  ChevronUp,
  Clock,
  Cloud,
  CloudDrizzle,
  CloudFog,
  CloudLightning,
  CloudRain,
  CloudSnow,
  CloudSun,
  Droplets,
  MapPin,
  RefreshCw,
  Sun,
  Sunrise,
  Sunset,
  Thermometer,
  Umbrella,
  Wind,
} from 'lucide-react';
import { api } from '../../api';
import DetailModal from '../../DetailModal';

type ForecastCurrent = {
  time?: string | null;
  temperature_2m?: number | null;
  apparent_temperature?: number | null;
  relative_humidity_2m?: number | null;
  precipitation?: number | null;
  wind_speed_10m?: number | null;
  weather_code?: number | null;
  weather_label: string;
  weather_icon: string;
};

type ForecastDay = {
  date: string;
  weather_code?: number | null;
  weather_label: string;
  weather_icon: string;
  temperature_max?: number | null;
  temperature_min?: number | null;
  apparent_temperature_max?: number | null;
  apparent_temperature_min?: number | null;
  sunrise?: string | null;
  sunset?: string | null;
  uv_index_max?: number | null;
  precipitation_sum?: number | null;
  precipitation_probability?: number | null;
  wind_speed_max?: number | null;
};

type ForecastHour = {
  time: string;
  date: string;
  hour: string;
  temperature_2m?: number | null;
  apparent_temperature?: number | null;
  relative_humidity_2m?: number | null;
  precipitation_probability?: number | null;
  precipitation?: number | null;
  wind_speed_10m?: number | null;
  weather_code?: number | null;
  weather_label: string;
  weather_icon: string;
};

type ForecastPayload = {
  latitude: number;
  longitude: number;
  timezone: string;
  current: ForecastCurrent;
  daily: ForecastDay[];
  hourly?: ForecastHour[];
};

const ICON_MAP = {
  sun: Sun,
  'partly-cloudy': CloudSun,
  cloud: Cloud,
  fog: CloudFog,
  drizzle: CloudDrizzle,
  rain: CloudRain,
  storm: CloudLightning,
  snow: CloudSnow,
} as const;

function WeatherIcon({ name, size = 20 }: { name: string; size?: number }) {
  const Icon = ICON_MAP[name as keyof typeof ICON_MAP] ?? Cloud;
  return <Icon size={size} className={`forecast-icon icon-${name}`} aria-hidden="true" />;
}

const WEEKDAYS_SHORT = ['CN', 'T2', 'T3', 'T4', 'T5', 'T6', 'T7'];
const WEEKDAYS_FULL = ['Chủ nhật', 'Thứ 2', 'Thứ 3', 'Thứ 4', 'Thứ 5', 'Thứ 6', 'Thứ 7'];

function formatForecastDay(dateStr: string, index: number) {
  const parts = dateStr.split('-').map(Number);
  if (parts.length !== 3 || parts.some(Number.isNaN)) {
    return { day: dateStr, fullDay: dateStr, shortDate: '' };
  }
  const dt = new Date(Date.UTC(parts[0], parts[1] - 1, parts[2]));
  const dd = String(parts[2]).padStart(2, '0');
  const mm = String(parts[1]).padStart(2, '0');
  return {
    day: index === 0 ? 'Hôm nay' : WEEKDAYS_SHORT[dt.getUTCDay()],
    fullDay: index === 0 ? 'Hôm nay' : WEEKDAYS_FULL[dt.getUTCDay()],
    shortDate: `${dd}/${mm}`,
  };
}

function fmtTemp(value?: number | null) {
  return value == null || !Number.isFinite(value) ? '—' : `${Math.round(value)}°`;
}

function fmtTempExact(value?: number | null) {
  return value == null || !Number.isFinite(value) ? '—' : `${value.toFixed(1)}°C`;
}

export default function ForecastStrip({
  latitude,
  longitude,
  placeLabel,
  enabled,
}: {
  latitude?: number;
  longitude?: number;
  placeLabel: string;
  enabled: boolean;
}) {
  const [data, setData] = useState<ForecastPayload | null>(null);
  const [loading, setLoading] = useState(false);
  const [failed, setFailed] = useState(false);
  const [selectedDate, setSelectedDate] = useState<string | null>(null);
  const [isPortrait, setIsPortrait] = useState(() =>
    typeof window !== 'undefined' && typeof window.matchMedia === 'function'
      ? window.matchMedia('(max-width: 1020px)').matches
      : false,
  );
  const [portraitExpanded, setPortraitExpanded] = useState(false);
  const nowCardRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') return;
    const mq = window.matchMedia('(max-width: 1020px)');
    const sync = (matches: boolean) => {
      setIsPortrait(matches);
      if (matches) setPortraitExpanded(false);
    };
    sync(mq.matches);
    const handler = (event: MediaQueryListEvent) => sync(event.matches);
    mq.addEventListener('change', handler);
    return () => mq.removeEventListener('change', handler);
  }, []);

  const loadForecast = useCallback(() => {
    if (!enabled || latitude == null || longitude == null || !Number.isFinite(latitude) || !Number.isFinite(longitude)) {
      setData(null);
      setLoading(false);
      setFailed(false);
      return () => {};
    }
    let active = true;
    setLoading(true);
    setFailed(false);
    const params = new URLSearchParams({
      latitude: String(latitude),
      longitude: String(longitude),
      days: '7',
    });
    api<ForecastPayload>(`/api/v1/forecast?${params}`, { passive: true })
      .then(result => {
        if (active) {
          setData(result);
          setSelectedDate(null);
        }
      })
      .catch(() => {
        if (active) {
          setData(null);
          setFailed(true);
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => { active = false; };
  }, [enabled, latitude, longitude]);

  useEffect(() => loadForecast(), [loadForecast]);

  useEffect(() => {
    if (!selectedDate) return;
    const timer = window.setTimeout(() => {
      nowCardRef.current?.scrollIntoView({ behavior: 'smooth', inline: 'center', block: 'nearest' });
    }, 60);
    return () => window.clearTimeout(timer);
  }, [selectedDate]);

  if (!enabled || latitude == null || longitude == null) return null;

  const cur = data?.current;
  const days = data?.daily ?? [];
  const allHours = data?.hourly ?? [];
  const validMins = days
    .map(d => d.temperature_min)
    .filter((v): v is number => typeof v === 'number' && Number.isFinite(v))
    .map(v => Math.round(v));
  const validMaxs = days
    .map(d => d.temperature_max)
    .filter((v): v is number => typeof v === 'number' && Number.isFinite(v))
    .map(v => Math.round(v));
  const weekMin = validMins.length ? Math.min(...validMins) : 20;
  const weekMax = validMaxs.length ? Math.max(...validMaxs) : 35;
  const weekSpan = Math.max(weekMax - weekMin, 1);

  const collapsedPortrait = isPortrait && !portraitExpanded && days.length > 1;
  const visibleDays = collapsedPortrait ? days.slice(0, 1) : days;

  const selectedDayIndex = selectedDate ? days.findIndex(d => d.date === selectedDate) : -1;
  const selectedDay = selectedDayIndex >= 0 ? days[selectedDayIndex] : null;
  const selectedDayInfo = selectedDay ? formatForecastDay(selectedDay.date, selectedDayIndex) : null;
  const selectedHours = selectedDay ? allHours.filter(h => h.date === selectedDay.date) : [];
  const currentHourPrefix = cur?.time ? String(cur.time).slice(0, 13) : '';

  return (
    <>
      <section className="panel home-forecast" aria-label={`Dự báo thời tiết tại ${placeLabel}`}>
        <div className="forecast-panel-head">
          <div className="forecast-panel-title-wrap">
            <div className="forecast-panel-title-row">
              <h2>Dự báo thời tiết</h2>
              <span className="status-badge info">7 ngày tới</span>
            </div>
            <p className="muted forecast-panel-location">
              <MapPin size={13} aria-hidden="true" />
              <span>{placeLabel}</span>
            </p>
          </div>
          <button
            type="button"
            className="icon-button forecast-refresh-btn"
            title="Làm mới dự báo thời tiết"
            aria-label="Làm mới dự báo thời tiết"
            disabled={loading}
            onClick={() => { loadForecast(); }}
          >
            <RefreshCw size={15} className={loading ? 'spin-icon' : undefined} aria-hidden="true" />
          </button>
        </div>

        {loading && !data ? (
          <div className="forecast-empty-state" role="status">
            <span className="muted">Đang tải thời tiết hiện tại &amp; dự báo 7 ngày…</span>
          </div>
        ) : failed || !data || !cur ? (
          <div className="forecast-empty-state" role="status">
            <span className="muted">Chưa tải được dữ liệu dự báo từ Open-Meteo.</span>
          </div>
        ) : (
          <>
            <div className="forecast-hero">
              <div className="forecast-hero-top">
                <span className="forecast-hero-icon">
                  <WeatherIcon name={cur.weather_icon} size={30} />
                </span>
                <div className="forecast-hero-reading">
                  <div className="forecast-hero-temp-row">
                    <strong className="forecast-hero-temp">
                      {cur.temperature_2m != null ? `${cur.temperature_2m.toFixed(1)}°C` : '—'}
                    </strong>
                    <span className="forecast-hero-label">{cur.weather_label}</span>
                  </div>
                  <span className="muted forecast-hero-feel">
                    {cur.apparent_temperature != null ? `Cảm nhận ${Math.round(cur.apparent_temperature)}°C · ` : ''}
                    Hiện tại theo Open-Meteo
                  </span>
                </div>
              </div>

              <div className="forecast-metrics-3">
                <div className="forecast-mini-metric">
                  <span className="muted"><Droplets size={12} aria-hidden="true" /> Độ ẩm</span>
                  <strong>{cur.relative_humidity_2m != null ? `${Math.round(cur.relative_humidity_2m)}%` : '—'}</strong>
                </div>
                <div className="forecast-mini-metric">
                  <span className="muted"><Wind size={12} aria-hidden="true" /> Gió</span>
                  <strong>{cur.wind_speed_10m != null ? `${cur.wind_speed_10m.toFixed(1)} km/h` : '—'}</strong>
                </div>
                <div className="forecast-mini-metric">
                  <span className="muted"><Umbrella size={12} aria-hidden="true" /> Mưa lúc này</span>
                  <strong>{cur.precipitation != null ? `${cur.precipitation.toFixed(1)} mm` : '0.0 mm'}</strong>
                </div>
              </div>
            </div>

            {days.length > 0 && (
              <div className="forecast-list-block">
                <div className="forecast-list-caption">
                  <span>{collapsedPortrait ? 'Dự báo hôm nay' : 'Xu hướng 7 ngày'}</span>
                  <span className="muted">Bấm ngày xem theo giờ</span>
                </div>
                <div className="forecast-list" role="list" aria-label="Dự báo các ngày tới">
                  {visibleDays.map((day, index) => {
                    const { day: weekday, shortDate } = formatForecastDay(day.date, index);
                    const low = day.temperature_min != null && Number.isFinite(day.temperature_min)
                      ? Math.round(day.temperature_min)
                      : weekMin;
                    const high = day.temperature_max != null && Number.isFinite(day.temperature_max)
                      ? Math.round(day.temperature_max)
                      : weekMax;
                    const leftPct = Math.max(0, Math.min(100, ((low - weekMin) / weekSpan) * 100));
                    const widthPct = Math.max(12, Math.min(100 - leftPct, ((high - low) / weekSpan) * 100));
                    return (
                      <div
                        key={day.date}
                        role="listitem"
                        className={`forecast-day-row-wrap${index === 0 ? ' is-today' : ''}`}
                      >
                        <button
                          type="button"
                          className="forecast-day-row"
                          aria-haspopup="dialog"
                          title={`Xem dự báo chi tiết theo giờ ngày ${shortDate}`}
                          onClick={() => setSelectedDate(day.date)}
                        >
                          <span className="forecast-row-day">
                            <strong>{weekday}</strong>
                            <small className="muted">{shortDate}</small>
                          </span>
                          <span className="forecast-row-cond" title={day.weather_label}>
                            <WeatherIcon name={day.weather_icon} size={18} />
                            <span className="forecast-row-rain">
                              {day.precipitation_probability != null ? `${day.precipitation_probability}%` : '0%'}
                            </span>
                          </span>
                          <span className="forecast-row-range">
                            <span className="muted forecast-row-min">{fmtTemp(day.temperature_min)}</span>
                            <span className="forecast-range-track" aria-hidden="true">
                              <span
                                className="forecast-range-fill"
                                style={{ left: `${leftPct}%`, width: `${widthPct}%` }}
                              />
                            </span>
                            <strong className="forecast-row-max">{fmtTemp(day.temperature_max)}</strong>
                          </span>
                          <ChevronRight size={14} className="forecast-row-chevron" aria-hidden="true" />
                        </button>
                      </div>
                    );
                  })}
                </div>

                {isPortrait && days.length > 1 && (
                  <button
                    type="button"
                    className="button secondary forecast-portrait-toggle"
                    aria-expanded={portraitExpanded}
                    onClick={() => setPortraitExpanded(prev => !prev)}
                  >
                    {portraitExpanded ? (
                      <>
                        <ChevronUp size={15} aria-hidden="true" />
                        <span>Thu gọn còn hôm nay</span>
                      </>
                    ) : (
                      <>
                        <ChevronDown size={15} aria-hidden="true" />
                        <span>Xem thêm {days.length - 1} ngày tới</span>
                      </>
                    )}
                  </button>
                )}
              </div>
            )}
          </>
        )}
      </section>

      <DetailModal
        open={Boolean(selectedDay)}
        onClose={() => setSelectedDate(null)}
        size="xl"
        ariaLabel={selectedDayInfo ? `Dự báo chi tiết theo giờ ${selectedDayInfo.fullDay} ${selectedDayInfo.shortDate}` : 'Dự báo chi tiết theo giờ'}
        closeLabel="Đóng dự báo chi tiết"
        header={selectedDay && selectedDayInfo ? (
          <div className="admin-user-title">
            <span className="forecast-modal-icon" aria-hidden="true">
              <WeatherIcon name={selectedDay.weather_icon} size={22} />
            </span>
            <div>
              <h2>Dự báo chi tiết · {selectedDayInfo.fullDay} ({selectedDayInfo.shortDate})</h2>
              <p className="muted">{placeLabel} · {selectedDay.weather_label} · Giờ Việt Nam (UTC+7)</p>
            </div>
          </div>
        ) : null}
      >
        {selectedDay && (
          <div className="forecast-modal-body">
            <div className="forecast-modal-days" role="tablist" aria-label="Chọn ngày xem dự báo theo giờ">
              {days.map((day, idx) => {
                const info = formatForecastDay(day.date, idx);
                const active = day.date === selectedDay.date;
                return (
                  <button
                    key={day.date}
                    type="button"
                    role="tab"
                    aria-selected={active}
                    className={`forecast-modal-day-tab${active ? ' active' : ''}`}
                    onClick={() => setSelectedDate(day.date)}
                  >
                    <span className="forecast-modal-day-name">
                      <strong>{info.day}</strong>
                      <small>{info.shortDate}</small>
                    </span>
                    <span className="forecast-modal-day-stat">
                      <WeatherIcon name={day.weather_icon} size={15} />
                      <span>{fmtTemp(day.temperature_max)} / {fmtTemp(day.temperature_min)}</span>
                    </span>
                  </button>
                );
              })}
            </div>

            <div className="forecast-modal-kpis">
              <div className="forecast-modal-kpi">
                <span className="muted"><Thermometer size={13} aria-hidden="true" /> Nhiệt độ trong ngày</span>
                <strong>{fmtTemp(selectedDay.temperature_min)} – {fmtTemp(selectedDay.temperature_max)}C</strong>
                <small className="muted">
                  {selectedDay.apparent_temperature_min != null && selectedDay.apparent_temperature_max != null
                    ? `Cảm nhận ${fmtTemp(selectedDay.apparent_temperature_min)} – ${fmtTemp(selectedDay.apparent_temperature_max)}C`
                    : selectedDay.weather_label}
                </small>
              </div>
              <div className="forecast-modal-kpi">
                <span className="muted"><Umbrella size={13} aria-hidden="true" /> Mưa dự kiến</span>
                <strong>{selectedDay.precipitation_sum != null ? `${selectedDay.precipitation_sum.toFixed(1)} mm` : '0.0 mm'}</strong>
                <small className="muted">Xác suất tối đa {selectedDay.precipitation_probability ?? 0}%</small>
              </div>
              <div className="forecast-modal-kpi">
                <span className="muted"><Wind size={13} aria-hidden="true" /> Gió &amp; UV</span>
                <strong>{selectedDay.wind_speed_max != null ? `${selectedDay.wind_speed_max.toFixed(1)} km/h` : '—'}</strong>
                <small className="muted">
                  {selectedDay.uv_index_max != null ? `Chỉ số UV tối đa ${selectedDay.uv_index_max.toFixed(1)}` : 'Gió giật tối đa'}
                </small>
              </div>
              <div className="forecast-modal-kpi">
                <span className="muted"><Sunrise size={13} aria-hidden="true" /> Bình minh · Hoàng hôn</span>
                <strong>
                  {selectedDay.sunrise && selectedDay.sunset
                    ? `${selectedDay.sunrise} – ${selectedDay.sunset}`
                    : selectedDay.weather_label}
                </strong>
                <small className="muted">
                  <Sunset size={11} aria-hidden="true" style={{ verticalAlign: '-1px', marginRight: 4 }} />
                  Chu kỳ ngày theo UTC+7
                </small>
              </div>
            </div>

            {selectedHours.length > 0 ? (
              <>
                <div className="forecast-hourly-section">
                  <div className="forecast-hourly-head">
                    <h3><Clock size={15} aria-hidden="true" /> Diễn biến theo giờ ({selectedHours.length} giờ)</h3>
                    <span className="muted">Cuộn ngang để xem đủ 24 giờ</span>
                  </div>
                  <div className="forecast-hourly-strip" role="list" aria-label="Thẻ dự báo 24 giờ">
                    {selectedHours.map(hour => {
                      const isNow = Boolean(currentHourPrefix && hour.time.startsWith(currentHourPrefix));
                      return (
                        <div
                          key={hour.time}
                          ref={isNow ? nowCardRef : undefined}
                          role="listitem"
                          className={`forecast-hour-card${isNow ? ' is-now' : ''}`}
                          title={`${hour.hour} · ${hour.weather_label}`}
                        >
                          <span className="forecast-hour-time">{isNow ? 'Hiện tại' : hour.hour}</span>
                          <WeatherIcon name={hour.weather_icon} size={20} />
                          <strong className="forecast-hour-temp">{fmtTemp(hour.temperature_2m)}</strong>
                          <span className="forecast-hour-rain">
                            <Droplets size={11} aria-hidden="true" />
                            {hour.precipitation_probability != null ? `${hour.precipitation_probability}%` : '0%'}
                          </span>
                          <span className="muted forecast-hour-wind">
                            {hour.wind_speed_10m != null ? `${Math.round(hour.wind_speed_10m)} km/h` : '—'}
                          </span>
                        </div>
                      );
                    })}
                  </div>
                </div>

                <div className="forecast-hourly-table-section">
                  <h3>Bảng chi tiết từng giờ</h3>
                  <div className="table-wrap forecast-hourly-table-wrap">
                    <table className="forecast-hourly-table">
                      <thead>
                        <tr>
                          <th>Giờ</th>
                          <th>Trạng thái</th>
                          <th>Nhiệt độ</th>
                          <th>Cảm nhận</th>
                          <th>Mưa</th>
                          <th>Độ ẩm</th>
                          <th>Gió</th>
                        </tr>
                      </thead>
                      <tbody>
                        {selectedHours.map(hour => {
                          const isNow = Boolean(currentHourPrefix && hour.time.startsWith(currentHourPrefix));
                          return (
                            <tr key={hour.time} className={isNow ? 'is-now' : undefined}>
                              <td className="forecast-td-time">
                                <strong>{hour.hour}</strong>
                                {isNow && <span className="status-badge info">Hiện tại</span>}
                              </td>
                              <td>
                                <span className="forecast-td-cond">
                                  <WeatherIcon name={hour.weather_icon} size={16} />
                                  <span>{hour.weather_label}</span>
                                </span>
                              </td>
                              <td><strong>{fmtTempExact(hour.temperature_2m)}</strong></td>
                              <td className="muted">{fmtTempExact(hour.apparent_temperature)}</td>
                              <td>
                                <span className="forecast-td-rain">
                                  <strong>{hour.precipitation_probability ?? 0}%</strong>
                                  <small className="muted">
                                    {hour.precipitation != null ? ` · ${hour.precipitation.toFixed(1)} mm` : ''}
                                  </small>
                                </span>
                              </td>
                              <td>{hour.relative_humidity_2m != null ? `${Math.round(hour.relative_humidity_2m)}%` : '—'}</td>
                              <td>{hour.wind_speed_10m != null ? `${hour.wind_speed_10m.toFixed(1)} km/h` : '—'}</td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                </div>
              </>
            ) : (
              <div className="forecast-empty-state">
                <span className="muted">Chưa có dữ liệu chi tiết theo giờ cho ngày này. Hãy bấm làm mới dự báo để tải lại.</span>
              </div>
            )}
          </div>
        )}
      </DetailModal>
    </>
  );
}
