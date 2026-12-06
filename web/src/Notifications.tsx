import { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Bell } from 'lucide-react';
import { api } from './api';
import { useAuth } from './auth';
import { toast } from './Toast';
export default function Notifications() {
  const { user } = useAuth();
  const cache = useQueryClient();
  const announcement = useQuery({ queryKey: ['announcement'], queryFn: () => api('/api/v1/system/announcement', { passive: true }), staleTime: 30_000, retry: false });
  const feed = useQuery({ queryKey: ['notifications', user?.id], queryFn: () => api('/api/v1/system/notifications', { passive: true }), enabled: !!user, refetchInterval: 60_000, retry: false });
  const [readError, setReadError] = useState('');
  const [marking, setMarking] = useState(false);
  async function read() {
    setReadError('');
    setMarking(true);
    try {
      await api('/api/v1/system/notifications/read', { method: 'POST', body: '{}' });
      await cache.invalidateQueries({ queryKey: ['notifications'] });
      toast.success('Đã đánh dấu tất cả thông báo là đã đọc.');
    } catch (error) {
      const msg = (error as Error).message;
      setReadError(msg);
      toast.error(msg);
    } finally {
      setMarking(false);
    }
  }
  return <>
    {announcement.data?.enabled && announcement.data.message && <div className="announcement" role="status">{announcement.data.message}</div>}
    {user && <details className="notification-menu"><summary aria-label={feed.data?.unread_count ? `Thông báo hệ thống, ${feed.data.unread_count} chưa đọc` : 'Thông báo hệ thống'}><Bell size={20} />{!!feed.data?.unread_count && <span className="badge">{feed.data.unread_count}</span>}</summary><section className="panel notification-panel"><h2>Thông báo hệ thống</h2>{feed.isPending && <p role="status">Đang tải thông báo…</p>}{readError && <p className="error" role="alert">{readError}</p>}{feed.isError && <p className="error">Chưa tải được thông báo.</p>}{feed.data?.unread_count > 0 && <button className="text-button" disabled={marking} onClick={() => void read()}>{marking ? 'Đang đánh dấu…' : 'Đánh dấu tất cả đã đọc'}</button>}{feed.data?.notifications?.map((notice: any) => <article className="notice" key={notice.id}><strong>{notice.pinned ? '📌 ' : ''}{notice.title}</strong><p>{notice.message}</p><small className="muted">{new Date(notice.created_at * 1000).toLocaleString('vi-VN', { timeZone: 'Asia/Ho_Chi_Minh' })} · {({ info: 'Thông tin', warning: 'Cảnh báo', maintenance: 'Bảo trì' } as Record<string, string>)[notice.level] ?? notice.level}</small></article>)}{feed.data?.notifications?.length === 0 && <p className="muted">Chưa có thông báo.</p>}</section></details>}
  </>;
}
