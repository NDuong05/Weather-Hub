import { useEffect, useState } from 'react';
import { ChevronDown, Download, Sparkles, Table2 } from 'lucide-react';
import Plot from 'react-plotly.js';
import { api } from '../../api';
import CustomSelect from '../../CustomSelect';
import { toast } from '../../Toast';
import { openEraDrawer, setActiveEraChartTarget } from './eraChartStore';
import { useSourceVariableCatalog } from './sourceVariables';
import TablePagination, { formatTableCellNumber } from './TablePagination';
import {
  buildAxisTicks,
  filterComparableCollections,
  formatCollectionTitle,
  formatPlotTime,
  formatShortDateRange,
  formatUtc7,
  intersectTimeRanges,
  resolveCollectionWindow,
  uniqueVariables,
  variableMeta,
} from './variableCatalog';
type Grid = { latitude: number; longitude: number };
type Entry = { id: string; status?: string; metadata: any; variables: { variable: string }[]; grids: Grid[] };
type Filters = { collection: string; variables: string[]; grid: string; start: string; end: string; frequency: string; aggregation: string };
type FigureColumn = {
  key: string;
  label: string;
  align?: 'left' | 'right';
  swatch?: string;
  kind?: 'time' | 'number' | 'delta' | 'text';
};
type Figure = {
  title: string;
  traces: any[];
  layout?: any;
  rows: any[];
  columns?: FigureColumn[];
  caption?: string;
};
const url = (id: string, operation: string, params: URLSearchParams) => `/api/v1/collections/${encodeURIComponent(id)}/${operation}?${params}`;
const timestamp = (v: string) => v && !/(Z|[+-]\d\d:\d\d)$/.test(v) ? `${v}:00+07:00` : v;
const errorMessage = (e: unknown) => e instanceof Error ? e.message : String(e);
const complete = (payload: any) => (payload.data || []).filter((r: any) => r.complete && r.value != null);
const month = (row: any) => row.time.slice(0, 7);
const themeColors = (theme: string) => theme === 'dark' ? ['#60A5FA', '#F59E0B'] : ['#0F766E', '#D97706'];
const csvEscape = (value: unknown) => {
  let text = String(value ?? '');
  if (typeof value === 'string' && /^[\s\u0000-\u001f]*[=+\-@]/.test(text)) text = `'${text}`;
  return `"${text.replace(/"/g, '""')}"`;
};

const rowLabels: Record<string, string> = {
  time: 'Thời gian', value: 'Giá trị', sector: 'Hướng gió', bands: 'Tỷ lệ theo nhóm tốc độ (%)',
  band0: '< 2 m/s (%)', band1: '2–<5 m/s (%)', band2: '5–<10 m/s (%)', band3: '≥ 10 m/s (%)', total: 'Tổng (%)',
  temperature: 'Nhiệt độ (°C)', rain: 'Lượng mưa (mm)', anomaly: 'Dị thường (°C)',
  latitude: 'Vĩ độ', longitude: 'Kinh độ', collection: 'Bộ dữ liệu', complete: 'Đầy đủ',
};

function formatDeltaCell(value: unknown): { text: string; tone: 'pos' | 'neg' | 'zero' } {
  if (typeof value !== 'number' || !Number.isFinite(value)) return { text: '—', tone: 'zero' };
  const rounded = Number(value.toFixed(4));
  if (rounded === 0 || Object.is(rounded, -0)) return { text: '0', tone: 'zero' };
  return { text: rounded > 0 ? `+${rounded}` : String(rounded), tone: rounded > 0 ? 'pos' : 'neg' };
}

