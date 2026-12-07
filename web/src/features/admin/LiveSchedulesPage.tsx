import { useEffect, useState } from 'react';
import { Pause, Play, RefreshCw, Trash2 } from 'lucide-react';
import Metrics from './Metrics';
import { api } from '../../api';
import { confirmDialog, type ConfirmOptions } from '../../ConfirmDialog';
import CustomSelect from '../../CustomSelect';
import DetailModal from '../../DetailModal';
import { MetricsSkeleton, TableSkeleton } from '../../Skeleton';
import { toast } from '../../Toast';
import TablePagination, { clampPage } from '../user/TablePagination';
import { cleanPlaceName } from '../user/variableCatalog';

type Schedule = {
  user_id: number; username: string; collection_id: string; place_name?: string;
  enabled: boolean; backed_off: boolean; disabled_reason?: string | null;
  requested_interval_hours: number; effective_interval_hours?: number | null;
  last_refreshed_at?: string | null; next_refresh_at?: string | null; idle_seconds?: number;
  user_active_live_count?: number;
};

const root = '/api/v1/auth/admin';
const intervals = [1, 3, 6, 24];
const parseUtc = (value: string) => new Date(/(?:z|[+-]\d\d:\d\d)$/i.test(value) ? value : `${value}Z`);
const date = (value?: string | null) => {
  if (!value) return '—';
  const parsed = parseUtc(value);
  return Number.isNaN(parsed.getTime()) ? value : parsed.toLocaleString('vi-VN', { timeZone: 'Asia/Ho_Chi_Minh' });
};
const liveStatus = (row: Schedule) => row.enabled ? (row.backed_off ? 'Đang tự giãn' : 'Đang bật') :
  row.disabled_reason === 'inactive_7_days' ? 'Tự tắt (7 ngày)' : row.disabled_reason === 'disabled_by_admin' ? 'Quản trị viên đã tắt' : 'Người dùng tự tắt';
const liveTone = (row: Schedule) => {
  const s = liveStatus(row);
  return s === 'Đang bật' ? 'success' : ['Đang tự giãn', 'Tự tắt (7 ngày)'].includes(s) ? 'warning' : s === 'Quản trị viên đã tắt' ? 'danger' : 'muted';
};
const message = (error: unknown) => error instanceof Error ? error.message : 'Không thể kết nối tới máy chủ.';

