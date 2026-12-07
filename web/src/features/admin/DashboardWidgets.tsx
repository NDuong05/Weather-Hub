import { useState } from 'react';
import { Activity, Cloud, RefreshCw, Server } from 'lucide-react';
import CustomSelect from '../../CustomSelect';
import type { Overview, Job, Schedule } from './adminTypes';

export const count = (value?: number) => value == null ? '—' : value.toLocaleString('vi-VN');
export const bytes = (value?: number) => {
  if (!value) return '0 B';
  const units = ['B', 'KB', 'MB', 'GB', 'TB'];
  const i = Math.min(Math.floor(Math.log(value) / Math.log(1024)), units.length - 1);
  return `${(value / 1024 ** i).toLocaleString('vi-VN', { maximumFractionDigits: 1 })} ${units[i]}`;
};
export const date = (value?: string | number | null) => {
  if (!value) return '—';
  const d = new Date(typeof value === 'number' ? value * 1000 : /Z|[+-]\d\d:\d\d$/i.test(value) ? value : `${value}Z`);
  return Number.isNaN(d.getTime()) ? '—' : d.toLocaleString('vi-VN', { timeZone: 'Asia/Ho_Chi_Minh' });
};

export function Health({ data, onPing, ping, pingBusy }: { data: Overview; onPing: () => void; ping: string; pingBusy: boolean }) {
  const scheduler = data.scheduler_status || {};
  const running = Boolean(scheduler.running);
  const lastError = typeof scheduler.last_error === 'string' ? scheduler.last_error : '';
  return (
    <section className="admin-health panel" aria-label="Tình trạng hạ tầng">
      <div className="health-item">
        <span className="health-label"><Server size={13} aria-hidden="true" /> Backend API</span>
        <span className="status-badge success">● Trực tuyến</span>
        <small className="muted">Dịch vụ cốt lõi đang sẵn sàng</small>
      </div>
      <div className="health-item">
        <span className="health-label"><Activity size={13} aria-hidden="true" /> Live Scheduler</span>
        <span className={`status-badge ${lastError ? 'warning' : running ? 'success' : 'danger'}`}>
          {running ? '● Đang chạy' : '● Chưa chạy'}{lastError ? ' · Có lỗi gần đây' : ''}
        </span>
        <small className="muted">
          Quét gần nhất: {date(typeof scheduler.last_tick_at === 'string' ? scheduler.last_tick_at : null)} · Lần tới: {date(typeof scheduler.next_run_at === 'string' ? scheduler.next_run_at : null)}
        </small>
      </div>
      <div className="health-item">
        <span className="health-label"><Cloud size={13} aria-hidden="true" /> Nguồn dữ liệu</span>
        <strong>Open-Meteo GFS Global</strong>
        <small className="muted">{ping || 'Chưa kiểm tra kết nối'}</small>
      </div>
      <button className="button secondary" type="button" onClick={onPing} disabled={pingBusy}>
        <RefreshCw size={15} className={pingBusy ? 'spin-icon' : undefined} aria-hidden="true" />
        <span>{pingBusy ? 'Đang kiểm tra…' : 'Kiểm tra kết nối'}</span>
      </button>
      {lastError && <p className="error full-width" role="alert">Lỗi scheduler gần đây: {lastError}</p>}
    </section>
  );
}

