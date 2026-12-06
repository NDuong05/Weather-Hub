import { useEffect, useState } from 'react';
import { Pause, Play, RefreshCw, Trash2, X } from 'lucide-react';
import Metrics from './Metrics';
import { api } from '../../api';
import { MetricsSkeleton, TableSkeleton } from '../../Skeleton';
import { toast } from '../../Toast';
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
  const [selected, setSelected] = useState<string | null>(null); const [chosen, setChosen] = useState(1);

  const load = async () => { const result = await api<{ schedules: Schedule[] }>(`${root}/live-schedules`); setSchedules(result.schedules); };
  useEffect(() => { load().catch(e => setError(message(e))); }, []);

  const action = async (path: string, method: string, confirmation: string, body?: object) => {
    if (!window.confirm(confirmation)) return;
    setBusy(true); setError('');
    try {
      const result = await api<{ disabled?: number; enabled?: number; deleted?: number; status?: string; added_hours?: number }>(`${root}${path}`, { method, ...(body ? { body: JSON.stringify(body), headers: { 'Content-Type': 'application/json' } } : {}) });
      const msg = result?.deleted != null ? `Đã dọn ${result.deleted} lịch.` : result?.disabled != null ? `Đã tắt ${result.disabled} lịch.` : result?.enabled != null ? `Đã bật ${result.enabled} lịch.` : result?.status === 'updated' ? `Đã cập nhật thêm ${result.added_hours ?? 0} giờ dữ liệu.` : result?.status === 'up_to_date' ? 'Dữ liệu đã ở trạng thái mới nhất.' : 'Thao tác thành công.';
      toast.success(msg);
      await load();
    } catch (e) { const msg = message(e); setError(msg); toast.error(msg); } finally { setBusy(false); }
  };

  const all = schedules ?? [];
  const active = all.filter(r => r.enabled);
  const adminDisabled = all.filter(r => !r.enabled && r.disabled_reason === 'disabled_by_admin');
  const manual = all.filter(r => !r.enabled && !r.disabled_reason);
  const rows = all.filter(r => {
    const s = liveStatus(r);
    return (view === 'Tất cả' || (view === 'Cần quản lý' ? s !== 'Người dùng tự tắt' : view === 'Hệ thống / quản trị viên tắt' ? ['Tự tắt (7 ngày)', 'Quản trị viên đã tắt'].includes(s) : s === view)) &&
      `${r.username} ${r.place_name ?? ''}`.toLocaleLowerCase().includes(query.trim().toLocaleLowerCase()) && (!interval || String(r.effective_interval_hours) === interval);
  });
  const row = rows.find(r => `${r.user_id}/${r.collection_id}` === selected);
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

          <section className="panel">
            <div className="section-heading">
              <div>
                <h2>Danh sách lịch cập nhật</h2>
                <p className="muted">Chọn một bộ dữ liệu để chạy cập nhật thủ công hoặc điều chỉnh trạng thái lịch.</p>
              </div>
              <span className="badge">{rows.length}/{all.length} lịch</span>
            </div>
            <div className="grid filter-bar">
              <label className="field">Chế độ xem <select value={view} onChange={e => setView(e.target.value)}>{['Cần quản lý', 'Đang bật', 'Đang tự giãn', 'Hệ thống / quản trị viên tắt', 'Tất cả'].map(v => <option key={v}>{v}</option>)}</select></label>
              <label className="field">Tìm kiếm <input value={query} onChange={e => setQuery(e.target.value)} placeholder="Tài khoản hoặc địa điểm" /></label>
              <label className="field">Chu kỳ thực tế <select value={interval} onChange={e => setInterval(e.target.value)}><option value="">Tất cả</option>{intervals.map(h => <option key={h} value={h}>{h} giờ</option>)}</select></label>
            </div>
            <div className="table-wrap" tabIndex={0} role="region" aria-label="Lịch cập nhật">
              <table>
                <thead>
                  <tr><th>Bộ dữ liệu</th><th>Trạng thái</th><th>Chu kỳ gốc → thực tế</th><th>Chạy tiếp</th><th>Tài khoản</th><th>Cập nhật cuối</th></tr>
                </thead>
                <tbody>
                  {rows.map(r => {
                    const key = `${r.user_id}/${r.collection_id}`;
                    return (
                      <tr key={key} className={selected === key ? 'selected-row' : undefined}>
                        <td>
                          <button className="text-button" aria-pressed={selected === key} onClick={() => { setSelected(key); setChosen(intervals.includes(r.requested_interval_hours) ? r.requested_interval_hours : 1); }}>
                            {cleanPlaceName(r.place_name) || r.collection_id}
                          </button>
                        </td>
                        <td><span className={`status-badge ${liveTone(r)}`}>{liveStatus(r)}</span></td>
                        <td>{r.requested_interval_hours} → {r.effective_interval_hours ?? '—'} giờ</td>
                        <td>{r.enabled ? date(r.next_refresh_at) : '—'}</td>
                        <td>{r.username}</td>
                        <td>{date(r.last_refreshed_at)}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            {!rows.length && <p className="empty">Không có lịch cập nhật phù hợp.</p>}
          </section>

          {row && (
            <article className="panel admin-detail-card">
              <div className="detail-header">
                <div>
                  <h2>{cleanPlaceName(row.place_name) || row.collection_id}</h2>
                  <div className="detail-badges">
                    <span className={`status-badge ${liveTone(row)}`}>{liveStatus(row)}</span>
                    <span className="badge">Tài khoản: {row.username}</span>
                  </div>
                </div>
                <button className="icon-button" type="button" aria-label="Đóng chi tiết lịch" onClick={() => setSelected(null)}><X size={18} /></button>
              </div>
              <dl className="metrics detail-metrics">
                <div><dt>Chu kỳ yêu cầu</dt><dd>{row.requested_interval_hours} giờ</dd></div>
                <div><dt>Chu kỳ thực tế</dt><dd>{row.effective_interval_hours != null ? `${row.effective_interval_hours} giờ` : '—'}</dd></div>
                <div><dt>Không hoạt động</dt><dd className="detail-metric-text">{row.idle_seconds == null ? '—' : `${Math.floor(row.idle_seconds / 3600)} giờ`}</dd></div>
                <div><dt>Lịch đang bật của user</dt><dd>{row.user_active_live_count ?? 0}/5</dd></div>
              </dl>
              <div className="toolbar filter-bar">
                <button className="button" disabled={busy} onClick={() => action(`/live-schedules/${row.user_id}/${encodeURIComponent(row.collection_id)}/refresh`, 'POST', 'Chạy cập nhật ngay cho bộ dữ liệu này?')}>
                  <RefreshCw size={15} aria-hidden="true" /><span>Chạy cập nhật ngay</span>
                </button>
                {row.enabled ? (
                  <button className="button secondary" disabled={busy} onClick={() => action(`/live-schedules/${row.user_id}/${encodeURIComponent(row.collection_id)}/disable`, 'POST', 'Tắt lịch cập nhật này?')}>
                    <Pause size={15} aria-hidden="true" /><span>Tắt lịch này</span>
                  </button>
                ) : (
                  <>
                    <label className="field">Chu kỳ bật lại <select value={chosen} onChange={e => setChosen(Number(e.target.value))}>{intervals.map(h => <option key={h} value={h}>{h} giờ</option>)}</select></label>
                    <button className="button secondary" disabled={busy} onClick={() => action(`/live-schedules/${row.user_id}/${encodeURIComponent(row.collection_id)}/enable`, 'POST', 'Bật lại lịch cập nhật này?', { interval_hours: chosen })}>
                      <Play size={15} aria-hidden="true" /><span>Bật lại lịch</span>
                    </button>
                  </>
                )}
                {(row.user_active_live_count ?? 0) >= 2 && (
                  <button className="button danger" disabled={busy} onClick={() => action(`/live-schedules/disable-all?user_id=${row.user_id}`, 'POST', `Tắt toàn bộ lịch đang bật của ${row.username}?`)}>
                    Tắt hết lịch của {row.username}
                  </button>
                )}
              </div>
            </article>
          )}

          <section className="panel danger-box">
            <h2>Thao tác toàn hệ thống</h2>
            <p className="muted">Dọn bản ghi lịch đã tắt thủ công hoặc tạm dừng / bật lại hàng loạt lịch cập nhật Open-Meteo.</p>
            <div className="toolbar">
              <button className="button danger" disabled={busy || !manual.length} onClick={() => action('/live-schedules/cleanup', 'DELETE', 'Xóa các bản ghi lịch do người dùng tự tắt? Dữ liệu đã lưu không bị ảnh hưởng.')}>
                <Trash2 size={15} aria-hidden="true" /><span>Dọn lịch đã tắt ({manual.length})</span>
              </button>
              <button className="button danger" disabled={busy || !active.length} onClick={() => action('/live-schedules/disable-all', 'POST', `Tắt toàn bộ ${active.length} lịch đang bật trên hệ thống?`)}>
                <Pause size={15} aria-hidden="true" /><span>Tạm dừng tất cả ({active.length})</span>
              </button>
              <button className="button secondary" disabled={busy || !adminDisabled.length} onClick={() => action('/live-schedules/enable-all', 'POST', 'Bật lại toàn bộ lịch Quản trị viên đã tắt? Không ảnh hưởng lịch người dùng hoặc hệ thống tự tắt.')}>
                <Play size={15} aria-hidden="true" /><span>Bật lại tất cả ({adminDisabled.length})</span>
              </button>
            </div>
          </section>
        </>
      )}
    </>
  );
}

export default LiveSchedulesPage;
