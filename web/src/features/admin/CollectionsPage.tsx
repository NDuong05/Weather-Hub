import { useEffect, useState } from 'react';
import { Download, Trash2, X } from 'lucide-react';
import Metrics from './Metrics';
import { api } from '../../api';
import { MetricsSkeleton, TableSkeleton } from '../../Skeleton';
import { toast } from '../../Toast';
import { cleanPlaceName } from '../user/variableCatalog';
export { LiveSchedulesPage } from './LiveSchedulesPage';

type Job = {
  user_id: number; username: string; job_id: string; collection_id?: string | null;
  place_name?: string | null; status: string; collection_status?: string | null;
  source?: string; variable?: string; variables?: string[]; start_date?: string; end_date?: string;
  created_at?: string; updated_at?: string; completed_at?: string; error?: string | null;
  latitude?: number | null; longitude?: number | null; coverage?: number | null; progress?: number | null;
  imported_values?: number; quality_issues_count?: number; duration_seconds?: number | null; has_live_schedule?: boolean;
};
type History = { history: Job[]; cleanup_available: boolean; totals: { total_jobs: number; completed_jobs: number; running_jobs: number; failed_jobs: number; cancelled_jobs: number } };

const root = '/api/v1/auth/admin';
const parseUtc = (value: string) => new Date(/(?:z|[+-]\d\d:\d\d)$/i.test(value) ? value : `${value}Z`);
const date = (value?: string | null) => {
  if (!value) return '—';
  const parsed = parseUtc(value);
  return Number.isNaN(parsed.getTime()) ? value : parsed.toLocaleString('vi-VN', { timeZone: 'Asia/Ho_Chi_Minh' });
};
const sourceLabel = (src?: string) => ({ open_meteo: 'Open-Meteo', era5: 'ERA5', era5_land: 'ERA5-Land', mock: 'Giả lập' }[src || ''] || src || '—');
const jobStatus = (job: Job) => {
  if (job.status === 'interrupted' || job.collection_status === 'interrupted') return 'Gián đoạn';
  if (job.status === 'completed' && job.collection_status === 'partial') return 'Thiếu dữ liệu';
  return ({ completed: 'Hoàn tất', running: 'Đang chạy', queued: 'Đang chờ', cancelling: 'Đang hủy', failed: 'Thất bại', cancelled: 'Đã hủy' } as Record<string, string>)[job.status] || job.status;
};
const jobTone = (job: Job) => {
  const s = jobStatus(job);
  return s === 'Hoàn tất' ? 'success' : ['Thất bại', 'Gián đoạn'].includes(s) ? 'danger' : 'warning';
};
const message = (error: unknown) => error instanceof Error ? error.message : 'Không thể kết nối tới máy chủ.';