export function TrendChart({ jobs }: { jobs: Job[] }) {
  const [period, setPeriod] = useState(7);
  const days = Array.from({ length: period }, (_, index) => {
    const d = new Date();
    d.setHours(0, 0, 0, 0);
    d.setDate(d.getDate() - period + index + 1);
    return d;
  });
  const values = days.map(day => {
    const key = day.toLocaleDateString('sv-SE', { timeZone: 'Asia/Ho_Chi_Minh' });
    const rows = jobs.filter(job =>
      job.created_at &&
      new Date(/Z|[+-]\d\d:\d\d$/i.test(job.created_at) ? job.created_at : `${job.created_at}Z`)
        .toLocaleDateString('sv-SE', { timeZone: 'Asia/Ho_Chi_Minh' }) === key
    );
    return {
      label: day.toLocaleDateString('vi-VN', { day: '2-digit', month: '2-digit' }),
      complete: rows.filter(j => j.status === 'completed').length,
      running: rows.filter(j => ['queued', 'running'].includes(j.status || '')).length,
      failed: rows.filter(j => ['failed', 'cancelled', 'interrupted'].includes(j.status || '') || j.collection_status === 'interrupted').length,
    };
  });
  const max = Math.max(1, ...values.map(v => v.complete + v.running + v.failed));
  const totals = values.reduce(
    (acc, v) => ({ complete: acc.complete + v.complete, running: acc.running + v.running, failed: acc.failed + v.failed }),
    { complete: 0, running: 0, failed: 0 },
  );
  const labelStride = period <= 7 ? 1 : period <= 14 ? 2 : 5;

  return (
    <section className="panel chart-card">
      <div className="section-heading">
        <div>
          <h2>Xu hướng thu thập</h2>
          <p className="muted">Số tác vụ theo ngày và trạng thái trong {period} ngày qua</p>
        </div>
        <CustomSelect
          compact
          ariaLabel="Khoảng thời gian biểu đồ"
          value={String(period)}
          options={[
            { value: '7', label: '7 ngày' },
            { value: '14', label: '14 ngày' },
            { value: '30', label: '30 ngày' },
          ]}
          onChange={value => setPeriod(Number(value))}
        />
      </div>
      <div className="chart-legend">
        <span className="legend-success">Hoàn tất ({totals.complete})</span>
        <span className="legend-warning">Đang xử lý ({totals.running})</span>
        <span className="legend-danger">Lỗi / hủy ({totals.failed})</span>
      </div>
      <div className="bar-chart" aria-label={`Xu hướng thu thập trong ${period} ngày`}>
        {values.map((value, idx) => {
          const total = value.complete + value.running + value.failed;
          const showLabel = idx % labelStride === 0 || idx === values.length - 1;
          return (
            <div className="bar-column" key={value.label}>
              <div className="bar-stack" title={`${value.label}: ${total} tác vụ (${value.complete} hoàn tất, ${value.running} đang chạy, ${value.failed} lỗi/hủy)`}>
                <i className="bar-success" style={{ height: `${(value.complete / max) * 100}%` }} />
                <i className="bar-warning" style={{ height: `${(value.running / max) * 100}%` }} />
                <i className="bar-danger" style={{ height: `${(value.failed / max) * 100}%` }} />
              </div>
              <small>{showLabel ? value.label : ''}</small>
            </div>
          );
        })}
      </div>
    </section>
  );
}

export function LiveChart({ schedules }: { schedules: Schedule[] }) {
  const groups = [
    { label: 'Đang bật', value: schedules.filter(row => row.enabled && !row.backed_off).length, tone: 'success' },
    { label: 'Tự giãn', value: schedules.filter(row => row.enabled && row.backed_off).length, tone: 'warning' },
    { label: 'Hệ thống tắt', value: schedules.filter(row => !row.enabled && ['inactive_7_days', 'disabled_by_admin'].includes(row.disabled_reason || '')).length, tone: 'danger' },
    { label: 'Người dùng tắt', value: schedules.filter(row => !row.enabled && !row.disabled_reason).length, tone: 'muted' },
  ];
  const totalCount = schedules.length;
  const scale = Math.max(1, totalCount);

  return (
    <section className="panel chart-card">
      <div className="section-heading">
        <div>
          <h2>Phân bố lịch Live</h2>
          <p className="muted">Trạng thái cập nhật tự động hiện tại</p>
        </div>
        <span className="badge">{totalCount} lịch</span>
      </div>
      {totalCount === 0 ? (
        <p className="empty">Chưa có lịch cập nhật tự động nào được cấu hình.</p>
      ) : (
        <div className="live-bars">
          {groups.map(group => {
            const pct = Math.round((group.value / scale) * 100);
            return (
              <div className="live-bar-row" key={group.label} title={`${group.label}: ${group.value} (${pct}%)`}>
                <span>{group.label}</span>
                <div><i className={`live-bar ${group.tone}`} style={{ width: `${group.value ? Math.max(4, pct) : 0}%` }} /></div>
                <strong>{group.value}</strong>
              </div>
            );
          })}
        </div>
      )}
    </section>
  );
}
