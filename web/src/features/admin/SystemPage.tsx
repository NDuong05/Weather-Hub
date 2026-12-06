import { useEffect, useState } from 'react';
import { Database, Megaphone, Save, Trash2 } from 'lucide-react';
import Metrics from './Metrics';
import { bytes, count } from './DashboardWidgets';
import { api } from '../../api';
import { CardListSkeleton, MetricsSkeleton } from '../../Skeleton';
import { toast } from '../../Toast';

type Announcement = { enabled: boolean; level: 'info' | 'warning' | 'maintenance'; message: string };
type Cache = { unique_grids?: number; total_rows?: number; db_bytes?: number; cache_hits?: number; cache_misses?: number; gap_fills?: number; singleflight_deduped?: number; http_calls?: number };

export function SystemPage() {
  const [announcement, setAnnouncement] = useState<Announcement | null>(null);
  const [cache, setCache] = useState<Cache | null>(null);
  const [error, setError] = useState('');
  const [announcementLoading, setAnnouncementLoading] = useState(true);
  const [cacheLoading, setCacheLoading] = useState(true);
  const [savedAnnouncement, setSavedAnnouncement] = useState<Announcement | null>(null);
  const [busy, setBusy] = useState(false);
  const admin = '/api/v1/auth/admin';

  useEffect(() => {
    let active = true;
    api<Announcement>('/api/v1/system/announcement')
      .then(value => { if (active) { setAnnouncement(value); setSavedAnnouncement(value); } })
      .catch(() => {})
      .finally(() => { if (active) setAnnouncementLoading(false); });
    api<{ shared_cache: Cache }>(`${admin}/overview`)
      .then(value => { if (active) setCache(value.shared_cache); })
      .catch(() => {})
      .finally(() => { if (active) setCacheLoading(false); });
    return () => { active = false; };
  }, []);

  async function action(fn: () => Promise<void>, success: string) {
    setBusy(true); setError('');
    try { await fn(); toast.success(success); }
    catch (err) { const msg = err instanceof Error ? err.message : String(err); setError(msg); toast.error(msg); }
    finally { setBusy(false); }
  }

  const dirty = announcement && savedAnnouncement && JSON.stringify(savedAnnouncement) !== JSON.stringify(announcement);
  const hits = cache?.cache_hits ?? 0;
  const misses = cache?.cache_misses ?? 0;
  const hitRate = hits + misses > 0 ? `${Math.round((hits / (hits + misses)) * 100)}%` : '—';

  return (
    <>
      {error && <p className="error" role="alert">{error}</p>}

      <section className="panel">
        <div className="section-heading">
          <div>
            <h2>Banner thông báo toàn hệ thống</h2>
            <p className="muted">Hiển thị ngay trên thanh đầu trang của người dùng khi bật.</p>
          </div>
          <div className="detail-badges">
            {dirty && <span className="status-badge warning">Có thay đổi chưa lưu</span>}
            <Megaphone size={18} className="muted" aria-hidden="true" />
          </div>
        </div>
        {announcement ? (
          <form className="stack" onSubmit={event => {
            event.preventDefault();
            void action(async () => {
              const saved = await api<Announcement>(`${admin}/announcement`, {
                method: 'PUT',
                body: JSON.stringify({ enabled: announcement.enabled, level: announcement.level, message: announcement.message.trim() }),
              });
              setAnnouncement(saved);
              setSavedAnnouncement(saved);
            }, 'Đã lưu cấu hình banner thông báo.');
          }}>
            <label className="check-option">
              <input type="checkbox" checked={announcement.enabled} onChange={e => setAnnouncement({ ...announcement, enabled: e.target.checked })} />
              <span>Hiện banner thông báo trên trang làm việc</span>
            </label>
            <div className="field-grid">
              <label className="field">
                Mức độ hiển thị
                <select value={announcement.level} onChange={e => setAnnouncement({ ...announcement, level: e.target.value as Announcement['level'] })}>
                  <option value="info">Thông tin</option>
                  <option value="warning">Cảnh báo</option>
                  <option value="maintenance">Bảo trì</option>
                </select>
              </label>
            </div>
            <label className="field">
              Nội dung banner
              <textarea value={announcement.message} onChange={e => setAnnouncement({ ...announcement, message: e.target.value })} placeholder="Ví dụ: Hệ thống bảo trì định kỳ lúc 23:00…" />
            </label>
            {announcement.enabled && announcement.message.trim() && (
              <div className="system-banner-preview" role="region" aria-label="Xem trước banner">
                <small className="muted">Xem trước hiển thị:</small>
                <div className="announcement">{announcement.message.trim()}</div>
              </div>
            )}
            <div className="toolbar">
              <button className="button" disabled={busy}>
                <Save size={15} aria-hidden="true" /><span>{busy ? 'Đang lưu…' : 'Lưu thông báo'}</span>
              </button>
            </div>
          </form>
        ) : announcementLoading ? <CardListSkeleton count={1} label="Đang tải thông báo…" /> : <p className="error" role="alert">Không tải được thông báo.</p>}
      </section>

      <section className="panel">
        <div className="section-heading">
          <div>
            <h2>Bộ nhớ đệm dùng chung Open-Meteo</h2>
            <p className="muted">Giảm số lần gọi API bên ngoài và tăng tốc truy vấn trùng lặp.</p>
          </div>
          <Database size={18} className="muted" aria-hidden="true" />
        </div>
        {cache ? (
          <>
            <Metrics items={[
              ['Điểm lưới', count(cache.unique_grids ?? 0)],
              ['Bản ghi lưu trữ', count(cache.total_rows ?? 0)],
              ['Dung lượng DB', bytes(cache.db_bytes ?? 0)],
              ['Tỷ lệ Cache Hit', hitRate],
              ['Cache Hit / Miss', `${count(hits)} / ${count(misses)}`],
              ['Bù khoảng trống', count(cache.gap_fills ?? 0)],
              ['Gộp luồng trùng', count(cache.singleflight_deduped ?? 0)],
            ]} />
            <div className="danger-box">
              <h3>Bảo trì bộ nhớ đệm</h3>
              <p className="muted">Dọn bản ghi trực tiếp hết hạn để tiết kiệm dung lượng, hoặc xóa toàn bộ cache khi cần làm mới hoàn toàn.</p>
              <div className="toolbar">
                <button className="button secondary" disabled={busy} onClick={() => {
                  if (window.confirm('Dọn các bản ghi trực tiếp hết hạn?')) void action(async () => {
                    const result = await api<{ stats: Cache }>(`${admin}/shared-cache/prune`, { method: 'POST' });
                    setCache(result.stats);
                  }, 'Đã dọn bộ nhớ đệm dữ liệu trực tiếp hết hạn.');
                }}>
                  <Trash2 size={15} aria-hidden="true" /><span>Dọn bản ghi hết hạn</span>
                </button>
                <button className="button danger" disabled={busy} onClick={() => {
                  if (window.confirm('Xóa toàn bộ bộ nhớ đệm dùng chung và đặt lại bộ đếm?')) void action(async () => {
                    const result = await api<{ stats: Cache }>(`${admin}/shared-cache`, { method: 'DELETE' });
                    setCache(result.stats);
                  }, 'Đã xóa sạch bộ nhớ đệm dùng chung.');
                }}>
                  <Trash2 size={15} aria-hidden="true" /><span>Xóa sạch bộ nhớ đệm</span>
                </button>
              </div>
            </div>
          </>
        ) : cacheLoading ? <MetricsSkeleton count={6} label="Đang tải thống kê bộ nhớ đệm…" /> : <p className="error" role="alert">Không tải được thống kê bộ nhớ đệm.</p>}
      </section>
    </>
  );
}

export default SystemPage;
