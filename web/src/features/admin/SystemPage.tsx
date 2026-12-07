import { useEffect, useState } from 'react';
import { Database, Trash2 } from 'lucide-react';
import Metrics from './Metrics';
import { bytes, count } from './DashboardWidgets';
import { api } from '../../api';
import { confirmDialog } from '../../ConfirmDialog';
import { MetricsSkeleton } from '../../Skeleton';
import { toast } from '../../Toast';

type Cache = {
  unique_grids?: number;
  total_rows?: number;
  db_bytes?: number;
  cache_hits?: number;
  cache_misses?: number;
  gap_fills?: number;
  singleflight_deduped?: number;
  http_calls?: number;
};

export function SystemPage() {
  const [cache, setCache] = useState<Cache | null>(null);
  const [error, setError] = useState('');
  const [cacheLoading, setCacheLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const admin = '/api/v1/auth/admin';

  useEffect(() => {
    let active = true;
    api<{ shared_cache: Cache }>(`${admin}/overview`)
      .then(value => { if (active) setCache(value.shared_cache); })
      .catch(err => { if (active) setError(err instanceof Error ? err.message : String(err)); })
      .finally(() => { if (active) setCacheLoading(false); });
    return () => { active = false; };
  }, []);

  async function action(fn: () => Promise<void>, success: string) {
    setBusy(true);
    setError('');
    try {
      await fn();
      toast.success(success);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  const hits = cache?.cache_hits ?? 0;
  const misses = cache?.cache_misses ?? 0;
  const hitRate = hits + misses > 0 ? `${Math.round((hits / (hits + misses)) * 100)}%` : '—';

  return (
    <>
      {error && <p className="error" role="alert">{error}</p>}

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
                <button className="button secondary" disabled={busy} onClick={async () => {
                  if (await confirmDialog({
                    title: 'Dọn bản ghi hết hạn',
                    message: 'Dọn các bản ghi dữ liệu trực tiếp đã hết hạn khỏi bộ nhớ đệm dùng chung?',
                    confirmLabel: 'Dọn bản ghi',
                    tone: 'warning',
                  })) {
                    void action(async () => {
                      const result = await api<{ stats: Cache }>(`${admin}/shared-cache/prune`, { method: 'POST' });
                      setCache(result.stats);
                    }, 'Đã dọn bộ nhớ đệm dữ liệu trực tiếp hết hạn.');
                  }
                }}>
                  <Trash2 size={15} aria-hidden="true" /><span>Dọn bản ghi hết hạn</span>
                </button>
                <button className="button danger" disabled={busy} onClick={async () => {
                  if (await confirmDialog({
                    title: 'Xóa sạch bộ nhớ đệm',
                    message: 'Xóa toàn bộ bộ nhớ đệm dùng chung Open-Meteo và đặt lại bộ đếm thống kê?',
                    confirmLabel: 'Xóa sạch cache',
                    tone: 'danger',
                  })) {
                    void action(async () => {
                      const result = await api<{ stats: Cache }>(`${admin}/shared-cache`, { method: 'DELETE' });
                      setCache(result.stats);
                    }, 'Đã xóa sạch bộ nhớ đệm dùng chung.');
                  }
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
