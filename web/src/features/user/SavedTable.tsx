import { useEffect, useRef, useState } from 'react';
import { ChevronDown, Download, SlidersHorizontal, Table2 } from 'lucide-react';
import { api, download } from '../../api';
import CustomSelect from '../../CustomSelect';
import { TableSkeleton } from '../../Skeleton';
import { toast } from '../../Toast';
import { useSourceVariableCatalog } from './sourceVariables';
import DateTimeInput from './DateTimeInput';
import TablePagination, { formatTableCellNumber } from './TablePagination';
import VariableChipPicker from './VariableChipPicker';
import { uniqueVariables, variableMeta } from './variableCatalog';

type Entry = { id: string; metadata: any; variables: { variable: string }[]; grids: { latitude: number; longitude: number }[] };
type Filters = { variables: string[]; grid: string; start: string; end: string };
type Payload = { variable: string; unit: string; complete?: boolean; available_count?: number; expected_count?: number; data: { time: string; value: number | null }[] };
type Applied = { filters: Filters; payloads: Payload[] };

const localTime = (value: unknown) => typeof value === 'string' && Number.isFinite(Date.parse(value)) ? new Date(Date.parse(value) + 7 * 3600000).toISOString().slice(0, 16) : '';
const message = (e: unknown) => e instanceof Error ? e.message : String(e);
const csvCell = (value: unknown) => {
  let text = String(value ?? '');
  if (typeof value === 'string' && /^[\s\u0000-\u001f]*[=+\-@]/.test(text)) text = `'${text}`;
  return `"${text.replace(/"/g, '""')}"`;
};

