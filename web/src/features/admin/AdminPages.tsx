import { useCallback, useEffect, useState } from 'react';
import { RefreshCw } from 'lucide-react';
import Metrics from './Metrics';
import { api } from '../../api';
import { ChartSkeleton, MetricsSkeleton } from '../../Skeleton';
import { toast } from '../../Toast';
import { UsersPage } from './UsersPage';
import { CollectionsPage } from './CollectionsPage';
import { LiveSchedulesPage } from './LiveSchedulesPage';
import { NotificationsPage } from './NotificationsPage';
import { SystemPage } from './SystemPage';
import { PosterPage } from './PosterPage';
import { EraAdminPage } from './EraAdminPage';
import { bytes, count, date, Health, LiveChart, TrendChart } from './DashboardWidgets';
import type { AuditLog, History, Overview, Schedule } from './adminTypes';

const actionNames: Record<string, string> = {
  create_user: 'Tạo tài khoản',
  update_user: 'Cập nhật tài khoản',
  reset_password: 'Đặt lại mật khẩu',
  revoke_sessions: 'Thu hồi phiên',
  delete_user: 'Xóa tài khoản',
  cancel_job: 'Hủy tác vụ',
  delete_collection: 'Xóa bộ dữ liệu',
  cleanup_failed_collections: 'Dọn tác vụ lỗi',
  disable_live_schedule: 'Tắt lịch Live',
  enable_live_schedule: 'Bật lịch Live',
  refresh_live_schedule: 'Cập nhật lịch Live',
  update_system_announcement: 'Cập nhật banner',
  create_notification: 'Đăng thông báo',
  update_notification: 'Cập nhật thông báo',
  delete_notification: 'Xóa thông báo',
  prune_shared_cache: 'Dọn Shared Cache',
  clear_shared_cache: 'Xóa Shared Cache',
};
const actionLabel = (value: string) => actionNames[value] || value.replaceAll('_', ' ');

