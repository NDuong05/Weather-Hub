import React, { useEffect, useRef, useState, useSyncExternalStore } from 'react';
import { Bookmark, BookmarkPlus, Check, ChevronDown, Download, SlidersHorizontal, Sparkles, Table2, X } from 'lucide-react';
import Plot from 'react-plotly.js';
import { api, download } from '../../api';
import CustomSelect from '../../CustomSelect';
import { ChartSkeleton, MetricsSkeleton } from '../../Skeleton';
import { toast } from '../../Toast';
import ClimateInsights from './ClimateInsights';
import DateTimeInput from './DateTimeInput';
import DerivedCharts from './DerivedCharts';
import { getEraChartState, openEraDrawer, setActiveEraChartTarget, subscribeEraChart } from './eraChartStore';
import { useSourceVariableCatalog } from './sourceVariables';
import TablePagination, { formatTableCellNumber } from './TablePagination';
import VariableChipPicker from './VariableChipPicker';
import { buildAxisTicks, formatCollectionTitle, formatPlotTime, formatUtc7, localTime, splitDirectionJumps, uniqueVariables, variableMeta } from './variableCatalog';
type Entry = { id: string; status: string; metadata: any; summary: any; variables: { variable: string }[]; grids: { latitude: number; longitude: number }[] };
type Filters = { collection: string; variables: string[]; grid: string; start: string; end: string; frequency: string; aggregation: string };
type ChartPreset = { id: number; name: string; config: Partial<Filters>; created_at: number };
const base = '/api/v1/collections';
const label = (v: string, catalog?: Record<string, ReturnType<typeof variableMeta>>) => variableMeta(v, catalog).label;
const message = (e: unknown) => e instanceof Error ? e.message : String(e);
const endpoint = (id: string) => `${base}/${encodeURIComponent(id)}`;
const request = (method: string, body?: unknown): RequestInit => ({ method, headers: { 'Content-Type': 'application/json' }, ...(body === undefined ? {} : { body: JSON.stringify(body) }) });
const title = (e: Entry) => formatCollectionTitle(e, { withDates: true });
const freqLabel = (f: string) => ({ hourly: 'Theo giờ', daily: 'Theo ngày', monthly: 'Theo tháng', yearly: 'Theo năm' }[f] || f);
const aggLabel = (a: string) => ({ auto: 'Tự động', mean: 'Trung bình', min: 'Nhỏ nhất', max: 'Lớn nhất', sum: 'Tổng' }[a] || a);
const formatGridLabel = (grid: string) => {
  const [lat, lon] = grid.split(',').map(Number);
  return Number.isFinite(lat) && Number.isFinite(lon) ? `${lat.toFixed(4)}, ${lon.toFixed(4)}` : grid;
};
const formatLocalInput = (value: string) => {
  if (!value) return '';
  const iso = /(?:Z|[+-]\d\d:\d\d)$/.test(value) ? value : `${value}:00+07:00`;
  return formatUtc7(iso);
};
const chartLink = (id: string) => `/charts?collection=${encodeURIComponent(id)}`;
function variables(e: Entry) {
  return uniqueVariables(e);
}
const ErrorMessage = ({ error }: { error: string }) => error ? <p className="error" role="alert">{error}</p> : null;
function readFilters(): Filters {
  const q = new URLSearchParams(window.location.search);
  try {
    const raw = q.get('chart_applied') || q.get('stored_applied');
    if (raw) {
      const saved = JSON.parse(raw);
      if (Array.isArray(saved) && typeof saved[0] === 'string' && saved[2] && typeof saved[2] === 'object') {
        const p = saved[2];
        const selected = Array.isArray(saved[4]) ? saved[4] : [p.variable];
        if (!selected.length || selected.some((v: unknown) => typeof v !== 'string' || !v) || !Number.isFinite(p.latitude) || !Number.isFinite(p.longitude)) throw new Error('Invalid saved filters');
        const local = (value: unknown) => {
          if (typeof value !== 'string' || !value) return '';
          const parsed = Date.parse(value);
          return Number.isFinite(parsed) ? new Date(parsed + 7 * 3600000).toISOString().slice(0, 16) : '';
        };
        return { collection: saved[0], variables: selected, grid: `${p.latitude},${p.longitude}`, start: local(p.start), end: local(p.end), frequency: p.frequency || 'hourly', aggregation: p.aggregation || 'auto' };
      }
    }
  } catch { /* Ignore malformed URL state. */ }
  return { collection: q.get('collection') || '', variables: q.getAll('variable'), grid: q.get('grid') || '', start: q.get('start') || '', end: q.get('end') || '', frequency: q.get('frequency') || 'hourly', aggregation: q.get('aggregation') || 'auto' };
}
function query(f: Filters, variable: string) {
  const [latitude, longitude] = f.grid.split(',');
  const q = new URLSearchParams({ variable, latitude, longitude, frequency: f.frequency, aggregation: f.aggregation });
  if (f.start) q.set('start', /(?:Z|[+-]\d\d:\d\d)$/.test(f.start) ? f.start : `${f.start}:00+07:00`);
  if (f.end) q.set('end', /(?:Z|[+-]\d\d:\d\d)$/.test(f.end) ? f.end : `${f.end}:00+07:00`);
  return q.toString();
}
function WeatherSeriesPlot({ result, catalog, theme }: { result: any; catalog: Record<string, ReturnType<typeof variableMeta>>; theme: string }) {
  const eraState = useSyncExternalStore(subscribeEraChart, getEraChartState, getEraChartState);
  const meta = variableMeta(result.selectedVariable, catalog);
  const source = result.data || [];
  const points = meta.chart === 'direction' ? splitDirectionJumps(source) : source;
  const unit = result.unit || meta.unit;
  const color = theme === 'dark' ? '#60A5FA' : '#0F766E';

  const frequency = result.frequency === 'monthly' ? 'monthly' : result.frequency === 'daily' ? 'daily' : 'hourly';
  const axisTicks = buildAxisTicks(source, frequency, 8);
  const anomalies = eraState.showAnomalies ? (eraState.anomaliesByVariable[result.selectedVariable] || []) : [];
  const traces: any[] = [{
    x: points.map((p: any) => formatPlotTime(p.time, frequency)),
    y: points.map((p: any) => p.value),
    type: meta.chart === 'bar' ? 'bar' : 'scatter',
    ...(meta.chart === 'bar' ? {} : { mode: 'lines' }),
    name: meta.label,
    line: { color, width: 2 },
    marker: { color },
    connectgaps: false,
    hovertemplate: `%{x}<br>%{y:.2f} ${unit}<extra>${meta.label}</extra>`,
  }];
  if (anomalies.length > 0) {
    traces.push({
      x: anomalies.map(a => formatPlotTime(a.time_iso, frequency)),
      y: anomalies.map(a => a.value),
      customdata: anomalies.map(a => a.reason_vi),
      type: 'scatter',
      mode: 'markers',
      name: 'Bất thường (ERA)',
      marker: {
        color: '#ef4444',
        size: 10,
        symbol: 'circle',
        line: { color: '#ffffff', width: 2 },
      },
      hovertemplate: `%{x}<br><b>%{y:.2f} ${unit}</b><br>%{customdata}<extra>ERA Bất thường</extra>`,
    });
  }
  return <Plot className="weather-plot" data={traces} layout={{ autosize: true, showlegend: anomalies.length > 0, legend: { orientation: 'h', y: 1.12, x: 0 }, xaxis: { type: 'category', automargin: true, ticks: 'outside', ticklen: 8, tickcolor: 'rgba(0,0,0,0)', title: { text: 'Thời gian', standoff: 12 }, tickmode: 'array', tickvals: axisTicks.values, ticktext: axisTicks.text, tickangle: 0, gridcolor: theme === 'dark' ? '#253247' : '#e2ece8' }, yaxis: { ticks: 'outside', ticklen: 8, tickcolor: 'rgba(0,0,0,0)', title: { text: unit, standoff: 10 }, gridcolor: theme === 'dark' ? '#253247' : '#e2ece8', zeroline: true, zerolinecolor: theme === 'dark' ? '#475569' : '#94a3b8', zerolinewidth: 1, ...(meta.chart === 'direction' ? { range: [0, 360], dtick: 90 } : {}) }, margin: { t: anomalies.length > 0 ? 34 : 20, r: 20, b: 60, l: 74 }, hovermode: 'x', font: { color: theme === 'dark' ? '#f1f5f9' : '#142e2a' }, paper_bgcolor: 'rgba(0,0,0,0)', plot_bgcolor: 'rgba(0,0,0,0)' }} useResizeHandler style={{ width: '100%', display: 'block' }} config={{ responsive: true }} />;
}