export function LiveSchedulesPage() {
  const [schedules, setSchedules] = useState<Schedule[] | null>(null);
  const [error, setError] = useState(''); const [busy, setBusy] = useState(false);
  const [query, setQuery] = useState(''); const [view, setView] = useState('Cần quản lý'); const [interval, setInterval] = useState('');
  const [page, setPage] = useState(1); const [pageSize, setPageSize] = useState(10);
  const [selected, setSelected] = useState<string | null>(null); const [chosen, setChosen] = useState(1);

  const load = async () => { const result = await api<{ schedules: Schedule[] }>(`${root}/live-schedules`); setSchedules(result.schedules); };
  useEffect(() => { load().catch(e => setError(message(e))); }, []);

  const action = async (path: string, method: string, confirmation: ConfirmOptions, body?: object) => {
    if (!(await confirmDialog(confirmation))) return;
    setBusy(true); setError('');
    try {
      const result = await api<{ disabled?: number; enabled?: number; deleted?: number; status?: string; added_hours?: number }>(`${root}${path}`, { method, ...(body ? { body: JSON.stringify(body), headers: { 'Content-Type': 'application/json' } } : {}) });
      const msg = result?.deleted != null ? `Đã dọn ${result.deleted} lịch.` : result?.disabled != null ? `Đã tắt ${result.disabled} lịch.` : result?.enabled != null ? `Đã bật ${result.enabled} lịch.` : result?.status === 'updated' ? `Đã cập nhật thêm ${result.added_hours ?? 0} giờ dữ liệu.` : result?.status === 'up_to_date' ? 'Dữ liệu đã ở trạng thái mới nhất.' : 'Thao tác thành công.';
      toast.success(msg);
      await load();
    } catch (e) { toast.error(message(e)); } finally { setBusy(false); }
  };

  const all = schedules ?? [];
  const active = all.filter(r => r.enabled);
  const adminDisabled = all.filter(r => !r.enabled && r.disabled_reason === 'disabled_by_admin');
  const manual = all.filter(r => !r.enabled && !r.disabled_reason);
  const matchesView = (r: Schedule, targetView: string) => {
    const s = liveStatus(r);
    if (targetView === 'Tất cả') return true;
    if (targetView === 'Cần quản lý') return s !== 'Người dùng tự tắt';
    return s === targetView;
  };
  const viewOptions = [
    'Cần quản lý',
    'Đang bật',
    'Đang tự giãn',
    'Tự tắt (7 ngày)',
    'Quản trị viên đã tắt',
    'Người dùng tự tắt',
    'Tất cả',
  ].map(label => ({
    value: label,
    label,
    meta: String(all.filter(r => matchesView(r, label)).length),
  }));
  const intervalOptions = [
    { value: '', label: 'Tất cả' },
    ...intervals.map(h => ({ value: String(h), label: `${h} giờ` })),
  ];
  const rows = all.filter(r => (
    matchesView(r, view) &&
    `${r.username} ${r.place_name ?? ''}`.toLocaleLowerCase().includes(query.trim().toLocaleLowerCase()) &&
    (!interval || String(r.effective_interval_hours) === interval)
  ));
  const row = rows.find(r => `${r.user_id}/${r.collection_id}` === selected);
  const { safePage, startIndex, endIndex } = clampPage(page, rows.length, pageSize);
  const visibleRows = rows.slice(startIndex, endIndex);
  const requested = active.reduce((n, r) => n + 24 / (r.requested_interval_hours || 1), 0);
  const effective = active.reduce((n, r) => n + 24 / (r.effective_interval_hours || r.requested_interval_hours || 1), 0);

  return (
    <>
      {error && <p className="error" role="alert">{error}</p>}

      {!schedules ? (!error && (
        <div className="stack">
          <section className="panel"><MetricsSkeleton count={4} label="Đang tải tình trạng lịch…" /></section>
          <section className="panel"><TableSkeleton rows={6} label="Đang tải danh sách lịch cập nhật…" /></section>
        </div>
      )) : (
        <>
          <section className="panel">
            <h2>Tình trạng lịch</h2>
            <Metrics items={[
              ['Đang chạy chuẩn', active.filter(r => !r.backed_off).length],
              ['Đang tự giãn', active.filter(r => r.backed_off).length],
              ['Tải ước tính / ngày', `${effective.toFixed(0)} lượt (gốc ${requested.toFixed(0)})`],
              ['Hệ thống / Admin tắt', all.filter(r => ['Tự tắt (7 ngày)', 'Quản trị viên đã tắt'].includes(liveStatus(r))).length],
            ]} />
          </section>

          <section className="panel danger-box">
            <h2>Thao tác toàn hệ thống</h2>
            <p className="muted">Dọn bản ghi lịch đã tắt thủ công hoặc tạm dừng / bật lại hàng loạt lịch cập nhật Open-Meteo.</p>
            <div className="toolbar">
              <button className="button danger" disabled={busy || !manual.length} onClick={() => void action('/live-schedules/cleanup', 'DELETE', { title: 'Dọn lịch đã tắt', message: 'Xóa các bản ghi lịch do người dùng tự tắt? Dữ liệu đã lưu không bị ảnh hưởng.', confirmLabel: 'Dọn lịch', tone: 'danger' })}>
                <Trash2 size={15} aria-hidden="true" /><span>Dọn lịch đã tắt ({manual.length})</span>
              </button>
              <button className="button danger" disabled={busy || !active.length} onClick={() => void action('/live-schedules/disable-all', 'POST', { title: 'Tạm dừng toàn bộ lịch', message: `Tắt toàn bộ ${active.length} lịch đang bật trên hệ thống?`, confirmLabel: 'Tạm dừng tất cả', tone: 'danger' })}>
                <Pause size={15} aria-hidden="true" /><span>Tạm dừng tất cả ({active.length})</span>
              </button>
              <button className="button secondary" disabled={busy || !adminDisabled.length} onClick={() => void action('/live-schedules/enable-all', 'POST', { title: 'Bật lại toàn bộ lịch', message: 'Bật lại toàn bộ lịch Quản trị viên đã tắt? Không ảnh hưởng lịch người dùng hoặc hệ thống tự tắt.', confirmLabel: 'Bật lại tất cả', tone: 'primary' })}>
                <Play size={15} aria-hidden="true" /><span>Bật lại tất cả ({adminDisabled.length})</span>
              </button>
            </div>
          </section>

          <section className="panel">
            <div className="section-heading">
              <div>
                <h2>Danh sách lịch cập nhật</h2>
                <p className="muted">Chọn một bộ dữ liệu để chạy cập nhật thủ công hoặc điều chỉnh trạng thái lịch.</p>
              </div>
              <span className="badge">{rows.length}/{all.length} lịch</span>
            </div>
            <div className="grid filter-bar live-filter-bar">
              <label className="field filter-search-field">Tìm kiếm <input value={query} onChange={e => { setQuery(e.target.value); setPage(1); }} placeholder="Tài khoản hoặc địa điểm" /></label>
              <label className="field">Chế độ xem <CustomSelect ariaLabel="Chế độ xem" value={view} options={viewOptions} onChange={value => { setView(value); setPage(1); }} /></label>
              <label className="field">Chu kỳ thực tế <CustomSelect ariaLabel="Chu kỳ thực tế" value={interval} options={intervalOptions} onChange={value => { setInterval(value); setPage(1); }} /></label>
            </div>
            <div className="table-wrap" tabIndex={0} role="region" aria-label="Lịch cập nhật">
              <table>
                <thead>
                  <tr><th>Bộ dữ liệu</th><th>Trạng thái</th><th>Chu kỳ gốc → thực tế</th><th>Chạy tiếp</th><th>Tài khoản</th><th>Cập nhật cuối</th></tr>
                </thead>
                <tbody>
                  {visibleRows.map(r => {
                    const key = `${r.user_id}/${r.collection_id}`;
                    return (
                      <tr key={key} className={selected === key ? 'selected-row' : undefined}>
                        <td>
                          <button className="text-button" aria-pressed={selected === key} onClick={() => { setSelected(key); setChosen(intervals.includes(r.requested_interval_hours) ? r.requested_interval_hours : 1); }}>
                            {cleanPlaceName(r.place_name) || r.collection_id}
                          </button>
                        </td>
                        <td><span className={`status-badge ${liveTone(r)}`}>{liveStatus(r)}</span></td>
                        <td className="table-time-cell">{r.requested_interval_hours} → {r.effective_interval_hours ?? '—'} giờ</td>
                        <td className="table-time-cell">{r.enabled ? date(r.next_refresh_at) : '—'}</td>
                        <td>{r.username}</td>
                        <td className="table-time-cell">{date(r.last_refreshed_at)}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            {!rows.length && <p className="empty">Không có lịch cập nhật phù hợp.</p>}
            <TablePagination
              totalItems={rows.length}
              page={safePage}
              pageSize={pageSize}
              onPageChange={setPage}
              onPageSizeChange={setPageSize}
              ariaLabel="Phân trang danh sách lịch cập nhật"
            />
          </section>

          <DetailModal
            open={Boolean(row)}
            onClose={() => setSelected(null)}
            disabledClose={busy}
            size="md"
            ariaLabel={row ? `Chi tiết lịch cập nhật ${cleanPlaceName(row.place_name) || row.collection_id}` : 'Chi tiết lịch cập nhật'}
            closeLabel="Đóng chi tiết lịch"
            header={row && (
              <div>
                <h2>{cleanPlaceName(row.place_name) || row.collection_id}</h2>
                <div className="detail-badges">
                  <span className={`status-badge ${liveTone(row)}`}>{liveStatus(row)}</span>
                  <span className="badge">Tài khoản: {row.username}</span>
                </div>
              </div>
            )}
          >
            {row && (
              <>
                <dl className="metrics detail-metrics">
                  <div><dt>Chu kỳ yêu cầu</dt><dd>{row.requested_interval_hours} giờ</dd></div>
                  <div><dt>Chu kỳ thực tế</dt><dd>{row.effective_interval_hours != null ? `${row.effective_interval_hours} giờ` : '—'}</dd></div>
                  <div><dt>Không hoạt động</dt><dd className="detail-metric-text">{row.idle_seconds == null ? '—' : `${Math.floor(row.idle_seconds / 3600)} giờ`}</dd></div>
                  <div><dt>Lịch đang bật của user</dt><dd>{row.user_active_live_count ?? 0}/5</dd></div>
                </dl>
                <div className="toolbar filter-bar">
                  <button className="button" disabled={busy} onClick={() => void action(`/live-schedules/${row.user_id}/${encodeURIComponent(row.collection_id)}/refresh`, 'POST', { title: 'Chạy cập nhật ngay', message: 'Chạy cập nhật dữ liệu mới nhất ngay bây giờ cho bộ dữ liệu này?', confirmLabel: 'Chạy cập nhật', tone: 'primary' })}>
                    <RefreshCw size={15} aria-hidden="true" /><span>Chạy cập nhật ngay</span>
                  </button>
                  {row.enabled ? (
                    <button className="button secondary" disabled={busy} onClick={() => void action(`/live-schedules/${row.user_id}/${encodeURIComponent(row.collection_id)}/disable`, 'POST', { title: 'Tắt lịch cập nhật', message: 'Tắt lịch tự động cập nhật cho bộ dữ liệu này?', confirmLabel: 'Tắt lịch', tone: 'warning' })}>
                      <Pause size={15} aria-hidden="true" /><span>Tắt lịch này</span>
                    </button>
                  ) : (
                    <>
                      <label className="field">Chu kỳ bật lại <CustomSelect ariaLabel="Chu kỳ bật lại" value={String(chosen)} options={intervals.map(h => ({ value: String(h), label: `${h} giờ` }))} onChange={value => setChosen(Number(value))} /></label>
                      <button className="button secondary" disabled={busy} onClick={() => void action(`/live-schedules/${row.user_id}/${encodeURIComponent(row.collection_id)}/enable`, 'POST', { title: 'Bật lại lịch cập nhật', message: `Bật lại lịch cập nhật với chu kỳ ${chosen} giờ cho bộ dữ liệu này?`, confirmLabel: 'Bật lại lịch', tone: 'primary' }, { interval_hours: chosen })}>
                        <Play size={15} aria-hidden="true" /><span>Bật lại lịch</span>
                      </button>
                    </>
                  )}
                  {(row.user_active_live_count ?? 0) >= 2 && (
                    <button className="button danger" disabled={busy} onClick={() => void action(`/live-schedules/disable-all?user_id=${row.user_id}`, 'POST', { title: `Tắt hết lịch của ${row.username}`, message: `Tắt toàn bộ lịch đang bật của tài khoản ${row.username}?`, confirmLabel: 'Tắt tất cả', tone: 'danger' })}>
                      Tắt hết lịch của {row.username}
                    </button>
                  )}
                </div>
              </>
            )}
          </DetailModal>
        </>
      )}
    </>
  );
}

export default LiveSchedulesPage;