export function CollectionsPage() {
  const [data, setData] = useState<History | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [query, setQuery] = useState('');
  const [user, setUser] = useState('');
  const [status, setStatus] = useState('Tất cả');
  const [days, setDays] = useState('0');
  const [selected, setSelected] = useState<string | null>(null);

  const load = async () => { setData(await api<History>(`${root}/collection-history`)); };
  useEffect(() => { load().catch(e => setError(message(e))); }, []);

  const action = async (path: string, method: string, confirmation: string) => {
    if (!window.confirm(confirmation)) return;
    setBusy(true); setError('');
    try {
      const result = await api<{ deleted?: number | Record<string, number> }>(`${root}${path}`, { method });
      const msg = typeof result?.deleted === 'number' ? `Đã dọn ${result.deleted} tác vụ.` : 'Thao tác thành công.';
      toast.success(msg);
      setSelected(null); await load();
    } catch (e) { const msg = message(e); setError(msg); toast.error(msg); } finally { setBusy(false); }
  };

  const history = data?.history ?? [];
  const users = Array.from(new Set(history.map(j => j.username))).sort((a, b) => a.localeCompare(b, 'vi'));
  const rows = history.filter(j => {
    const display = jobStatus(j);
    const matchesStatus = status === 'Tất cả' || (status === 'Thất bại' ? ['Thất bại', 'Gián đoạn'].includes(display) : display === status);
    const created = j.created_at ? parseUtc(j.created_at).getTime() : NaN;
    const cutoff = days === '1' ? Math.floor((Date.now() + 7 * 3600000) / 86400000) * 86400000 - 7 * 3600000 : Date.now() - Number(days) * 86400000;
    return (!user || j.username === user) && matchesStatus && (!Number(days) || created >= cutoff) &&
      `${j.username} ${j.place_name ?? ''} ${j.job_id}`.toLocaleLowerCase().includes(query.trim().toLocaleLowerCase());
  });
  const job = rows.find(j => `${j.user_id}/${j.job_id}` === selected);

  const csv = () => {
    const fields = [
      ['Tài khoản', 'Địa điểm', 'Mã tác vụ', 'Trạng thái', 'Nguồn', 'Bắt đầu', 'Kết thúc', 'Độ phủ', 'Điểm dữ liệu', 'Tạo lúc'],
      ...rows.map(j => [j.username, j.place_name ?? '', j.job_id, jobStatus(j), j.source ?? '', j.start_date ?? '', j.end_date ?? '', j.coverage == null ? '' : `${(j.coverage * 100).toFixed(1)}%`, String(j.imported_values ?? 0), date(j.created_at)]),
    ];
    const blob = new Blob(['\ufeff' + fields.map(row => row.map(value => `"${String(value).replace(/"/g, '""')}"`).join(',')).join('\r\n')], { type: 'text/csv;charset=utf-8' });
    const url = URL.createObjectURL(blob); const link = document.createElement('a'); link.href = url; link.download = 'lich-su-thu-thap.csv'; link.click(); URL.revokeObjectURL(url);
    toast.success(`Đã xuất ${rows.length} dòng ra lich-su-thu-thap.csv.`);
  };

  return (
    <>
      {error && <p className="error" role="alert">{error}</p>}

      {!data ? (!error && (
        <div className="stack">
          <section className="panel"><MetricsSkeleton count={5} label="Đang tải tình trạng tác vụ…" /></section>
          <section className="panel"><TableSkeleton rows={6} label="Đang tải lịch sử thu thập…" /></section>
        </div>
      )) : (
        <>
          <section className="panel">
            <h2>Tình trạng tác vụ</h2>
            <Metrics items={[
              ['Tổng tác vụ', data.totals.total_jobs.toLocaleString('vi-VN')],
              ['Hoàn tất', data.totals.completed_jobs.toLocaleString('vi-VN')],
              ['Đang chạy', data.totals.running_jobs.toLocaleString('vi-VN')],
              ['Thất bại', data.totals.failed_jobs.toLocaleString('vi-VN')],
              ['Đã hủy', data.totals.cancelled_jobs.toLocaleString('vi-VN')],
            ]} />
          </section>

          <section className="panel">
            <div className="section-heading">
              <div>
                <h2>Lịch sử thu thập</h2>
                <p className="muted">Chọn một địa điểm để xem chi tiết tác vụ hoặc hủy / xóa.</p>
              </div>
              <div className="toolbar">
                <span className="badge">{rows.length}/{history.length} tác vụ</span>
                <button className="button secondary" type="button" onClick={csv} disabled={!rows.length}>
                  <Download size={15} aria-hidden="true" /><span>Xuất CSV ({rows.length})</span>
                </button>
              </div>
            </div>
            <div className="grid filter-bar">
              <label className="field">Tìm kiếm <input value={query} onChange={e => setQuery(e.target.value)} placeholder="Địa điểm, tài khoản hoặc mã tác vụ" /></label>
              <label className="field">Người dùng <select value={user} onChange={e => setUser(e.target.value)}><option value="">Tất cả người dùng</option>{users.map(u => <option key={u}>{u}</option>)}</select></label>
              <label className="field">Trạng thái <select value={status} onChange={e => setStatus(e.target.value)}>{['Tất cả', 'Hoàn tất', 'Đang chạy', 'Đang chờ', 'Thiếu dữ liệu', 'Thất bại', 'Đã hủy'].map(s => <option key={s}>{s}</option>)}</select></label>
              <label className="field">Thời gian tạo <select value={days} onChange={e => setDays(e.target.value)}><option value="0">Tất cả</option><option value="1">Hôm nay</option><option value="7">7 ngày</option><option value="30">30 ngày</option></select></label>
            </div>
            <div className="table-wrap" tabIndex={0} role="region" aria-label="Lịch sử thu thập">
              <table>
                <thead>
                  <tr><th>Địa điểm</th><th>Trạng thái</th><th>Độ phủ</th><th>Tài khoản</th><th>Khoảng yêu cầu</th><th>Tạo lúc</th><th>Cập nhật tự động</th></tr>
                </thead>
                <tbody>
                  {rows.map(j => {
                    const key = `${j.user_id}/${j.job_id}`;
                    return (
                      <tr key={key} className={selected === key ? 'selected-row' : undefined}>
                        <td><button className="text-button" aria-pressed={selected === key} onClick={() => setSelected(key)}>{cleanPlaceName(j.place_name || undefined) || j.job_id}</button></td>
                        <td><span className={`status-badge ${jobTone(j)}`}>{jobStatus(j)}</span></td>
                        <td>{j.coverage != null ? `${(j.coverage * 100).toFixed(1)}%` : j.progress != null ? `${j.progress}%` : '—'}</td>
                        <td>{j.username}</td>
                        <td>{j.start_date || '—'} → {j.end_date || '—'}</td>
                        <td>{date(j.created_at)}</td>
                        <td>{j.has_live_schedule ? <span className="badge">Có lịch</span> : <span className="muted">—</span>}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            {!rows.length && <p className="empty">Chưa có lịch sử thu thập phù hợp.</p>}
          </section>

          {job && (
            <article className="panel admin-detail-card">
              <div className="detail-header">
                <div>
                  <h2>{cleanPlaceName(job.place_name || undefined) || 'Chưa ghi nhận địa điểm'}</h2>
                  <div className="detail-badges">
                    <span className={`status-badge ${jobTone(job)}`}>{jobStatus(job)}</span>
                    <span className="badge">{sourceLabel(job.source)}</span>
                    <span className="badge">Tài khoản: {job.username}</span>
                    {job.has_live_schedule && <span className="badge">Đang gắn lịch Live</span>}
                  </div>
                </div>
                <button className="icon-button" type="button" aria-label="Đóng chi tiết tác vụ" onClick={() => setSelected(null)}><X size={18} /></button>
              </div>
              <dl className="metrics detail-metrics">
                <div><dt>Điểm quan trắc</dt><dd>{(job.imported_values ?? 0).toLocaleString('vi-VN')}</dd></div>
                <div><dt>Thời lượng</dt><dd className="detail-metric-text">{job.duration_seconds == null ? '—' : `${job.duration_seconds.toFixed(1)} giây`}</dd></div>
                <div><dt>Tọa độ</dt><dd className="detail-metric-text">{job.latitude != null && job.longitude != null ? `${job.latitude.toFixed(4)}, ${job.longitude.toFixed(4)}` : '—'}</dd></div>
                <div><dt>Cảnh báo chất lượng</dt><dd>{job.quality_issues_count ?? 0}</dd></div>
              </dl>
              <p className="muted">Mã tác vụ: <code>{job.job_id}</code> · Bắt đầu: {date(job.created_at)} · Kết thúc: {date(job.completed_at)}</p>
              {job.error && <p className="error" role="alert">{job.error}</p>}
              <div className="toolbar">
                {['queued', 'running'].includes(job.status)
                  ? <button className="button danger" disabled={busy} onClick={() => action(`/jobs/${job.user_id}/${encodeURIComponent(job.job_id)}/cancel`, 'POST', `Hủy tác vụ của ${job.username}?`)}><X size={15} aria-hidden="true" /><span>Hủy tác vụ</span></button>
                  : <button className="button danger" disabled={busy || job.status === 'cancelling' || !job.collection_status} onClick={() => action(`/collections/${job.user_id}/${encodeURIComponent(job.collection_id || job.job_id)}`, 'DELETE', `Xóa vĩnh viễn bộ dữ liệu của ${job.username}, bao gồm lịch sử và lịch cập nhật tự động liên quan?`)}><Trash2 size={15} aria-hidden="true" /><span>Xóa bộ dữ liệu</span></button>}
              </div>
            </article>
          )}

          <section className="panel danger-box">
            <div className="section-heading">
              <div>
                <h2>Thao tác toàn hệ thống</h2>
                <p className="muted">Dọn sạch các tác vụ lỗi, đã hủy hoặc gián đoạn trên toàn hệ thống cùng dữ liệu tạm liên quan.</p>
              </div>
              <button className="button danger" disabled={busy || !data?.cleanup_available} onClick={() => action('/collections/cleanup-failed', 'DELETE', 'Xóa vĩnh viễn các tác vụ lỗi, đã hủy hoặc gián đoạn trên toàn hệ thống cùng dữ liệu và lịch cập nhật tự động liên quan?')}>
                <Trash2 size={15} aria-hidden="true" /><span>Dọn tác vụ lỗi / hủy</span>
              </button>
            </div>
          </section>
        </>
      )}
    </>
  );
}

export default CollectionsPage;