function FigureTable({ figure }: { figure: Figure }) {
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(10);
  const resolvedColumns: FigureColumn[] = figure.columns?.length
    ? figure.columns
    : [...new Set(figure.rows.flatMap(row => Object.keys(row)))].map(key => {
        const sample = figure.rows.find(row => row[key] != null)?.[key];
        const isNum = typeof sample === 'number';
        return {
          key,
          label: rowLabels[key] || key,
          align: isNum ? 'right' : 'left',
          kind: key === 'time' ? 'time' : key === 'anomaly' ? 'delta' : isNum ? 'number' : 'text',
        };
      });

  if (!resolvedColumns.length) return <p className="empty">Không có dữ liệu bảng.</p>;
  const totalPages = Math.max(1, Math.ceil(figure.rows.length / pageSize));
  const safePage = Math.min(Math.max(1, page), totalPages);
  const visibleRows = figure.rows.slice((safePage - 1) * pageSize, safePage * pageSize);

  function exportCsv() {
    const header = resolvedColumns.map(col => col.label);
    const body = figure.rows.map(row => resolvedColumns.map(col => {
      const value = row[col.key];
      return value == null ? '' : typeof value === 'object' ? JSON.stringify(value) : value;
    }));
    const blob = new Blob(
      ['\ufeff', [header, ...body].map(r => r.map(csvEscape).join(',')).join('\r\n')],
      { type: 'text/csv;charset=utf-8' },
    );
    const link = document.createElement('a');
    const href = URL.createObjectURL(blob);
    link.href = href;
    link.download = 'bang-phan-tich.csv';
    link.click();
    URL.revokeObjectURL(href);
    toast.success('Đã xuất tệp bang-phan-tich.csv.');
  }

  return (
    <div className="data-table-body">
      <div className="data-table-toolbar">
        <span className="muted">Tổng cộng <strong>{figure.rows.length.toLocaleString('vi-VN')}</strong> dòng dữ liệu</span>
        <button type="button" className="button secondary data-table-export-btn" onClick={exportCsv}>
          <Download size={14} aria-hidden="true" />
          <span>Tải CSV</span>
        </button>
      </div>
      <div className="table-wrap data-table-scroll" tabIndex={0} role="region" aria-label={`Dữ liệu: ${figure.title}`}>
        <table className="data-table">
          <thead>
            <tr>
              {resolvedColumns.map(col => (
                <th key={col.key} className={col.align === 'right' ? 'table-num-cell' : undefined}>
                  <span className="table-th-inner">
                    {col.swatch && <span className="table-series-dot" style={{ background: col.swatch }} aria-hidden="true" />}
                    <span>{col.label}</span>
                  </span>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {visibleRows.map((row, index) => (
              <tr key={`${safePage}-${index}`}>
                {resolvedColumns.map(col => {
                  const value = row[col.key];
                  if (col.kind === 'delta') {
                    const delta = formatDeltaCell(value);
                    return (
                      <td key={col.key} className="table-num-cell">
                        <span className={`delta-chip ${delta.tone}`}>{delta.text}</span>
                      </td>
                    );
                  }
                  const text = value == null
                    ? '—'
                    : typeof value === 'number'
                      ? formatTableCellNumber(value)
                      : typeof value === 'object'
                        ? JSON.stringify(value)
                        : String(value);
                  const cls = [
                    col.kind === 'time' ? 'table-time-cell' : '',
                    col.align === 'right' ? 'table-num-cell' : '',
                  ].filter(Boolean).join(' ') || undefined;
                  return <td key={col.key} className={cls}>{text}</td>;
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <TablePagination
        totalItems={figure.rows.length}
        page={safePage}
        pageSize={pageSize}
        onPageChange={setPage}
        onPageSizeChange={setPageSize}
        ariaLabel={`Phân trang bảng ${figure.title}`}
      />
    </div>
  );
}

export default function DerivedCharts({ filters, entries, theme }: { filters: Filters; entries: Entry[]; theme: string }) {
  const [kind, setKind] = useState(() => new URLSearchParams(window.location.search).get('chartType') || 'heatmap');
  const [baselineStart, setBaselineStart] = useState(() => new URLSearchParams(window.location.search).get('baselineStart') || '');
  const [baselineEnd, setBaselineEnd] = useState(() => new URLSearchParams(window.location.search).get('baselineEnd') || '');
  const [other, setOther] = useState(() => new URLSearchParams(window.location.search).get('compareCollection') || '');
  const [figures, setFigures] = useState<Figure[]>([]);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  const catalog = useSourceVariableCatalog();
  const colors = themeColors(theme);
  const variableLabel = (name: string) => variableMeta(name, catalog).label;

  const entry = entries.find(e => e.id === filters.collection);
  const names = entry ? [...entry.variables.map(v => v.variable), entry.metadata.primary_variable] : [];
  const temperature = ['2m_temperature', 'temperature'].find(v => names.includes(v));
  const rain = ['total_precipitation', 'precipitation'].find(v => names.includes(v));
  const hasWind = (names.includes('wind_speed') && names.includes('wind_direction')) ||
    (['wind_u', 'u10', '10m_u_component_of_wind'].some(v => names.includes(v)) && ['wind_v', 'v10', '10m_v_component_of_wind'].some(v => names.includes(v)));
  const variable = filters.variables[0];
  const scalar = !!variable && variable !== 'wind_direction' && !variable.startsWith('wind_direction_');
  const choices = [
    { value: 'heatmap', label: 'Nhiệt đồ năm – tháng', enabled: scalar },
    { value: 'wind', label: 'Hoa gió', enabled: hasWind },
    { value: 'monthly', label: 'Khí hậu tháng', enabled: !!temperature && !!rain },
    { value: 'anomaly', label: 'Dị thường nhiệt độ', enabled: !!temperature },
    { value: 'map', label: 'Bản đồ thời tiết', enabled: scalar },
    { value: 'compare', label: 'So sánh hai bộ dữ liệu', enabled: scalar },
  ];
  const available = choices.some(c => c.value === kind && c.enabled);
  const comparableEntries = filterComparableCollections(entries, entry, {
    variable,
    filterStart: filters.start,
    filterEnd: filters.end,
  });
  const selectedCompare = comparableEntries.find(item => item.entry.id === other);
  const hasValidOther = Boolean(other && selectedCompare);
  useEffect(() => {
    if (other && entry && !hasValidOther) {
      setOther('');
    }
  }, [other, entry, hasValidOther]);
  useEffect(() => { setFigures([]); setError(''); }, [filters, kind, baselineStart, baselineEnd, other]);
  useEffect(() => {
    const u = new URL(window.location.href);
    for (const [key, value] of Object.entries({ chartType: kind, baselineStart, baselineEnd, compareCollection: other })) {
      if (value) u.searchParams.set(key, value); else u.searchParams.delete(key);
    }
    window.history.replaceState(window.history.state, '', u);
  }, [kind, baselineStart, baselineEnd, other, filters]);
  function params(variable: string, grid = filters.grid, start = filters.start, end = filters.end) {
    const [latitude, longitude] = grid.split(',');
    const p = new URLSearchParams({ variable, latitude, longitude, frequency: filters.frequency, aggregation: filters.aggregation });
    if (start) p.set('start', timestamp(start));
    if (end) p.set('end', timestamp(end));
    return p;
  }
  async function read(variable: string, operation: string, options: { grid?: string; start?: string; end?: string; frequency?: string; aggregation?: string; id?: string } = {}) {
    const p = params(variable, options.grid, options.start, options.end);
    if (options.frequency) p.set('frequency', options.frequency);
    if (options.aggregation) p.set('aggregation', options.aggregation);
    return api<any>(url(options.id || filters.collection, operation, p));
  }
  async function render() {
    setLoading(true); setError('');
    try {
      if (!entry) throw new Error('Không tìm thấy bộ dữ liệu.');
      if (!available) throw new Error('Biểu đồ này không hỗ trợ các biến trong bộ lọc đã áp dụng.');
      if (kind === 'heatmap') {
        const payload = await read(variable, 'aggregate', { frequency: 'monthly' });
        const rows = complete(payload).filter((r: any) => Number.isFinite(r.value)).map((r: any) => ({ time: month(r), value: r.value }));
        if (!rows.length) throw new Error('Không có tháng đủ dữ liệu trong khoảng đã chọn.');
        const years = [...new Set<string>(rows.map((r: any) => r.time.slice(0, 4)))].sort();
        const values = new Map<string, number>(rows.map((r: any) => [r.time, r.value]));
      setFigures([{ title: `Nhiệt đồ năm – tháng: ${variableLabel(variable)} (${payload.unit || variableMeta(variable, catalog).unit})`, rows, caption: 'Các tháng không đủ dữ liệu để trống; giá trị theo phép tổng hợp đã áp dụng.', traces: [{ type: 'heatmap', x: Array.from({ length: 12 }, (_, i) => i + 1), y: years, z: years.map(y => Array.from({ length: 12 }, (_, i) => values.get(`${y}-${String(i + 1).padStart(2, '0')}`) ?? null)), colorscale: 'Blues', hoverongaps: false, hovertemplate: 'Tháng %{x}/%{y}<br>Giá trị %{z:.2f} ' + (payload.unit || '') + '<extra></extra>' }] }]);
      } else if (kind === 'wind') {
        const [speed, direction] = await Promise.all([read('wind_speed', 'timeseries', { frequency: 'hourly' }), read('wind_direction', 'timeseries', { frequency: 'hourly' })]);
        const directions = new Map<string, number>(direction.data.map((p: any) => [p.time, p.value]));
        const sectors = ['B', 'ĐB', 'Đ', 'ĐN', 'N', 'TN', 'T', 'TB'];
        const counts = Array.from({ length: 4 }, () => Array(8).fill(0));
        let calm = 0, total = 0;
        for (const p of speed.data) {
          if (!Number.isFinite(p.value) || p.value < 0) continue;
          if (p.value === 0) { calm++; total++; continue; }
          const angle = directions.get(p.time);
          if (angle === undefined || !Number.isFinite(angle)) continue;
          const sector = Math.floor(((angle % 360 + 360) % 360 + 22.5) / 45) % 8;
          const band = [2, 5, 10].filter(n => p.value >= n).length;
          counts[band][sector]++; total++;
        }
        if (!total) throw new Error('Không có quan sát gió hợp lệ.');
        const rows = sectors.map((sector, i) => {
          const pct = counts.map(b => Number((b[i] / total * 100).toFixed(2)));
          return {
            sector,
            band0: pct[0],
            band1: pct[1],
            band2: pct[2],
            band3: pct[3],
            total: Number(pct.reduce((sum, v) => sum + v, 0).toFixed(2)),
          };
        });
        setFigures([{ title: 'Hoa gió', caption: `Hướng gió thổi từ đâu · ${total} giờ hợp lệ · Gió lặng ${(100 * calm / total).toFixed(1)}%.`, rows, traces: counts.map((band, i) => ({ type: 'barpolar', theta: sectors, r: band.map(n => n / total * 100), name: ['< 2 m/s','2–<5 m/s','5–<10 m/s','≥ 10 m/s'][i] })), layout: { barmode: 'stack', polar: { angularaxis: { direction: 'clockwise' }, radialaxis: { ticksuffix: '%' } } } }]);
      } else if (kind === 'monthly') {
        if (!temperature || !rain) throw new Error('Bộ dữ liệu cần có cả nhiệt độ và lượng mưa.');
        const [thermal, rainfall] = await Promise.all([read(temperature, 'aggregate', { frequency: 'monthly', aggregation: 'mean' }), read(rain, 'aggregate', { frequency: 'monthly', aggregation: 'sum' })]);
        const temperatures = new Map<string, number>(complete(thermal).map((r: any) => [month(r), r.value]));
        const rows = complete(rainfall).filter((r: any) => temperatures.has(month(r))).map((r: any) => ({ time: month(r), temperature: temperatures.get(month(r)), rain: r.value }));
        if (!rows.length) throw new Error('Cần ít nhất một tháng đủ dữ liệu nhiệt độ và lượng mưa.');
        setFigures([{ title: 'Nhiệt độ trung bình tháng (°C)', rows, traces: [{ type: 'scatter', mode: 'lines+markers', x: rows.map((r: any) => r.time), y: rows.map((r: any) => r.temperature), line: { color: colors[0] } }] }, { title: 'Tổng mưa tháng (mm)', rows, traces: [{ type: 'bar', x: rows.map((r: any) => r.time), y: rows.map((r: any) => r.rain), marker: { color: colors[0] } }] }]);
      } else if (kind === 'anomaly') {
        if (!temperature || !baselineStart || !baselineEnd) throw new Error('Chọn nhiệt độ và đầy đủ giai đoạn nền.');
        const start = timestamp(filters.start || entry.metadata.requested_start), end = timestamp(filters.end || entry.metadata.requested_end);
        const bStart = timestamp(baselineStart), bEnd = timestamp(baselineEnd);
        if (Date.parse(bStart) > Date.parse(bEnd) || !(Date.parse(bEnd) < Date.parse(start) || Date.parse(bStart) > Date.parse(end))) throw new Error('Giai đoạn nền phải hợp lệ và tách biệt với khoảng xem.');
        const [view, baseline] = await Promise.all([read(temperature, 'aggregate', { frequency: 'monthly', aggregation: 'mean' }), read(temperature, 'aggregate', { start: baselineStart, end: baselineEnd, frequency: 'monthly', aggregation: 'mean' })]);
        const normal = new Map<string, number[]>();
        for (const p of complete(baseline)) { const key = p.time.slice(5, 7); normal.set(key, [...(normal.get(key) || []), p.value]); }
        const rows = complete(view).flatMap((p: any) => { const values = normal.get(p.time.slice(5, 7)); return values?.length ? [{ time: month(p), anomaly: p.value - values.reduce((a, b) => a + b, 0) / values.length }] : []; });
        if (!rows.length) throw new Error('Cần tháng đủ dữ liệu ở cả khoảng xem và cùng tháng trong giai đoạn nền.');
        const years = [...new Set<string>(rows.map((r: any) => r.time.slice(0, 4)))].sort();
        const limit = Math.max(.1, ...rows.map((r: any) => Math.abs(r.anomaly)));
        setFigures([{ title: 'Dị thường nhiệt độ theo tháng (°C)', rows, caption: `Nền ${baselineStart} – ${baselineEnd}; tháng thiếu dữ liệu để trống.`, traces: [{ type: 'heatmap', x: Array.from({ length: 12 }, (_, i) => i + 1), y: years, z: years.map(y => Array.from({ length: 12 }, (_, i) => rows.find((r: any) => r.time === `${y}-${String(i + 1).padStart(2, '0')}`)?.anomaly ?? null)), zmin: -limit, zmax: limit, colorscale: 'RdBu', reversescale: true, hoverongaps: false }] }]);
      } else if (kind === 'map') {
        if (filters.variables[0] === 'wind_direction') throw new Error('Chọn biến vô hướng cho bản đồ.');
        const grids = entry.grids.filter((_, i) => i % Math.max(1, Math.ceil(entry.grids.length / 64)) === 0);
        const responses = await Promise.allSettled(grids.map(g => read(filters.variables[0], 'map', { grid: `${g.latitude},${g.longitude}` })));
        const rows = responses.flatMap(r => r.status === 'fulfilled' && r.value.complete ? r.value.data : []);
        if (!rows.length) throw new Error('Không có điểm lưới đủ dữ liệu trong khoảng đã chọn.');
        setFigures([{ title: 'Bản đồ thời tiết', rows, caption: `${rows.length}/${grids.length} điểm đủ dữ liệu; lấy mẫu tối đa 64 điểm.`, traces: [{ type: 'scattergeo', mode: 'markers', lat: rows.map((r: any) => r.latitude), lon: rows.map((r: any) => r.longitude), text: rows.map((r: any) => String(r.value)), marker: { size: 10, color: rows.map((r: any) => r.value), colorscale: 'Blues', showscale: true } }], layout: { geo: { fitbounds: 'locations' } } }]);
      } else {
        if (!other || other === entry.id) throw new Error('Chọn bộ dữ liệu thứ hai để so sánh.');
        const target = await api<Entry>(`/api/v1/collections/${encodeURIComponent(other)}`);
        const grid = target.grids[0];
        if (!grid) throw new Error('Bộ dữ liệu thứ hai không có điểm lưới.');
        const targetNames = uniqueVariables(target);
        if (!targetNames.includes(variable)) throw new Error('Bộ dữ liệu thứ hai không có biến đã chọn.');
        const overlap = intersectTimeRanges(
          resolveCollectionWindow(entry, filters.start, filters.end),
          resolveCollectionWindow(target),
        );
        if (!overlap) throw new Error('Hai bộ dữ liệu không có khoảng ngày trùng nhau để so sánh.');
        const operation = filters.frequency === 'hourly' ? 'timeseries' : 'aggregate';
        const [a, b] = await Promise.all([
          read(variable, operation, { start: overlap.start, end: overlap.end }),
          read(variable, operation, { id: other, grid: `${grid.latitude},${grid.longitude}`, start: overlap.start, end: overlap.end }),
        ]);
        if (a.unit !== b.unit) throw new Error('Không thể so sánh các đơn vị khác nhau.');
        const baseNameA = formatCollectionTitle(entry);
        const baseNameB = formatCollectionTitle(target);
        const nameA = baseNameA === baseNameB ? formatCollectionTitle(entry, { withDates: true }) : baseNameA;
        const nameB = baseNameA === baseNameB ? formatCollectionTitle(target, { withDates: true }) : baseNameB;
        const plotFrequency = filters.frequency === 'monthly' || filters.frequency === 'yearly'
          ? 'monthly'
          : filters.frequency === 'daily'
            ? 'daily'
            : 'hourly';
        const timeline = [...new Set<string>([...a.data, ...b.data].map((r: any) => r.time))]
          .sort((t1, t2) => Date.parse(t1) - Date.parse(t2))
          .map(time => ({ time }));
        const axisTicks = buildAxisTicks(timeline, plotFrequency, 8);
        const categoryArray = timeline.map(point => formatPlotTime(point.time, plotFrequency));
        const gridColor = theme === 'dark' ? '#253247' : '#e2ece8';
        const mapA = new Map<string, number | null>(a.data.map((r: any) => [r.time, typeof r.value === 'number' && Number.isFinite(r.value) ? r.value : null]));
        const mapB = new Map<string, number | null>(b.data.map((r: any) => [r.time, typeof r.value === 'number' && Number.isFinite(r.value) ? r.value : null]));
        const rows = timeline.map(point => {
          const valA = mapA.get(point.time) ?? null;
          const valB = mapB.get(point.time) ?? null;
          return {
            time: formatPlotTime(point.time, plotFrequency),
            seriesA: valA,
            seriesB: valB,
            diff: valA != null && valB != null ? valA - valB : null,
          };
        });
        const columns: FigureColumn[] = [
          { key: 'time', label: 'Thời gian', align: 'left', kind: 'time' },
          { key: 'seriesA', label: `${nameA} (${a.unit})`, align: 'right', swatch: colors[0], kind: 'number' },
          { key: 'seriesB', label: `${nameB} (${a.unit})`, align: 'right', swatch: colors[1], kind: 'number' },
          { key: 'diff', label: `Chênh lệch (${a.unit})`, align: 'right', kind: 'delta' },
        ];
        const overlapRangeLabel = formatShortDateRange(overlap.start, overlap.end);
        setFigures([{
          title: `So sánh ${variableLabel(variable)} (${a.unit})`,
          rows,
          columns,
          caption: `Khoảng ngày trùng: ${overlapRangeLabel} (${formatUtc7(overlap.start)} → ${formatUtc7(overlap.end)}) · Cùng chu kỳ đã áp dụng; bộ thứ hai dùng điểm lưới đầu tiên.`,
          traces: [a, b].map((payload, i) => {
            const seriesName = i ? nameB : nameA;
            return {
              type: 'scatter',
              mode: 'lines',
              name: seriesName,
              x: payload.data.map((r: any) => formatPlotTime(r.time, plotFrequency)),
              y: payload.data.map((r: any) => r.value),
              line: { color: colors[i], width: 2 },
              connectgaps: false,
              hovertemplate: `%{x}<br>%{y:.2f} ${a.unit}<extra>${seriesName}</extra>`,
            };
          }),
          layout: {
            hovermode: 'x',
            xaxis: {
              type: 'category',
              categoryorder: 'array',
              categoryarray: categoryArray,
              automargin: true,
              title: { text: 'Thời gian' },
              tickmode: 'array',
              tickvals: axisTicks.values,
              ticktext: axisTicks.text,
              tickangle: 0,
              gridcolor: gridColor,
            },
            yaxis: {
              title: { text: a.unit },
              gridcolor: gridColor,
              zeroline: true,
              zerolinecolor: theme === 'dark' ? '#475569' : '#94a3b8',
              zerolinewidth: 1,
            },
          },
        }]);
      }
    } catch (e) { setFigures([]); setError(errorMessage(e)); }
    finally { setLoading(false); }
  }
  const canSubmit = !loading && available && (kind !== 'compare' || Boolean(selectedCompare));
  function analyzeCompareWithEra() {
    if (!entry || !selectedCompare || !variable) return;
    const compareGrid = selectedCompare.entry.grids[0];
    setActiveEraChartTarget({
      collectionId: filters.collection,
      variable,
      variableLabel: variableLabel(variable),
      grid: filters.grid,
      start: selectedCompare.overlap.start,
      end: selectedCompare.overlap.end,
      frequency: filters.frequency,
      aggregation: filters.aggregation,
      placeTitle: formatCollectionTitle(entry),
      mode: 'compare',
      compareCollectionId: selectedCompare.entry.id,
      compareGrid: compareGrid ? `${compareGrid.latitude},${compareGrid.longitude}` : undefined,
      comparePlaceTitle: formatCollectionTitle(selectedCompare.entry),
    });
    openEraDrawer(true);
  }
  return <section className="panel">
    <h2>Biểu đồ phân tích</h2>
    <p className="muted">Dùng bộ lọc chuỗi thời gian đã áp dụng. Chọn loại biểu đồ và các tham số cần thiết.</p>
    <form className="toolbar filter-bar" onSubmit={event => { event.preventDefault(); void render(); }}>
      <label className="field">
        Loại biểu đồ
        <CustomSelect
          ariaLabel="Loại biểu đồ"
          disabled={loading}
          value={kind}
          options={[
            ...(!choices.some(c => c.value === kind) ? [{ value: kind, label: 'Biểu đồ không được hỗ trợ', disabled: true }] : []),
            ...choices.map(c => ({
              value: c.value,
              label: `${c.label}${!c.enabled ? ' (không khả dụng)' : ''}`,
              disabled: !c.enabled,
            })),
          ]}
          onChange={value => setKind(value)}
        />
      </label>
      {kind === 'anomaly' && <>
        <label className="field">Nền từ<input disabled={loading} type="datetime-local" value={baselineStart} onChange={e => setBaselineStart(e.target.value)}/></label>
        <label className="field">Nền đến<input disabled={loading} type="datetime-local" value={baselineEnd} onChange={e => setBaselineEnd(e.target.value)}/></label>
      </>}
      {kind === 'compare' && (
        <label className="field">
          Bộ dữ liệu thứ hai
          <CustomSelect
            ariaLabel="Bộ dữ liệu thứ hai"
            disabled={loading || !comparableEntries.length}
            value={other}
            searchPlaceholder="Tìm bộ dữ liệu so sánh…"
            options={[
              {
                value: '',
                label: comparableEntries.length
                  ? `Chọn bộ dữ liệu (${comparableEntries.length} trùng ngày)`
                  : 'Không có bộ dữ liệu trùng ngày',
              },
              ...comparableEntries.map(({ entry: item, overlap }) => {
                const overlapLabel = formatShortDateRange(overlap.start, overlap.end);
                return {
                  value: item.id,
                  label: `${formatCollectionTitle(item)}${overlapLabel ? ` · trùng ${overlapLabel}` : ''}`,
                };
              }),
            ]}
            onChange={value => setOther(value)}
          />
        </label>
      )}
      <button className="button" disabled={!canSubmit}>{loading ? 'Đang tải…' : 'Xem phân tích'}</button>
    </form>
    {kind === 'compare' && available && (
      comparableEntries.length === 0
        ? <p className="muted">Chưa có bộ dữ liệu khác có khoảng ngày trùng và chứa biến <strong>{variableLabel(variable)}</strong> để so sánh.</p>
        : selectedCompare && (
          <p className="muted">
            Khoảng ngày trùng hiển thị: <strong>{formatShortDateRange(selectedCompare.overlap.start, selectedCompare.overlap.end)}</strong> ({formatUtc7(selectedCompare.overlap.start)} → {formatUtc7(selectedCompare.overlap.end)}).
          </p>
        )
    )}
    {loading && <p role="status">Đang tính biểu đồ phân tích…</p>}
    {!available && <p className="muted">Biểu đồ đã chọn không khả dụng với biến hoặc bộ dữ liệu hiện tại.</p>}
    {error && <p className="error" role="alert">{error}</p>}
    {figures.map((figure, i) => <article className="inset chart-figure" key={i}>
      <div className="derived-figure-head">
        <h3>{figure.title}</h3>
        {kind === 'compare' && selectedCompare && (
          <button type="button" className="button secondary era-chart-trigger" onClick={analyzeCompareWithEra}>
            <Sparkles size={14} aria-hidden="true" />
            <span>Phân tích so sánh bằng ERA</span>
          </button>
        )}
      </div>
      {figure.caption && <p>{figure.caption}</p>}
      <Plot className="weather-plot" data={figure.traces} layout={{ autosize: true, margin: { t: 20, r: 30, b: 50, l: 60 }, font: { color: theme === 'dark' ? '#f1f5f9' : '#142e2a' }, paper_bgcolor: 'rgba(0,0,0,0)', plot_bgcolor: 'rgba(0,0,0,0)', ...figure.layout }} useResizeHandler style={{ width: '100%' }} config={{ responsive: true }}/>
      <details className="data-table-disclosure">
        <summary>
          <span className="disclosure-title">
            <span className="disclosure-icon" aria-hidden="true"><Table2 size={15} /></span>
            <span>Bảng dữ liệu chi tiết</span>
            <span className="badge">{figure.rows.length.toLocaleString('vi-VN')} dòng</span>
          </span>
          <span className="disclosure-action">
            <ChevronDown size={16} className="disclosure-chevron" aria-hidden="true" />
          </span>
        </summary>
        <FigureTable key={`${figure.title}-${figure.rows.length}`} figure={figure} />
      </details>
    </article>)}
  </section>;
}
