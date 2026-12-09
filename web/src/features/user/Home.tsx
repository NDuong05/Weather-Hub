import { useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { Check, ChevronDown, Map as MapIcon, MapPin, Search } from 'lucide-react';
import Plot from 'react-plotly.js';
import { api } from '../../api';
import { useAuth } from '../../auth';
import DetailModal from '../../DetailModal';
import { CardListSkeleton, ChartSkeleton } from '../../Skeleton';
import {
  normalizeTransform,
  posterImageStyle,
  posterOverlayGradient,
  resolvePosterAsset,
  type PosterCard,
  type PosterConfig,
} from '../posterShared';
import ForecastStrip from './ForecastStrip';
import { useSourceVariableCatalog } from './sourceVariables';
import { buildAxisTicks, formatByFrequency, formatCollectionTitle, formatPlotTime, formatUtc7, hasNumericData, localTime, splitDirectionJumps, uniqueVariables, variableMeta, type DisplayFrequency } from './variableCatalog';
import { MAX_HOME_PINS, pinStorageKey, prioritizeCollectionIds, readPinnedIds, sortCollectionsByPriority } from './pins';
import WeatherMap from './WeatherMap';

type Entry = { id: string; status: string; created_at?: string; metadata: any; summary: any; variables: { variable: string }[]; grids: { latitude: number; longitude: number }[] };
type Series = { unit: string; data: { time: string; value: number | null }[] };


const DEFAULT_POSTER_CARDS: PosterCard[] = [
  { id: 'welcome', title: 'Khám phá dữ liệu khí tượng', subtitle: 'Chọn địa điểm và khoảng thời gian để xem dữ liệu khí hậu theo giờ.', duration_seconds: 8 },
  { id: 'remember', title: 'Ngày ấy, nơi ấy, trời thế nào?', subtitle: 'Chọn một nơi quen thuộc và một ngày bạn nhớ để xem lại nhiệt độ, lượng mưa và gió theo từng giờ.', duration_seconds: 8 },
];
const demoVariables: Record<string, [string, string]> = { temperature: ['Nhiệt độ', '°C'], precipitation: ['Lượng mưa', 'mm'], dewpoint: ['Điểm sương', '°C'], wind_speed: ['Tốc độ gió', 'm/s'], wind_direction: ['Hướng gió', '°'], solar_radiation: ['Bức xạ mặt trời', 'MJ/m²'] };
const demo: Entry = { id: 'demo', status: 'complete', metadata: { place_name: 'TP. Hồ Chí Minh, Việt Nam', requested_start: '2026-01-01T00:00:00+07:00', requested_end: '2026-01-01T23:00:00+07:00' }, summary: { available_count: 24, expected_count: 24 }, variables: Object.keys(demoVariables).map(variable => ({ variable })), grids: [{ latitude: 10.78, longitude: 106.7 }] };
const vars = (entry: Entry) => [...new Set([...(entry.variables || []).map(v => v.variable), entry.metadata.primary_variable].filter(Boolean) as string[])];
const format = (date: string | undefined) => formatUtc7(date);
const formatChipDateRange = (start?: string, end?: string) => {
  const s = format(start).slice(6);
  const e = format(end).slice(6);
  if (s.length === 10 && e.length === 10 && s.slice(6) === e.slice(6)) {
    return `${s.slice(0, 5)}–${e.slice(0, 5)}`;
  }
  return `${s.slice(0, 5)}/${s.slice(8)}–${e.slice(0, 5)}/${e.slice(8)}`;
};
const demoSeries = (variable: string): Series => ({ unit: demoVariables[variable][1], data: Array.from({ length: 24 }, (_, h) => { const daylight = h > 6 && h < 18 ? Math.sin(Math.PI * (h - 6) / 12) : 0; const rain = ({ 16: .8, 17: 2.1, 18: .4 } as Record<number, number>)[h] || 0; const values: Record<string, number> = { temperature: 27.4 + 4.3 * Math.cos(2 * Math.PI * (h - 14) / 24) - .8 * rain, precipitation: rain, dewpoint: 20.7 + .8 * Math.sin(h / 6) + .4 * rain, wind_speed: 1.4 + 2.6 * daylight + .6 * Math.sin(h / 5) + .5 * rain, wind_direction: (82 + 32 * Math.sin(h / 8) + 45 * daylight) % 360, solar_radiation: 2.8 * daylight * (1 / (1 + rain)) }; return { time: new Date(Date.parse('2026-01-01T00:00:00+07:00') + h * 3600000).toISOString(), value: Math.round(values[variable] * 100) / 100 }; }) });
const aggregateDemoSeries = (series: Series, frequency: DisplayFrequency): Series => {
  if (frequency === 'hourly') return series;
  const groups = new Map<string, { time: string; values: number[] }>();
  for (const point of series.data) {
    if (point.value == null || !Number.isFinite(point.value)) continue;
    const date = new Date(point.time);
    const key = frequency === 'daily' ? date.toISOString().slice(0, 10) : date.toISOString().slice(0, 7);
    const group = groups.get(key) || { time: `${key}${frequency === 'daily' ? 'T00:00:00+07:00' : '-01T00:00:00+07:00'}`, values: [] };
    group.values.push(point.value); groups.set(key, group);
  }
  return { unit: series.unit, data: [...groups.values()].map(group => ({ time: new Date(group.time).toISOString(), value: group.values.reduce((sum, value) => sum + value, 0) / group.values.length })) };
};
const plotSeries = (data: Series['data'], direction: boolean) => data.map((point, index) => {
  if (!direction || index === 0) return point;
  const previous = data[index - 1].value;
  return previous != null && point.value != null && Math.abs(point.value - previous) > 180 ? { ...point, value: null } : point;
});



export default function Home({ theme }: { theme: string }) {
  const { user } = useAuth();

  const [poster, setPoster] = useState<PosterConfig | null>(null);
  const [posterSlide, setPosterSlide] = useState(0);
  const [posterPaused, setPosterPaused] = useState(false);

  useEffect(() => { let active = true; api<PosterConfig>('/api/v1/poster').then(value => { if (active) { setPoster(value); setPosterSlide(0); } }).catch(() => { if (active) setPoster(null); }); return () => { active = false; }; }, []);
  const posterCards = poster?.cards?.length ? poster.cards : DEFAULT_POSTER_CARDS;
  const safePosterSlide = posterCards.length ? posterSlide % posterCards.length : 0;
  useEffect(() => {
    if (posterPaused || window.matchMedia('(prefers-reduced-motion: reduce)').matches || posterCards.length < 2) return;
    const delay = (Math.max(1, posterCards[safePosterSlide]?.duration_seconds || 8) + (poster?.transition_seconds || .75)) * 1000;
    const timer = window.setTimeout(() => setPosterSlide(index => (index + 1) % posterCards.length), delay);
    return () => window.clearTimeout(timer);
  }, [posterCards, poster?.transition_seconds, safePosterSlide, posterPaused]);
  const catalog = useSourceVariableCatalog();
  const pinKey = pinStorageKey(user?.id);
  const [pins, setPins] = useState<string[]>(() => readPinnedIds(pinKey));
  const [entries, setEntries] = useState<Entry[] | null>(null);
  const [liveIds, setLiveIds] = useState<string[]>([]);
  const [mapModalOpen, setMapModalOpen] = useState(false);
  const [mapSearch, setMapSearch] = useState('');
  const [displayFrequency, setDisplayFrequency] = useState<DisplayFrequency>('hourly');


  const [selected, setSelected] = useState('');
  const [variable, setVariable] = useState('');
  const [series, setSeries] = useState<Series | null>(null);
  const [error, setError] = useState('');
  const [seriesError, setSeriesError] = useState('');
  useEffect(() => {
    const syncPins = () => setPins(readPinnedIds(pinKey));
    syncPins();
    window.addEventListener('weatherhub:pins-changed', syncPins);
    window.addEventListener('storage', syncPins);
    return () => { window.removeEventListener('weatherhub:pins-changed', syncPins); window.removeEventListener('storage', syncPins); };
  }, [pinKey]);
  const [availability, setAvailability] = useState<string[] | null>(null);
  const [availabilityLoading, setAvailabilityLoading] = useState(false);

  const [loading, setLoading] = useState(false);
  useEffect(() => {
    setEntries(null); setSelected(''); setSeries(null); setError(''); setLiveIds([]);
    if (!user) return;
    let active = true;
    api<{ schedules: { collection_id: string; enabled: boolean }[] }>('/api/v1/collections/live', { passive: true })
      .then(res => (res.schedules || []).filter(s => s.enabled).map(s => String(s.collection_id)))
      .catch(() => [] as string[])
      .then(activeLive => {
        if (!active) return;
        setLiveIds(activeLive);
        const prioritized = prioritizeCollectionIds(pins, activeLive);
        const p = new URLSearchParams({ limit: '500' });
        prioritized.slice(0, MAX_HOME_PINS).forEach(id => p.append('pinned_ids', id));
        return api<{ collections: Entry[] }>(`/api/v1/collections?${p}`, { passive: true }).then(result => {
          if (!active) return;
          const completed = result.collections.filter(e => ['complete', 'completed', 'partial'].includes(e.status));
          const ordered = sortCollectionsByPriority(completed, pins, activeLive);
          setEntries(ordered);
          setSelected(ordered[0]?.id || '');
        });
      })
      .catch(e => { if (active) { setError(e instanceof Error ? e.message : String(e)); setEntries([]); } });
    return () => { active = false; };
  }, [user, pins]);
  const list = user ? entries || [] : [demo];
  const quickList = list.slice(0, MAX_HOME_PINS);
  const entry = list.find(e => e.id === (user ? selected : 'demo'));
  const candidates = entry ? uniqueVariables(entry) : [];
  const end = entry ? Date.parse(entry.metadata.requested_end) : NaN;
  const start = entry ? Math.max(Date.parse(entry.metadata.requested_start), end - 167 * 3600000) : NaN;
  const previewRange = Number.isFinite(start) && Number.isFinite(end) ? { start: new Date(start).toISOString(), end: new Date(end).toISOString() } : null;
  const available = user ? availability || [] : candidates;
  const current = available.includes(variable) ? variable : available[0] || '';
  const currentMeta = variableMeta(current, catalog);
  const candidateKey = candidates.join('|');

  useEffect(() => {
    setAvailability(null); setAvailabilityLoading(false);
    if (!user || !entry || !candidates.length) return;
    const grid = entry.grids?.[0];
    if (!grid) { setAvailability([]); return; }
    let active = true;
    setAvailabilityLoading(true);
    const qRange = previewRange;
    Promise.allSettled(candidates.map(candidate => {
      const q = new URLSearchParams({ variable: candidate, latitude: String(grid.latitude), longitude: String(grid.longitude), frequency: 'hourly', aggregation: 'auto' });
      if (qRange) { q.set('start', qRange.start); q.set('end', qRange.end); }
      return api<Series>(`/api/v1/collections/${encodeURIComponent(entry.id)}/timeseries?${q}`, { passive: true });
    })).then(outcomes => {
      if (!active) return;
      setAvailability(outcomes.flatMap((outcome, index) => outcome.status === 'fulfilled' && hasNumericData(outcome.value.data) ? [candidates[index]] : []));
    }).finally(() => { if (active) setAvailabilityLoading(false); });
    return () => { active = false; };
  }, [user, entry?.id, candidateKey, previewRange?.start, previewRange?.end]);

  useEffect(() => {
    setSeries(null); setSeriesError(''); setLoading(false);
    if (!entry || !current) return;
    if (!user) { setSeries(aggregateDemoSeries(demoSeries(current), displayFrequency)); return; }
    const grid = entry.grids?.[0];
    if (!grid) { setSeriesError('Bộ dữ liệu chưa có điểm lưới để xem.'); return; }
    let active = true; setLoading(true);
    const operation = displayFrequency === 'hourly' ? 'timeseries' : 'aggregate';
    const q = new URLSearchParams({ variable: current, latitude: String(grid.latitude), longitude: String(grid.longitude), frequency: displayFrequency, aggregation: 'auto' });
    if (previewRange) { q.set('start', previewRange.start); q.set('end', previewRange.end); }
    api<Series>(`/api/v1/collections/${encodeURIComponent(entry.id)}/${operation}?${q}`, { passive: true }).then(result => { if (active) setSeries(result); }).catch(e => { if (active) setSeriesError(e instanceof Error ? e.message : String(e)); }).finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [user, entry?.id, current, displayFrequency, previewRange?.start, previewRange?.end]);
  const quickVariables = ['temperature', 'precipitation', 'cloud'].map(group => available.find(v => variableMeta(v, catalog).group === group)).filter((value): value is string => Boolean(value));
  const otherVariables = available.filter(value => !quickVariables.includes(value));
  const grid = entry?.grids?.[0];
  const chartQuery = new URLSearchParams();

  const displaySeries = !user && current ? aggregateDemoSeries(demoSeries(current), displayFrequency) : series;
  const chartPoints = currentMeta.chart === 'direction' ? splitDirectionJumps(displaySeries?.data || []) : (displaySeries?.data || []);
  const axisTicks = buildAxisTicks(displaySeries?.data || [], displayFrequency, 7);
  if (user && entry && current && grid) { chartQuery.set('collection', entry.id); chartQuery.set('variable', current); chartQuery.set('grid', `${grid.latitude},${grid.longitude}`); chartQuery.set('frequency', displayFrequency); chartQuery.set('aggregation', 'auto'); if (previewRange) { chartQuery.set('start', localTime(previewRange.start).slice(0, 16)); chartQuery.set('end', localTime(previewRange.end).slice(0, 16)); } }
  const heroMode = theme === 'dark' ? 'dark' : 'light';
  const heroPosterUrl = resolvePosterAsset(
    heroMode === 'dark' ? poster?.dark_image_url : poster?.image_url,
    heroMode
  );
  const heroTransform = normalizeTransform(
    heroMode === 'dark' ? poster?.dark_transform : poster?.light_transform
  );
  const heroOverlay = posterOverlayGradient(heroMode);
  const previewLoading = Boolean((user && !entries) || loading || availabilityLoading);
  const pinSet = new Set(pins);
  const liveSet = new Set(liveIds);
  const mapMarkers = list
    .filter(e => e.grids?.[0])
    .map(e => ({
      id: e.id,
      label: formatCollectionTitle(e),
      subtitle: `${format(e.metadata.requested_start)} – ${format(e.metadata.requested_end)}`,
      latitude: e.grids[0].latitude,
      longitude: e.grids[0].longitude,
      pinned: pinSet.has(e.id) || liveSet.has(e.id),
    }));
  const normalizedMapSearch = mapSearch.trim().toLocaleLowerCase();
  const filteredModalStations = normalizedMapSearch
    ? list.filter(e => formatCollectionTitle(e).toLocaleLowerCase().includes(normalizedMapSearch))
    : list;
  const viewingOutsideQuick = Boolean(entry && !quickList.some(e => e.id === entry.id));
  const showForecast = Boolean(user && entry && grid);
  return <div className="home-page">
      <section
        className={`home-hero ${heroMode === 'dark' ? 'home-hero-dark' : 'home-hero-light'}${posterPaused ? ' poster-paused' : ''}`}
        onMouseEnter={() => setPosterPaused(true)}
        onMouseLeave={() => setPosterPaused(false)}
      >
        <div className="home-hero-media" aria-hidden="true">
          <img className="home-hero-img" src={heroPosterUrl} alt="" style={posterImageStyle(heroTransform)} />
          <div className="home-hero-scrim" style={{ backgroundImage: heroOverlay }} />
        </div>
        <div className="home-hero-content"><div key={posterCards[safePosterSlide]?.id || 'poster'} className="home-hero-copy poster-copy"><h1>{posterCards[safePosterSlide]?.title || ''}</h1><p>{posterCards[safePosterSlide]?.subtitle || ''}</p></div><div className="toolbar"><a className="button" href="/collect">Bắt đầu thu thập</a><a className="button home-hero-secondary" href="/library">Mở kho dữ liệu</a></div></div>
      </section>
    <div className={`home-columns${showForecast ? '' : ' no-forecast'}`}>
      <section className="panel home-preview">
        <div className="home-heading">
          <div>
            <h2>Biểu đồ xem nhanh</h2>
            <p className="muted home-preview-sub">Chọn địa điểm đã lưu để xem nhanh chuỗi thời gian lịch sử và dự báo 7 ngày</p>
          </div>
          <a className="button" href={user ? `/charts?${chartQuery}` : '/login'}>Mở trong Biểu đồ</a>
        </div>

        {!user && <p><span className="badge">Chế độ xem thử · Dữ liệu demo giả lập</span></p>}

        <div className="home-locations-bar">
          <div className="home-locations-head">
            <span className="home-locations-label">
              <MapPin size={14} aria-hidden="true" />
              <span>Địa điểm đã ghim</span>
              {quickList.length > 0 && <span className="badge">{quickList.length}</span>}
            </span>
            {mapMarkers.length > 0 && (
              <button
                type="button"
                className="button secondary home-map-open-btn"
                aria-haspopup="dialog"
                onClick={() => { setMapSearch(''); setMapModalOpen(true); }}
              >
                <MapIcon size={14} aria-hidden="true" />
                <span>Bản đồ tất cả trạm ({mapMarkers.length})</span>
              </button>
            )}
          </div>

          <ErrorMessage error={error}/>
          {user && !entries ? (
            <CardListSkeleton count={3} label="Đang tải địa điểm gần đây…" />
          ) : user && entries && !entries.length && !error ? (
            <p className="empty">Chưa có bộ dữ liệu đã lưu. <a href="/collect">Thu thập bộ đầu tiên</a></p>
          ) : (
            <>
              <div className="home-locations-grid" role="list" aria-label="Danh sách địa điểm đã ghim">
                {quickList.map(e => {
                  const count = e.summary?.expected_count;
                  const have = e.summary?.available_count;
                  const pct = count ? Math.round((100 * have) / count) : null;
                  const isSelected = e.id === entry?.id;
                  return (
                    <button
                      type="button"
                      role="listitem"
                      key={e.id}
                      className="home-loc-chip"
                      title={formatCollectionTitle(e)}
                      aria-pressed={isSelected}
                      onClick={() => { setSelected(e.id); setVariable(''); }}
                    >
                      <div className="home-loc-chip-top">
                        <strong>{formatCollectionTitle(e)}</strong>
                      </div>
                      <div className="home-loc-chip-meta">
                        <span
                          className="home-loc-dates"
                          title={!user ? undefined : `${format(e.metadata.requested_start).slice(6)} → ${format(e.metadata.requested_end).slice(6)}`}
                        >
                          {!user ? '10.78, 106.70 · Demo' : formatChipDateRange(e.metadata.requested_start, e.metadata.requested_end)}
                        </span>
                        <span className="home-loc-badges">
                          {liveSet.has(e.id) && <span className="home-loc-live" title="Đang bật tự động cập nhật">Tự động</span>}
                          {pct != null && (
                            <span className={`home-loc-pct${pct >= 99 ? ' ok' : ''}`}>{pct}%</span>
                          )}
                        </span>
                      </div>
                    </button>
                  );
                })}
              </div>
              {viewingOutsideQuick && entry && (
                <div className="home-map-active-banner">
                  <span>Đang xem trạm từ bản đồ: <strong>{formatCollectionTitle(entry)}</strong></span>
                  <button
                    type="button"
                    className="text-button"
                    onClick={() => { if (quickList[0]) { setSelected(quickList[0].id); setVariable(''); } }}
                  >
                    Về trạm ưu tiên
                  </button>
                </div>
              )}
            </>
          )}
          {!user && <a className="button secondary home-login" href="/login">Đăng nhập để thu thập &amp; lưu dữ liệu riêng</a>}
        </div>

        {entry && (
          <div className="home-chart-section">
            <div className="home-series-meta">
              <h3>{currentMeta.label}{currentMeta.unit ? ` (${currentMeta.unit})` : ''} · {formatCollectionTitle(entry)}</h3>
              <p className="muted">{format(previewRange?.start)} – {format(previewRange?.end)}{entry.metadata.source === 'mock' ? ' · Giả lập' : ''}</p>
            </div>
            <div className="home-controls-row">
              <div className="home-control-group">
                <span className="home-control-label">Biến khí hậu</span>
                <div className="home-pills home-variable-pills" aria-label="Biến khí hậu">
                  {quickVariables.map(v => {
                    const meta = variableMeta(v, catalog);
                    return <button key={v} type="button" aria-pressed={v === current} title={`${meta.label}${meta.unit ? ` (${meta.unit})` : ''}`} onClick={() => setVariable(v)}>{meta.shortLabel}</button>;
                  })}
                  {otherVariables.length > 0 && <OtherVariablePicker options={otherVariables} current={current} catalog={catalog} onSelect={v => setVariable(v)} />}
                </div>
              </div>
              <div className="home-control-group">
                <span className="home-control-label">Hiển thị</span>
                <div className="home-pills home-frequency-pills" aria-label="Chu kỳ hiển thị">
                  {([['hourly', 'Theo giờ'], ['daily', 'Theo ngày'], ['monthly', 'Theo tháng']] as const).map(([value, text]) => (
                    <button key={value} type="button" aria-pressed={displayFrequency === value} onClick={() => setDisplayFrequency(value)}>{text}</button>
                  ))}
                </div>
              </div>
            </div>
          </div>
        )}

        <ErrorMessage error={seriesError}/>
        <div className="home-plot-wrap">
          {previewLoading ? <ChartSkeleton height={304} label="Đang tải biểu đồ xem nhanh…" />
            : displaySeries?.data?.length ? <Plot className="home-plot" data={[{ x: chartPoints.map(p => formatPlotTime(p.time, displayFrequency)), y: chartPoints.map(p => p.value), type: currentMeta.chart === 'bar' ? 'bar' : 'scatter', ...(currentMeta.chart === 'bar' ? {} : { mode: 'lines' }), name: currentMeta.label, line: { color: theme === 'dark' ? '#60A5FA' : '#0F766E', width: 2 }, marker: { color: theme === 'dark' ? '#60A5FA' : '#0F766E' }, connectgaps: false, hovertemplate: `%{x}<br>%{y:.2f} ${currentMeta.unit}<extra>${currentMeta.label}</extra>` }]} layout={{ autosize: true, height: 304, margin: { t: 14, r: 16, b: 48, l: 62 }, xaxis: { type: 'category', automargin: true, ticks: 'outside', ticklen: 8, tickcolor: 'rgba(0,0,0,0)', title: { text: displayFrequency === 'hourly' ? 'Giờ' : displayFrequency === 'daily' ? 'Ngày' : 'Tháng', standoff: 8 }, tickmode: 'array' as const, tickvals: axisTicks.values, ticktext: axisTicks.text, tickangle: 0, gridcolor: theme === 'dark' ? '#253247' : '#e2ece8' }, yaxis: { ticks: 'outside', ticklen: 8, tickcolor: 'rgba(0,0,0,0)', title: { text: displaySeries.unit || '', standoff: 8 }, gridcolor: theme === 'dark' ? '#253247' : '#e2ece8' }, hovermode: 'x', font: { color: theme === 'dark' ? '#f1f5f9' : '#142e2a' }, paper_bgcolor: 'rgba(0,0,0,0)', plot_bgcolor: 'rgba(0,0,0,0)' }} useResizeHandler style={{ width: '100%' }} config={{ responsive: true, displayModeBar: false }} />
            : entry && !seriesError ? <p className="muted">Không có quan sát phù hợp.</p> : null}
          {user && entries && !entries.length && !error && <p className="muted">Chưa có dữ liệu để xem nhanh.</p>}
        </div>
      </section>

      {showForecast && entry && (
        <ForecastStrip
          enabled={showForecast}
          latitude={grid?.latitude}
          longitude={grid?.longitude}
          placeLabel={formatCollectionTitle(entry)}
        />
      )}
    </div>

    <DetailModal
      open={mapModalOpen}
      onClose={() => setMapModalOpen(false)}
      size="xl"
      ariaLabel="Bản đồ tất cả các trạm đang lưu trong kho dữ liệu"
      closeLabel="Đóng bản đồ trạm"
      header={(
        <div className="admin-user-title">
          <span className="confirm-icon tone-primary" aria-hidden="true"><MapIcon size={19} /></span>
          <div>
            <h2>Bản đồ tất cả trạm trong kho lưu trữ ({mapMarkers.length})</h2>
            <p className="muted">Bấm vào điểm ghim trên bản đồ hoặc chọn trạm trong danh sách để xem nhanh biểu đồ và dự báo 7 ngày.</p>
          </div>
        </div>
      )}
    >
      <div className="home-map-modal-grid">
        <div className="home-map-modal-canvas">
          <WeatherMap
            mode="markers"
            markers={mapMarkers}
            activeId={entry?.id}
            height={440}
            ariaLabel="Bản đồ tất cả các trạm đã lưu"
            onSelect={id => {
              setSelected(id);
              setVariable('');
              setMapModalOpen(false);
            }}
          />
          <div className="home-map-legend">
            <span><i className="legend-dot dot-active" /> Đang xem</span>
            <span><i className="legend-dot dot-pinned" /> Tự động / Đã ghim</span>
            <span><i className="legend-dot dot-saved" /> Đã lưu trong kho</span>
          </div>
        </div>

        <aside className="home-map-modal-list" aria-label="Danh sách tất cả trạm đã lưu">
          <div className="home-map-search">
            <Search size={14} aria-hidden="true" />
            <input
              type="search"
              value={mapSearch}
              placeholder="Tìm tên trạm / địa điểm…"
              aria-label="Tìm trạm trong kho lưu trữ"
              onChange={e => setMapSearch(e.target.value)}
            />
          </div>
          <div className="home-map-station-items" role="list">
            {filteredModalStations.length ? filteredModalStations.map(item => {
              const count = item.summary?.expected_count;
              const have = item.summary?.available_count;
              const pct = count ? Math.round((100 * have) / count) : null;
              const isSelected = item.id === entry?.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  role="listitem"
                  className="home-map-station-row"
                  aria-pressed={isSelected}
                  onClick={() => {
                    setSelected(item.id);
                    setVariable('');
                    setMapModalOpen(false);
                  }}
                >
                  <div className="home-loc-chip-top">
                    <strong>{formatCollectionTitle(item)}</strong>
                    <span className="home-loc-badges">
                      {liveSet.has(item.id) && <span className="home-loc-live">Tự động</span>}
                      {!liveSet.has(item.id) && pinSet.has(item.id) && <span className="badge">Đã ghim</span>}
                      {pct != null && <span className={`home-loc-pct${pct >= 99 ? ' ok' : ''}`}>{pct}%</span>}
                    </span>
                  </div>
                  <span className="home-loc-dates">
                    {format(item.metadata.requested_start).slice(6)} → {format(item.metadata.requested_end).slice(6)}
                    {item.grids?.[0] ? ` · ${item.grids[0].latitude.toFixed(2)}, ${item.grids[0].longitude.toFixed(2)}` : ''}
                  </span>
                </button>
              );
            }) : (
              <p className="empty">Không tìm thấy trạm phù hợp.</p>
            )}
          </div>
        </aside>
      </div>
    </DetailModal>
    <footer className="home-footer">
      <div className="home-footer-directory">
        <div><h3>Nguồn dữ liệu</h3><a href="https://open-meteo.com/en/docs/historical-forecast-api">Open-Meteo Historical Forecast</a><a href="https://open-meteo.com/en/docs/geocoding-api">Địa danh Open-Meteo</a></div>
        <div><h3>Biến khí tượng</h3><p>Nhiệt độ và điểm sương<br/>Lượng mưa<br/>Tốc độ và hướng gió<br/>Bức xạ và các biến của nguồn</p></div>
        <div><h3>Công cụ</h3><a href="/collect">Thu thập theo địa điểm</a><a href="/library">Kho dữ liệu đã lưu</a><a href="/charts">Phân tích bằng biểu đồ</a></div>
        <div><h3>Thông tin bộ dữ liệu</h3><p>Sản phẩm: GFS Global<br/>Tần suất: Hàng giờ<br/>Múi giờ: UTC+7<br/>Xuất bảng: CSV, Excel</p></div>
      </div>
      <div className="home-footer-notes"><section><h4>Vị trí và điểm lưới</h4><p>Tìm địa danh hoặc nhập tọa độ khi thu thập. Trong kho dữ liệu, bạn có thể xem điểm lưới của từng bộ.</p></section><section><h4>Đọc độ phủ dữ liệu</h4><p>Độ phủ cho biết số giờ có dữ liệu so với số giờ đã chọn. Xem thông tin này trước khi so sánh hai giai đoạn.</p></section></div>
      <div className="home-footer-base"><span><strong className="wordmark">Weather <span>Hub</span></strong> Thu thập và phân tích dữ liệu</span><span>Thời gian hiển thị theo giờ Việt Nam (UTC+7).</span></div>
    </footer>
  </div>;
}
function OtherVariablePicker({
  options,
  current,
  catalog,
  onSelect,
}: {
  options: string[];
  current: string;
  catalog: ReturnType<typeof useSourceVariableCatalog>;
  onSelect: (variable: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState('');
  const [pos, setPos] = useState<{ top: number; left: number; width: number }>({ top: 0, left: 0, width: 300 });
  const triggerRef = useRef<HTMLButtonElement | null>(null);
  const menuRef = useRef<HTMLDivElement | null>(null);

  const activeOther = options.includes(current) ? current : '';
  const activeMeta = activeOther ? variableMeta(activeOther, catalog) : null;

  function updatePosition() {
    const rect = triggerRef.current?.getBoundingClientRect();
    if (!rect) return;
    const width = Math.min(340, Math.max(270, window.innerWidth - 24));
    const left = Math.min(Math.max(12, rect.left), window.innerWidth - width - 12);
    const estHeight = Math.min(340, options.length * 42 + 64);
    const spaceBelow = window.innerHeight - rect.bottom - 12;
    const top = spaceBelow < estHeight && rect.top > estHeight
      ? Math.max(12, rect.top - estHeight - 6)
      : rect.bottom + 6;
    setPos({ top, left, width });
  }

  useEffect(() => {
    if (!open) return;
    updatePosition();
    const onPointerDown = (event: MouseEvent) => {
      const target = event.target as Node | null;
      if (triggerRef.current?.contains(target) || menuRef.current?.contains(target)) return;
      setOpen(false);
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setOpen(false);
        triggerRef.current?.focus();
      }
    };
    const onViewportChange = () => updatePosition();
    document.addEventListener('mousedown', onPointerDown);
    document.addEventListener('keydown', onKeyDown);
    window.addEventListener('resize', onViewportChange);
    window.addEventListener('scroll', onViewportChange, true);
    return () => {
      document.removeEventListener('mousedown', onPointerDown);
      document.removeEventListener('keydown', onKeyDown);
      window.removeEventListener('resize', onViewportChange);
      window.removeEventListener('scroll', onViewportChange, true);
    };
  }, [open, options.length]);

  const normalizedQuery = query.trim().toLowerCase();
  const filtered = normalizedQuery
    ? options.filter(v => {
        const meta = variableMeta(v, catalog);
        return `${meta.label} ${meta.shortLabel} ${meta.unit} ${v}`.toLowerCase().includes(normalizedQuery);
      })
    : options;

  return (
    <>
      <button
        ref={triggerRef}
        type="button"
        className={`home-other-var-trigger${open ? ' open' : ''}`}
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-pressed={Boolean(activeOther)}
        title={activeMeta ? `${activeMeta.label}${activeMeta.unit ? ` (${activeMeta.unit})` : ''}` : 'Chọn biến khí hậu khác'}
        onClick={() => {
          setQuery('');
          setOpen(prev => !prev);
        }}
      >
        <span className="home-other-var-label">{activeMeta ? activeMeta.shortLabel : 'Biến khác'}</span>
        <ChevronDown size={15} className={`home-other-var-chevron${open ? ' open' : ''}`} aria-hidden="true" />
      </button>

      {open && createPortal(
        <div
          ref={menuRef}
          className="home-var-popover"
          role="dialog"
          aria-label="Chọn biến khí hậu khác"
          style={{ top: `${pos.top}px`, left: `${pos.left}px`, width: `${pos.width}px` }}
        >
          {options.length >= 6 && (
            <div className="home-var-search">
              <Search size={14} aria-hidden="true" />
              <input
                type="search"
                autoFocus
                placeholder="Tìm biến khí hậu…"
                aria-label="Tìm biến khí hậu"
                value={query}
                onChange={event => setQuery(event.target.value)}
              />
            </div>
          )}
          <div className="home-var-list" role="listbox" aria-label="Danh sách biến khí hậu khác">
            {filtered.length ? filtered.map(v => {
              const meta = variableMeta(v, catalog);
              const selected = v === current;
              return (
                <button
                  key={v}
                  type="button"
                  role="option"
                  aria-selected={selected}
                  className={`home-var-option${selected ? ' selected' : ''}`}
                  onClick={() => {
                    onSelect(v);
                    setOpen(false);
                  }}
                >
                  <span className="home-var-option-name">{meta.label}</span>
                  <span className="home-var-option-meta">
                    {meta.unit && <span className="home-var-unit">{meta.unit}</span>}
                    {selected && <Check size={14} className="home-var-check" aria-hidden="true" />}
                  </span>
                </button>
              );
            }) : (
              <p className="home-var-empty">Không tìm thấy biến phù hợp.</p>
            )}
          </div>
        </div>,
        document.body,
      )}
    </>
  );
}

function ErrorMessage({ error }: { error: string }) { return error ? <p className="error" role="alert">{error}</p> : null; }