function Analysis({ filters, catalog }: { filters: Filters; catalog: Record<string, ReturnType<typeof variableMeta>> }) {
  const [data, setData] = useState<any[]>([]);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  async function load() {
    setBusy(true); setError('');
    const outcomes = await Promise.allSettled(filters.variables.map(async variable => {
      const stats = await api<any>(`${endpoint(filters.collection)}/statistics?${query(filters, variable)}`);
      if (!variable.startsWith('wind_direction')) {
        try { stats.trend = await api<any>(`${endpoint(filters.collection)}/trend?${query(filters, variable)}`); }
        catch (e) { stats.trendError = message(e); }
      }
      return stats;
    }));
    setData(outcomes.flatMap((item, index) => item.status === 'fulfilled' ? [{ ...item.value, variable: filters.variables[index] }] : []));
    setError(outcomes.flatMap((item, index) => item.status === 'rejected' ? [`${label(filters.variables[index], catalog)}: ${message(item.reason)}`] : []).join('; '));
    setBusy(false);
  }
  const exportExcel = () => {
    const params = new URLSearchParams();
    filters.variables.forEach(variable => params.append('variables', variable));
    const [latitude, longitude] = filters.grid.split(',');
    params.set('latitude', latitude); params.set('longitude', longitude);
    const range = new URLSearchParams(query(filters, filters.variables[0]));
    for (const key of ['start', 'end']) if (range.has(key)) params.set(key, range.get(key)!);
    download(`${endpoint(filters.collection)}/export.xlsx?${params}`, 'du-lieu.xlsx')
      .then(() => toast.success('Đang tải tệp Excel (du-lieu.xlsx).'))
      .catch(e => toast.error(message(e)));
  };
  return <section className="panel">
    <div className="section-heading">
      <div>
        <h2>Thống kê và xu hướng</h2>
        <p className="muted">Tính các chỉ số tổng hợp và hệ số xu hướng cho các biến đang chọn.</p>
      </div>
      <div className="toolbar">
        <button className="button" disabled={busy} onClick={load}>{busy ? 'Đang tải thống kê…' : 'Xem thống kê'}</button>
        <button className="button secondary" onClick={exportExcel}><Download size={15} aria-hidden="true" /><span>Tải Excel dữ liệu gốc</span></button>
      </div>
    </div>
    <ErrorMessage error={error}/>
    {busy && <MetricsSkeleton count={4} label="Đang tính thống kê và xu hướng…" />}
    {!busy && data.length > 0 && <div className="stack analysis-grid">{data.map(row => {
      const unit = row.unit ? ` ${row.unit}` : '';
      const dirText = row.trend ? (({ increasing: 'Tăng', decreasing: 'Giảm', stable: 'Ổn định' } as Record<string, string>)[row.trend.direction] || row.trend.direction) : '';
      const dirTone = row.trend?.direction === 'increasing' ? 'success' : row.trend?.direction === 'decreasing' ? 'danger' : 'muted';
      return <article className="inset analysis-card" key={row.variable}>
        <div className="section-heading">
          <h3>{label(row.variable, catalog)}{row.unit ? ` (${row.unit})` : ''}</h3>
          {row.trend && <span className={`status-badge ${dirTone}`}>Xu hướng: {dirText} ({row.trend.slope})</span>}
        </div>
        <dl className="metrics">
          <div><dt>Trung bình</dt><dd>{row.mean != null ? `${row.mean}${unit}` : '—'}</dd></div>
          <div><dt>Nhỏ nhất</dt><dd>{row.min != null ? `${row.min}${unit}` : '—'}</dd></div>
          <div><dt>Lớn nhất</dt><dd>{row.max != null ? `${row.max}${unit}` : '—'}</dd></div>
          <div><dt>Số mẫu</dt><dd>{row.count != null ? row.count.toLocaleString('vi-VN') : '—'}</dd></div>
        </dl>
        {row.complete === false && <p className="muted analysis-note">Dữ liệu chưa đầy đủ: {row.available_count}/{row.expected_count} quan sát.</p>}
        {row.trendError && <p className="muted analysis-note">Không tính được xu hướng: {row.trendError}</p>}
      </article>;
    })}</div>}
  </section>;
}
function Charts({ theme }: { theme: string }) {
  const catalog = useSourceVariableCatalog();
  const label = (variable: string) => variableMeta(variable, catalog).label;
  const [entries, setEntries] = useState<Entry[]>([]); const [draft, setDraft] = useState<Filters>(readFilters); const [applied, setApplied] = useState<Filters | null>(null); const [resolved, setResolved] = useState<{ filters: Filters; series: any[] } | null>(null); const [error, setError] = useState(''); const [loading, setLoading] = useState(false);
  const initialized = useRef(false);
  const [filtersOpen, setFiltersOpen] = useState(true);
  const [presets, setPresets] = useState<ChartPreset[]>([]);
  const [savingPreset, setSavingPreset] = useState(false);
  const [presetName, setPresetName] = useState('');
  const [presetBusy, setPresetBusy] = useState(false);
  const loadPresets = () => {
    api<{ presets: ChartPreset[] }>('/api/v1/chart-presets', { passive: true })
      .then(res => setPresets(res.presets || []))
      .catch(() => {});
  };
  useEffect(() => { loadPresets(); }, []);
  const [catalogLoading, setCatalogLoading] = useState(true);
  const [catalogError, setCatalogError] = useState('');
  useEffect(() => {
    api<{ collections: Entry[] }>(`${base}?limit=500`).then(r => setEntries(r.collections)).catch(e => setCatalogError(message(e))).finally(() => setCatalogLoading(false));
  }, []);
  useEffect(() => {
    if (!draft.collection) return;
    let active = true;
    api<Entry>(endpoint(draft.collection)).then(detail => {
      if (!active) return;
      setEntries(current => current.some(e => e.id === detail.id)
        ? current.map(e => e.id === detail.id ? detail : e)
        : [...current, detail]);
      const restored = readFilters();
      const urlParams = new URLSearchParams(window.location.search);
      const shouldRestoreAuto = Boolean(restored.variables.length || urlParams.get('autoApply') === '1' || urlParams.get('chart_applied'));
      if (shouldRestoreAuto && restored.collection === detail.id && restored.variables.length && restored.grid) {
        setApplied(current => current || restored);
        setFiltersOpen(false);
      }
      const detailVars = variables(detail);
      setDraft(current => {
        if (current.collection !== detail.id) return current;
        const validGrid = detail.grids.some(g => `${g.latitude},${g.longitude}` === current.grid)
          ? current.grid
          : (detail.grids[0] ? `${detail.grids[0].latitude},${detail.grids[0].longitude}` : '');
        const validVars = current.variables.filter(v => detailVars.includes(v));
        return {
          ...current,
          grid: validGrid,
          variables: validVars.length ? validVars : detailVars.slice(0, 1),
        };
      });
    }).catch(e => { if (active) setError(message(e)); });
    return () => { active = false; };
  }, [draft.collection]);
  useEffect(() => {
    if (!entries.length || initialized.current) return;
    initialized.current = true;
    const initial = readFilters(); const entry = entries.find(e => e.id === initial.collection) || entries[0];
    if (!entry) return;
    const available = variables(entry); const grid = initial.grid || (entry.grids[0] ? `${entry.grids[0].latitude},${entry.grids[0].longitude}` : '');
    const urlParams = new URLSearchParams(window.location.search);
    const shouldAutoApply = Boolean(initial.variables.length || urlParams.get('autoApply') === '1' || urlParams.get('chart_applied'));
    const f = { ...initial, collection: entry.id, grid, variables: initial.variables.filter(v => available.includes(v)) };
    if (!f.variables.length && available.length) f.variables = [available[0]];
    setDraft(f);
    if (shouldAutoApply && initial.collection && f.variables.length && grid) {
      setApplied(f);
      setFiltersOpen(false);
    } else {
      setFiltersOpen(true);
    }
  }, [entries, applied]);
  useEffect(() => {
    if (!applied) return; let active = true; setLoading(true); setError('');
    Promise.allSettled(applied.variables.map(v => api<any>(`${endpoint(applied.collection)}/${applied.frequency === 'hourly' ? 'timeseries' : 'aggregate'}?${query(applied, v)}`, { passive: true }))).then(outcomes => {
      if (!active) return;
      setResolved({ filters: applied, series: outcomes.map((outcome, index) => outcome.status === 'fulfilled' ? { ...outcome.value, selectedVariable: applied.variables[index] } : null).filter(Boolean) });
      const failures = outcomes.flatMap((outcome, index) => outcome.status === 'rejected' ? [`${label(applied.variables[index])}: ${message(outcome.reason)}`] : []);
      setError(failures.join('; '));
    }).finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [applied]);
  const entry = entries.find(e => e.id === draft.collection);
  useEffect(() => {
    if (!applied) return;
    const timer = window.setInterval(() => {
      api<any>(`${endpoint(applied.collection)}/live`, { passive: true }).then(live => {
        if (live.enabled) setApplied(current => current ? { ...current } : current);
      }).catch(() => {});
    }, 60000);
    return () => window.clearInterval(timer);
  }, [applied?.collection]);
  function selectCollection(id: string) { const e = entries.find(item => item.id === id); setDraft(f => ({ ...f, collection: id, variables: e ? variables(e).slice(0, 1) : [], grid: e?.grids[0] ? `${e.grids[0].latitude},${e.grids[0].longitude}` : '', start: '', end: '' })); }
  function applyFilters(next: Filters) {
    const q = new URLSearchParams(window.location.search); ['collection','variable','grid','start','end','frequency','aggregation'].forEach(k => q.delete(k));
    q.set('collection', next.collection); next.variables.forEach(v => q.append('variable', v)); q.set('grid', next.grid); if (next.start) q.set('start', next.start); if (next.end) q.set('end', next.end); q.set('frequency', next.frequency); q.set('aggregation', next.aggregation);
    const [latitude, longitude] = next.grid.split(',').map(Number);
    const metadata = entries.find(e => e.id === next.collection)?.metadata;
    const start = next.start ? `${next.start}:00+07:00` : metadata?.requested_start;
    const end = next.end ? `${next.end}:00+07:00` : metadata?.requested_end;
    const params = { variable: next.variables[0], latitude, longitude, start, end, frequency: next.frequency, aggregation: next.aggregation };
    q.set('chart_applied', JSON.stringify([next.collection, 'Chuỗi thời gian', params, next.frequency === 'hourly' ? 'timeseries' : 'aggregate', next.variables]));
    q.delete('stored_applied');
    window.history.replaceState(null, '', `${window.location.pathname}?${q}${window.location.hash}`);
    setApplied({ ...next, variables: [...next.variables] });
    setFiltersOpen(false);
    setSavingPreset(false);
  }
  function submit(e: React.FormEvent) {
    e.preventDefault();
    if (draft.start && draft.end && draft.start > draft.end) {
      toast.warning('Thời điểm bắt đầu phải trước hoặc bằng thời điểm kết thúc.'); return;
    }
    if (!draft.variables.length || !draft.grid) {
      toast.warning('Chọn ít nhất 1 biến khí hậu và điểm lưới có dữ liệu.'); return;
    }
    applyFilters(draft);
  }
  async function saveCurrentPreset(event: React.FormEvent) {
    event.preventDefault();
    const target = applied ?? draft;
    const cleanName = presetName.trim();
    if (!cleanName || !target.collection || !target.variables.length) return;
    setPresetBusy(true);
    try {
      await api('/api/v1/chart-presets', request('POST', { name: cleanName, config: target }));
      toast.success(`Đã lưu góc nhìn «${cleanName}».`);
      setPresetName('');
      setSavingPreset(false);
      loadPresets();
    } catch (e) {
      toast.error(message(e));
    } finally {
      setPresetBusy(false);
    }
  }
  function loadPreset(preset: ChartPreset) {
    const cfg = preset.config || {};
    const targetEntry = entries.find(item => item.id === cfg.collection);
    if (!targetEntry) {
      toast.warning('Bộ dữ liệu của góc nhìn này không còn tồn tại trong kho.');
      return;
    }
    const availableVars = variables(targetEntry);
    const vars = Array.isArray(cfg.variables) ? cfg.variables.filter(v => availableVars.includes(v)) : [];
    const next: Filters = {
      collection: targetEntry.id,
      grid: cfg.grid || (targetEntry.grids[0] ? `${targetEntry.grids[0].latitude},${targetEntry.grids[0].longitude}` : ''),
      variables: vars.length ? vars : availableVars.slice(0, 1),
      start: cfg.start || '',
      end: cfg.end || '',
      frequency: cfg.frequency || 'hourly',
      aggregation: cfg.aggregation || 'auto',
    };
    setDraft(next);
    if (next.grid && next.variables.length) {
      applyFilters(next);
      toast.info(`Đã mở góc nhìn «${preset.name}».`);
    }
  }
  async function removePreset(preset: ChartPreset) {
    try {
      await api(`/api/v1/chart-presets/${preset.id}`, { method: 'DELETE' });
      setPresets(prev => prev.filter(item => item.id !== preset.id));
      toast.info(`Đã xóa góc nhìn «${preset.name}».`);
    } catch (e) {
      toast.error(message(e));
    }
  }
  const filterKey = JSON.stringify(applied);
  const shown = resolved && JSON.stringify(resolved.filters) === filterKey ? resolved : null;
  const dirty = applied && JSON.stringify(draft) !== filterKey;
  const invalidRange = Boolean(draft.start && draft.end && draft.start > draft.end);
  const entryVariables = entry ? variables(entry) : [];
  const appliedEntry = applied ? entries.find(item => item.id === applied.collection) : undefined;
  const appliedTitle = appliedEntry ? formatCollectionTitle(appliedEntry) : (applied?.collection || '');
  useEffect(() => {
    if (!shown || !shown.series.length) {
      setActiveEraChartTarget(null);
      return;
    }
    const primaryVar = shown.series[0].selectedVariable;
    setActiveEraChartTarget({
      collectionId: shown.filters.collection,
      variable: primaryVar,
      variableLabel: label(primaryVar),
      grid: shown.filters.grid,
      start: shown.filters.start,
      end: shown.filters.end,
      frequency: shown.filters.frequency,
      aggregation: shown.filters.aggregation,
      placeTitle: appliedTitle,
    });
  }, [shown, appliedTitle, catalog]);
  useEffect(() => () => setActiveEraChartTarget(null), []);
  return <>
    <section className="panel chart-filter-panel">
      <div className="filter-toggle-bar">
        <div className="filter-toggle-heading">
          <div className="filter-toggle-title-row">
            <SlidersHorizontal size={17} className="filter-title-icon" aria-hidden="true" />
            <h2>Bộ lọc biểu đồ</h2>
            {!filtersOpen && (
              <div className="detail-badges">
                <span className="badge">{draft.variables.length} biến</span>
                <span className="badge">{freqLabel(draft.frequency)}</span>
                <span className="badge">{aggLabel(draft.aggregation)}</span>
                {dirty && <span className="status-badge warning">Chưa áp dụng</span>}
              </div>
            )}
          </div>
          {filtersOpen && <p className="muted">Chọn bộ dữ liệu, biến khí hậu và chu kỳ tổng hợp rồi nhấn Áp dụng.</p>}
        </div>
        <div className="toolbar">
          {Boolean(draft.collection && draft.variables.length) && (
            <button
              type="button"
              className="button secondary"
              aria-expanded={savingPreset}
              onClick={() => {
                setSavingPreset(v => !v);
                if (!savingPreset && entry) {
                  setPresetName(`${formatCollectionTitle(entry)} · ${freqLabel((applied ?? draft).frequency)}`);
                }
              }}
            >
              <BookmarkPlus size={15} aria-hidden="true" />
              <span>Lưu góc nhìn</span>
            </button>
          )}
          <button
            type="button"
            className="button secondary filter-toggle-btn"
            aria-expanded={filtersOpen}
            onClick={() => setFiltersOpen(open => !open)}
          >
            <span>{filtersOpen ? 'Thu gọn' : 'Tùy chỉnh bộ lọc'}</span>
            <ChevronDown size={15} className={`filter-chevron${filtersOpen ? ' open' : ''}`} aria-hidden="true" />
          </button>
        </div>
      </div>

      {savingPreset && (
        <form className="preset-save-bar" onSubmit={saveCurrentPreset}>
          <input
            value={presetName}
            maxLength={100}
            required
            placeholder="Đặt tên góc nhìn (vd: Nhiệt độ Đà Nẵng 7 ngày)…"
            aria-label="Tên góc nhìn biểu đồ"
            onChange={e => setPresetName(e.target.value)}
            autoFocus
          />
          <button className="button" type="submit" disabled={presetBusy || !presetName.trim()}>
            {presetBusy ? 'Đang lưu…' : 'Lưu'}
          </button>
          <button className="button secondary" type="button" onClick={() => setSavingPreset(false)}>Hủy</button>
        </form>
      )}

      {presets.length > 0 && (
        <div className="preset-strip" aria-label="Góc nhìn biểu đồ đã lưu">
          <span className="preset-strip-label"><Bookmark size={13} aria-hidden="true" /> Đã lưu:</span>
          <div className="preset-chips">
            {presets.map(preset => (
              <span className="preset-chip" key={preset.id}>
                <button type="button" className="preset-chip-open" onClick={() => loadPreset(preset)}>
                  {preset.name}
                </button>
                <button
                  type="button"
                  className="preset-chip-remove"
                  aria-label={`Xóa góc nhìn ${preset.name}`}
                  onClick={() => void removePreset(preset)}
                >
                  <X size={12} aria-hidden="true" />
                </button>
              </span>
            ))}
          </div>
        </div>
      )}

      {catalogLoading && <p role="status">Đang tải danh sách bộ dữ liệu…</p>}
      <ErrorMessage error={catalogError}/>
      {!catalogLoading && !catalogError && !entries.length && <p className="empty">Chưa có bộ dữ liệu. <a href="/collect">Thu thập dữ liệu</a></p>}

      {filtersOpen && (
        <form className="filter-form" onSubmit={submit}>
          <div className="filter-row-source">
            <label className="field">
              Bộ dữ liệu
              <CustomSelect
                ariaLabel="Bộ dữ liệu"
                value={draft.collection}
                placeholder="Chọn bộ dữ liệu"
                searchPlaceholder="Tìm bộ dữ liệu…"
                options={[
                  { value: '', label: 'Chọn bộ dữ liệu' },
                  ...entries.map(e => ({ value: e.id, label: title(e) })),
                ]}
                onChange={value => selectCollection(value)}
              />
            </label>
            <label className="field">
              Điểm lưới
              <CustomSelect
                ariaLabel="Điểm lưới"
                value={draft.grid}
                placeholder="Chọn điểm lưới"
                options={[
                  { value: '', label: 'Chọn điểm lưới' },
                  ...(entry?.grids.map(g => {
                    const key = `${g.latitude},${g.longitude}`;
                    return { value: key, label: `${g.latitude.toFixed(4)}, ${g.longitude.toFixed(4)}` };
                  }) ?? []),
                ]}
                onChange={value => setDraft(f => ({ ...f, grid: value }))}
              />
            </label>
          </div>

          <VariableChipPicker
            options={entryVariables}
            selected={draft.variables}
            getLabel={label}
            onChange={next => setDraft(f => ({ ...f, variables: next }))}
          />

          <div className="filter-row-4">
            <label className="field">
              Từ thời điểm
              <DateTimeInput ariaLabel="Từ thời điểm" value={draft.start} defaultHour="00:00" onChange={v => setDraft(f => ({ ...f, start: v }))} />
            </label>
            <label className="field">
              Đến thời điểm
              <DateTimeInput ariaLabel="Đến thời điểm" value={draft.end} defaultHour="23:00" onChange={v => setDraft(f => ({ ...f, end: v }))} />
            </label>
            <label className="field">
              Chu kỳ
              <CustomSelect
                ariaLabel="Chu kỳ"
                value={draft.frequency}
                options={[
                  { value: 'hourly', label: 'Theo giờ' },
                  { value: 'daily', label: 'Theo ngày' },
                  { value: 'monthly', label: 'Theo tháng' },
                  { value: 'yearly', label: 'Theo năm' },
                ]}
                onChange={value => setDraft(f => ({ ...f, frequency: value }))}
              />
            </label>
            <label className="field">
              Phép tổng hợp
              <CustomSelect
                ariaLabel="Phép tổng hợp"
                value={draft.aggregation}
                options={[
                  { value: 'auto', label: 'Tự động' },
                  { value: 'mean', label: 'Trung bình' },
                  { value: 'min', label: 'Nhỏ nhất' },
                  { value: 'max', label: 'Lớn nhất' },
                  { value: 'sum', label: 'Tổng' },
                ]}
                onChange={value => setDraft(f => ({ ...f, aggregation: value }))}
              />
            </label>
          </div>

          <div className="filter-footer">
            <span className={invalidRange ? 'error-inline' : 'muted'}>
              {invalidRange
                ? 'Thời điểm bắt đầu phải trước hoặc bằng thời điểm kết thúc.'
                : dirty
                  ? 'Có thay đổi chưa áp dụng. Biểu đồ hiện tại vẫn dùng bộ lọc trước đó.'
                  : !draft.variables.length
                    ? 'Chọn ít nhất 1 biến khí hậu để vẽ biểu đồ.'
                    : `Đã chọn ${draft.variables.length} biến · ${freqLabel(draft.frequency)} · ${aggLabel(draft.aggregation)}`}
            </span>
            <button className="button" disabled={!draft.collection || !draft.grid || !draft.variables.length || invalidRange}>
              <Check size={15} aria-hidden="true" />
              <span>Áp dụng bộ lọc</span>
            </button>
          </div>
        </form>
      )}
      <ErrorMessage error={error}/>
    </section>
    {applied && <section className="panel applied-summary">
      <div className="section-heading">
        <div>
          <h2>{entries.find(item => item.id === applied.collection) ? title(entries.find(item => item.id === applied.collection)!) : applied.collection}</h2>
          <p className="muted">{formatLocalInput(applied.start) || 'Đầu bộ dữ liệu'} → {formatLocalInput(applied.end) || 'Cuối bộ dữ liệu'}</p>
        </div>
        <div className="detail-badges">
          <span className="badge">{freqLabel(applied.frequency)}</span>
          <span className="badge">{aggLabel(applied.aggregation)}</span>
          <span className="badge">Lưới {formatGridLabel(applied.grid)}</span>
          <span className="badge">{applied.variables.length} biến</span>
        </div>
      </div>
      {(loading || !shown) && <ChartSkeleton height={320} label="Đang tải chuỗi thời gian…" />}
      {shown && !shown.series.length && <p className="empty">Không có chuỗi thời gian hiển thị.</p>}
    </section>}
    {shown && shown.series.length > 0 && (
      <ClimateInsights
        title={entries.find(item => item.id === shown.filters.collection) ? title(entries.find(item => item.id === shown.filters.collection)!) : shown.filters.collection}
        rangeLabel={`${formatLocalInput(shown.filters.start) || 'Đầu bộ dữ liệu'} → ${formatLocalInput(shown.filters.end) || 'Cuối bộ dữ liệu'}`}
        metaLine={`${freqLabel(shown.filters.frequency)} · ${aggLabel(shown.filters.aggregation)} · Lưới ${formatGridLabel(shown.filters.grid)}`}
        series={shown.series.map(item => ({
          variable: item.selectedVariable,
          label: label(item.selectedVariable),
          unit: item.unit || variableMeta(item.selectedVariable, catalog).unit || '',
          data: item.data || [],
        }))}
      />
    )}
    {shown && shown.series.map((result) => <section className="panel" key={result.selectedVariable}>
      <div className="section-heading">
        <div>
          <h2>{label(result.selectedVariable)}{result.unit ? ` (${result.unit})` : ''}</h2>
          {result.complete === false && <p className="muted">Dữ liệu chưa đầy đủ: {result.available_count}/{result.expected_count} quan sát.</p>}
        </div>
        <div className="toolbar">
          <button
            type="button"
            className="button secondary era-chart-trigger-btn"
            onClick={() => {
              setActiveEraChartTarget({
                collectionId: shown.filters.collection,
                variable: result.selectedVariable,
                variableLabel: label(result.selectedVariable),
                grid: shown.filters.grid,
                start: shown.filters.start,
                end: shown.filters.end,
                frequency: shown.filters.frequency,
                aggregation: shown.filters.aggregation,
                placeTitle: appliedTitle,
              });
              openEraDrawer(true);
            }}
          >
            <Sparkles size={15} aria-hidden="true" />
            <span>Phân tích bằng ERA</span>
          </button>
          <button className="button secondary" onClick={() => download(`${endpoint(shown.filters.collection)}/timeseries.csv?${query(shown.filters, result.selectedVariable)}`, `${result.selectedVariable}.csv`).then(() => toast.success(`Đang tải tệp ${result.selectedVariable}.csv.`)).catch(e => toast.error(message(e)))}><Download size={15} aria-hidden="true" /><span>Tải CSV</span></button>
        </div>
      </div>
      {result.data?.length ? <WeatherSeriesPlot result={result} catalog={catalog} theme={theme}/> : <p className="empty">Không có quan sát phù hợp.</p>}
      <ChartDataTable key={`${result.selectedVariable}-${result.data?.length || 0}`} data={result.data || []} unit={result.unit} />
    </section>)}    {applied && <><Analysis key={`analysis:${filterKey}`} filters={applied} catalog={catalog}/><DerivedCharts key={`derived:${filterKey}`} filters={applied} entries={entries} theme={theme}/></>}
  </>;
}

function ChartDataTable({ data, unit }: { data: { time: string; value: number | null }[]; unit: string }) {
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(10);
  const totalPages = Math.max(1, Math.ceil(data.length / pageSize));
  const safePage = Math.min(Math.max(1, page), totalPages);
  const visible = data.slice((safePage - 1) * pageSize, safePage * pageSize);
  return (
    <details className="data-table-disclosure">
      <summary>
        <span className="disclosure-title">
          <span className="disclosure-icon" aria-hidden="true"><Table2 size={15} /></span>
          <span>Bảng dữ liệu hiển thị</span>
          <span className="badge">{data.length.toLocaleString('vi-VN')} mốc</span>
        </span>
        <span className="disclosure-action">
          <ChevronDown size={16} className="disclosure-chevron" aria-hidden="true" />
        </span>
      </summary>
      <div className="data-table-body">
        <div className="table-wrap data-table-scroll" tabIndex={0} role="region" aria-label="Dữ liệu biểu đồ">
          <table className="data-table">
            <thead>
              <tr>
                <th>Thời gian</th>
                <th className="table-num-cell">Giá trị ({unit})</th>
              </tr>
            </thead>
            <tbody>
              {visible.map((p, n) => (
                <tr key={`${p.time}-${n}`}>
                  <td className="table-time-cell">{Number.isFinite(Date.parse(p.time)) ? new Intl.DateTimeFormat('vi-VN', { timeZone: 'Asia/Ho_Chi_Minh', day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit', hour12: false }).format(new Date(p.time)) : p.time}</td>
                  <td className="table-num-cell">{formatTableCellNumber(p.value)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <TablePagination
          totalItems={data.length}
          page={safePage}
          pageSize={pageSize}
          onPageChange={setPage}
          onPageSizeChange={setPageSize}
          ariaLabel="Phân trang bảng dữ liệu biểu đồ"
        />
      </div>
    </details>
  );
}

export default Charts;