export default function SavedTable({
  entry,
  onAppliedChange,
}: {
  entry: Entry;
  onAppliedChange?: (filters: Filters | null) => void;
}) {
  const catalog = useSourceVariableCatalog();
  const label = (variable: string) => variableMeta(variable, catalog).label;
  const options = uniqueVariables(entry);
  const defaults = (): Filters => ({ variables: [...options], grid: entry.grids[0] ? `${entry.grids[0].latitude},${entry.grids[0].longitude}` : '', start: '', end: '' });
  const [draft, setDraft] = useState<Filters>(defaults);
  const [applied, setApplied] = useState<Applied | null>(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  const [filtersOpen, setFiltersOpen] = useState(true);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(20);
  const requestId = useRef(0);
  const root = `/api/v1/collections/${encodeURIComponent(entry.id)}`;

  function query(filters: Filters, variable: string) {
    const [latitude, longitude] = filters.grid.split(',');
    const p = new URLSearchParams({ variable, latitude, longitude });
    if (filters.start) p.set('start', `${filters.start}:00+07:00`);
    if (filters.end) p.set('end', `${filters.end}:00+07:00`);
    return p;
  }

  async function load(filters: Filters) {
    const id = ++requestId.current;
    setLoading(true); setError('');
    const outcomes = await Promise.allSettled(filters.variables.map(variable => api<Payload>(`${root}/timeseries?${query(filters, variable)}`)));
    if (id !== requestId.current) return;
    const payloads = outcomes.flatMap((outcome, index) => outcome.status === 'fulfilled' ? [{ ...outcome.value, variable: filters.variables[index] }] : []);
    setError(outcomes.flatMap((outcome, index) => outcome.status === 'rejected' ? [`${filters.variables[index]}: ${message(outcome.reason)}`] : []).join('; '));
    setLoading(false);
    if (!payloads.length) return;
    setApplied({ filters, payloads }); setFiltersOpen(false); setPage(1);
    onAppliedChange?.(filters);
    const [latitude, longitude] = filters.grid.split(',').map(Number);
    const start = filters.start ? `${filters.start}:00+07:00` : entry.metadata.requested_start;
    const end = filters.end ? `${filters.end}:00+07:00` : entry.metadata.requested_end;
    const params = { variable: filters.variables[0], latitude, longitude, start, end, frequency: 'hourly', aggregation: 'auto' };
    const url = new URL(window.location.href);
    url.searchParams.set('stored_applied', JSON.stringify([entry.id, 'Chuỗi thời gian', params, 'timeseries', filters.variables]));
    window.history.replaceState(window.history.state, '', url);
  }

  useEffect(() => {
    setApplied(null); setError(''); setLoading(false); setPage(1);
    onAppliedChange?.(null);
    let filters = defaults();
    try {
      const saved = JSON.parse(new URLSearchParams(window.location.search).get('stored_applied') || 'null');
      if (Array.isArray(saved) && (saved.length === 4 || saved.length === 5) && saved[0] === entry.id && saved[1] === 'Chuỗi thời gian' && saved[3] === 'timeseries' && saved[2] && typeof saved[2] === 'object') {
        const p = saved[2];
        const selected = saved.length === 5 ? saved[4] : [p.variable];
        const grid = `${p.latitude},${p.longitude}`;
        const start = localTime(p.start); const end = localTime(p.end);
        if (Array.isArray(selected) && selected.length > 0 && selected.length <= options.length && new Set(selected).size === selected.length && selected[0] === p.variable && selected.every((v: unknown) => typeof v === 'string' && options.includes(v)) && entry.grids.some(g => `${g.latitude},${g.longitude}` === grid) && start && end && Date.parse(p.start) <= Date.parse(p.end) && /(?:Z|[+-]\d\d:\d\d)$/i.test(p.start) && /(?:Z|[+-]\d\d:\d\d)$/i.test(p.end) && p.frequency === 'hourly' && p.aggregation === 'auto') {
          filters = { variables: selected, grid, start, end };
          setDraft(filters);
          void load(filters);
          return () => { requestId.current++; };
        }
      }
    } catch { /* Ignore invalid URL state. */ }
    setDraft(filters);
    return () => { requestId.current++; };
  }, [entry.id]);

  const times = applied ? [...new Set(applied.payloads.flatMap(payload => payload.data.map(row => row.time)))].sort((a, b) => Date.parse(a) - Date.parse(b) || a.localeCompare(b)) : [];
  const values = applied?.payloads.map(payload => new Map(payload.data.map(row => [row.time, row.value]))) || [];
  const totalPages = Math.max(1, Math.ceil(times.length / pageSize));
  const safePage = Math.min(Math.max(1, page), totalPages);
  const visibleTimes = times.slice((safePage - 1) * pageSize, safePage * pageSize);
  function saveCsv() {
    if (!applied) return;
    const rows = [ ['Thời gian', ...applied.payloads.map(p => `${label(p.variable)} (${p.unit})`)], ...times.map(time => [time, ...values.map(column => column.get(time) ?? '')]) ];
    const blob = new Blob(['\ufeff', rows.map(row => row.map(csvCell).join(',')).join('\r\n')], { type: 'text/csv;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a'); link.href = url; link.download = 'du-lieu.csv'; link.click();
    URL.revokeObjectURL(url);
    toast.success('Đã xuất tệp du-lieu.csv.');
  }
  function saveExcel() {
    if (!applied) return;
    const p = query(applied.filters, applied.filters.variables[0]); p.delete('variable');
    applied.payloads.forEach(payload => p.append('variables', payload.variable));
    download(`${root}/export.xlsx?${p}`, 'du-lieu.xlsx')
      .then(() => toast.success('Đang tải tệp du-lieu.xlsx.'))
      .catch(e => toast.error(message(e)));
  }
  const dirty = applied && JSON.stringify(draft) !== JSON.stringify(applied.filters);
  const invalidRange = Boolean(draft.start && draft.end && draft.start > draft.end);
  return (
    <section className="inset table-section">
      <div className="filter-toggle-bar">
        <div className="filter-toggle-heading">
          <h3>Bảng dữ liệu gốc</h3>
          <p className="muted">Chọn biến, điểm lưới và khoảng thời gian để tra cứu dữ liệu chi tiết.</p>
        </div>
        <button
          type="button"
          className="button secondary filter-toggle-btn"
          aria-expanded={filtersOpen}
          onClick={() => setFiltersOpen(open => !open)}
        >
          <SlidersHorizontal size={15} aria-hidden="true" />
          <span>{filtersOpen ? 'Thu gọn bộ lọc' : `Mở bộ lọc (${draft.variables.length}/${options.length})`}</span>
          <ChevronDown size={15} className={`filter-chevron${filtersOpen ? ' open' : ''}`} aria-hidden="true" />
        </button>
      </div>

      {filtersOpen && (
        <form className="filter-form" onSubmit={event => { event.preventDefault(); void load(draft); }}>
          <VariableChipPicker
            options={options}
            selected={draft.variables}
            getLabel={label}
            onChange={variables => setDraft(current => ({ ...current, variables }))}
          />
          <div className="filter-row-3">
            <label className="field">
              Điểm lưới
              <CustomSelect
                ariaLabel="Điểm lưới"
                value={draft.grid}
                options={entry.grids.map(g => {
                  const key = `${g.latitude},${g.longitude}`;
                  return { value: key, label: `${g.latitude.toFixed(4)}, ${g.longitude.toFixed(4)}` };
                })}
                onChange={value => setDraft({ ...draft, grid: value })}
              />
            </label>
            <label className="field">
              Từ thời điểm
              <DateTimeInput ariaLabel="Từ thời điểm" value={draft.start} defaultHour="00:00" onChange={v => setDraft({ ...draft, start: v })} />
            </label>
            <label className="field">
              Đến thời điểm
              <DateTimeInput ariaLabel="Đến thời điểm" value={draft.end} defaultHour="23:00" onChange={v => setDraft({ ...draft, end: v })} />
            </label>
          </div>
          <div className="filter-footer">
            <span className={invalidRange ? 'error-inline' : 'muted'}>
              {invalidRange
                ? 'Thời điểm bắt đầu phải trước hoặc bằng thời điểm kết thúc.'
                : !draft.variables.length
                  ? 'Chọn ít nhất 1 biến khí hậu để xem bảng.'
                  : `Sẵn sàng tra cứu ${draft.variables.length}/${options.length} biến khí hậu.`}
            </span>
            <button className="button" disabled={!draft.grid || !draft.variables.length || loading || invalidRange}>
              <Table2 size={15} aria-hidden="true" />
              <span>{loading ? 'Đang tải…' : 'Xem bảng'}</span>
            </button>
          </div>
        </form>
      )}

      {loading && <TableSkeleton rows={5} label="Đang tải bảng dữ liệu gốc…" />}
      {error && <p className="error" role="alert">{error}</p>}
      {applied && (
        <div className="table-results">
          <div className="table-result-bar">
            <div className="detail-badges">
              <span className="badge" role="status">
                {times.length ? `${times.length.toLocaleString('vi-VN')} mốc thời gian` : 'Không có mốc thời gian phù hợp'}
              </span>
              <span className="badge">{applied.payloads.length} biến</span>
              {dirty && <span className="status-badge warning">Bộ lọc đã thay đổi</span>}
            </div>
            <div className="toolbar">
              <button className="button secondary" type="button" onClick={saveCsv}><Download size={15} aria-hidden="true" /><span>Tải CSV</span></button>
              <button className="button secondary" type="button" onClick={saveExcel}><Download size={15} aria-hidden="true" /><span>Tải Excel</span></button>
            </div>
          </div>
          {applied.payloads.filter(p => p.complete === false).map(p => (
            <p className="muted" key={p.variable}>{label(p.variable)}: Dữ liệu chưa đầy đủ ({p.available_count}/{p.expected_count})</p>
          ))}
          <div className="table-wrap data-table-scroll" tabIndex={0} role="region" aria-label="Kết quả bảng dữ liệu gốc">
            <table className="data-table">
              <thead>
                <tr><th>Thời gian</th>{applied.payloads.map(p => <th key={p.variable} className="table-num-cell">{label(p.variable)} ({p.unit})</th>)}</tr>
              </thead>
              <tbody>
                {visibleTimes.map(time => (
                  <tr key={time}>
                    <td className="table-time-cell">{Number.isFinite(Date.parse(time)) ? new Date(time).toLocaleString('vi-VN', { timeZone: 'Asia/Ho_Chi_Minh' }) : time}</td>
                    {values.map((column, j) => <td key={applied.payloads[j].variable} className="table-num-cell">{formatTableCellNumber(column.get(time))}</td>)}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <TablePagination
            totalItems={times.length}
            page={safePage}
            pageSize={pageSize}
            onPageChange={setPage}
            onPageSizeChange={setPageSize}
            ariaLabel="Phân trang bảng dữ liệu gốc"
          />
        </div>
      )}
    </section>
  );
}