function Attention({ history, schedules }: { history: History; schedules: Schedule[] }) {
  const now = Date.now();
  const parse = (v?: string) => (v ? new Date(/Z|[+-]\d\d:\d\d$/i.test(v) ? v : `${v}Z`).getTime() : 0);
  const alerts = [
    ['Thất bại trong 48 giờ', history.history.filter(j => ['failed', 'interrupted'].includes(j.status || '') && now - parse(j.updated_at) < 48 * 3600000).length, 'danger'],
    ['Tác vụ treo quá 1 giờ', history.history.filter(j => ['queued', 'running'].includes(j.status || '') && now - parse(j.updated_at) >= 3600000).length, 'warning'],
    ['Lịch đang tự giãn chu kỳ', schedules.filter(s => s.enabled && s.backed_off).length, 'warning'],
    ['Lịch tự tắt sau 7 ngày', schedules.filter(s => !s.enabled && s.disabled_reason === 'inactive_7_days').length, 'danger'],
  ] as const;
  const activeCount = alerts.filter(([, value]) => value > 0).length;

  return (
    <section className="panel attention-panel">
      <div className="section-heading">
        <div>
          <h2>Cần chú ý ngay</h2>
          <p className="muted">Các tín hiệu bất thường cần quản trị viên kiểm tra</p>
        </div>
        <span className={`status-badge ${activeCount ? 'warning' : 'success'}`}>
          {activeCount ? `${activeCount} cảnh báo` : 'Ổn định'}
        </span>
      </div>
      {activeCount === 0 ? (
        <p className="empty success-empty">✓ Hệ thống vận hành ổn định, chưa phát hiện cảnh báo nào.</p>
      ) : (
        <div className="attention-list">
          {alerts.filter(([, value]) => value > 0).map(([label, value, tone]) => (
            <div className="attention-row" key={label}>
              <span className={`status-badge ${tone}`}>{value}</span>
              <span>{label}</span>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}

export default function AdminPages({ page, theme, onThemeChange }: { page: string; theme: string; onThemeChange: (next: string) => void }) {
  switch (page) {
    case 'accounts': case 'users': return <UsersPage />;
    case 'collections': return <CollectionsPage />;
    case 'live': case 'live-schedules': return <LiveSchedulesPage />;
    case 'notifications': return <NotificationsPage />;
    case 'poster': return <PosterPage theme={theme} onThemeChange={onThemeChange} />;
    case 'era': return <EraAdminPage />;
    case 'system': return <SystemPage />;
    case 'overview': return <OverviewPage />;
    default: return <section className="panel"><h1>Không tìm thấy trang quản trị</h1></section>;
  }
}

function OverviewPage() {
  const [data, setData] = useState<Overview | null>(null);
  const [history, setHistory] = useState<History | null>(null);
  const [schedules, setSchedules] = useState<Schedule[]>([]);
  const [error, setError] = useState('');
  const [ping, setPing] = useState('');
  const [pingBusy, setPingBusy] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [auditLogs, setAuditLogs] = useState<AuditLog[] | null>(null);
  const [auditExpanded, setAuditExpanded] = useState(false);
  const [auditBusy, setAuditBusy] = useState(false);

  const load = useCallback(async () => {
    setRefreshing(true);
    setError('');
    try {
      const [overview, jobs, live] = await Promise.all([
        api<Overview>('/api/v1/auth/admin/overview'),
        api<History>('/api/v1/auth/admin/collection-history'),
        api<{ schedules: Schedule[] }>('/api/v1/auth/admin/live-schedules'),
      ]);
      setData(overview);
      setHistory(jobs);
      setSchedules(live.schedules);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Không tải được tổng quan.');
    } finally {
      setRefreshing(false);
    }
  }, []);

  useEffect(() => { void load(); }, [load]);

  const toggleAudit = async () => {
    if (auditExpanded) {
      setAuditExpanded(false);
      return;
    }
    setAuditBusy(true);
    try {
      const res = await api<{ logs: AuditLog[] }>('/api/v1/auth/admin/audit-logs?limit=100');
      setAuditLogs(res.logs);
      setAuditExpanded(true);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Không tải được nhật ký.');
    } finally {
      setAuditBusy(false);
    }
  };

  const pingServices = async () => {
    setPingBusy(true);
    try {
      const result = await api<any>('/api/v1/auth/admin/health/ping', { method: 'POST', body: '{}' });
      const text = result.open_meteo.ok ? `Sẵn sàng · ${result.open_meteo.latency_ms ?? '—'} ms` : result.open_meteo.detail || 'Không kết nối được';
      setPing(text);
      if (result.open_meteo.ok) toast.success(`Open-Meteo phản hồi (${result.open_meteo.latency_ms ?? '—'} ms).`, 'Kết nối ổn định');
      else toast.error(text, 'Lỗi kết nối Open-Meteo');
    } catch (e) {
      const msg = e instanceof Error ? e.message : 'Không kiểm tra được kết nối.';
      setPing(msg);
      toast.error(msg);
    } finally {
      setPingBusy(false);
    }
  };

  const shownLogs = auditExpanded ? (auditLogs ?? []) : (data?.recent_audit_logs ?? []).slice(0, 6);

  return (
    <>
      {error && <p className="error" role="alert">{error}</p>}
      {!data && !error && (
        <div className="stack">
          <section className="panel"><MetricsSkeleton count={6} label="Đang tải tổng quan hệ thống…" /></section>
          <div className="admin-chart-grid">
            <section className="panel"><ChartSkeleton height={210} label="Đang tải biểu đồ xu hướng…" /></section>
            <section className="panel"><ChartSkeleton height={210} label="Đang tải biểu đồ lịch trực tiếp…" /></section>
          </div>
        </div>
      )}
      {data && history && (
        <>
          <Health data={data} onPing={() => void pingServices()} ping={ping} pingBusy={pingBusy} />
          <section className="panel">
            <div className="section-heading">
              <h2>Chỉ số vận hành</h2>
              <button className="button secondary" type="button" disabled={refreshing} onClick={() => void load()}>
                <RefreshCw size={15} className={refreshing ? 'spin-icon' : undefined} aria-hidden="true" />
                <span>{refreshing ? 'Đang tải…' : 'Làm mới'}</span>
              </button>
            </div>
            <Metrics items={[
              ['Người dùng', count(data.total_users)],
              ['Hoạt động 7 ngày', count(data.active_7d_users)],
              ['Phiên đang mở', count(data.active_sessions)],
              ['Bộ dữ liệu', count(data.total_collections)],
              ['Điểm quan trắc', count(data.total_observations)],
              ['Lưu trữ', bytes(data.total_storage_bytes)],
            ]} />
          </section>
          <div className="admin-chart-grid">
            <TrendChart jobs={history.history} />
            <LiveChart schedules={schedules} />
          </div>
          <div className="admin-lower-grid">
            <Attention history={history} schedules={schedules} />
            <section className="panel audit-panel">
              <div className="section-heading">
                <div>
                  <h2>Nhật ký quản trị gần đây</h2>
                  <p className="muted">{auditExpanded ? `Đang hiển thị ${shownLogs.length} mục gần nhất` : 'Các thao tác quản trị mới nhất'}</p>
                </div>
                <button className="button secondary" type="button" disabled={auditBusy} onClick={() => void toggleAudit()}>
                  {auditBusy ? 'Đang tải…' : auditExpanded ? 'Thu gọn' : 'Xem tối đa 100 mục'}
                </button>
              </div>
              {shownLogs.length ? (
                <div className="audit-list audit-list-scroll">
                  {shownLogs.map(log => (
                    <article key={log.id}>
                      <strong>{actionLabel(log.action)}</strong>
                      <span>{log.actor_username} · {log.target_type} {log.target_id}</span>
                      <time>{date(log.created_at)}</time>
                      {log.detail && <small>{log.detail}</small>}
                    </article>
                  ))}
                </div>
              ) : (
                <p className="empty">Chưa có nhật ký quản trị nào.</p>
              )}
            </section>
          </div>
        </>
      )}
      {data && !history && <section className="panel"><ChartSkeleton height={210} label="Đang tải dữ liệu vận hành…" /></section>}
    </>
  );
}
