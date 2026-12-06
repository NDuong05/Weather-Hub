import { useEffect, useState } from 'react';
import type { FormEvent } from 'react';
import { Eye, EyeOff, Pin, PinOff, Send, Trash2 } from 'lucide-react';
import { api } from '../../api';
import { CardListSkeleton } from '../../Skeleton';
import { toast } from '../../Toast';

type Category = 'announcement' | 'changelog';
type Level = 'info' | 'warning' | 'maintenance';
type Notification = {
  id: number;
  title: string;
  message: string;
  category: Category;
  level: Level;
  pinned: boolean;
  is_active: boolean;
  read_count: number;
  created_at: number;
};

const categories: Record<Category, string> = { announcement: 'Thông báo', changelog: 'Dòng thời gian' };
const levels: Record<Level, string> = { info: 'Thông tin', warning: 'Cảnh báo', maintenance: 'Bảo trì' };
const levelTone: Record<Level, string> = { info: 'success', warning: 'warning', maintenance: 'danger' };
const endpoint = '/api/v1/auth/admin/notifications';

export function NotificationsPage() {
  const [notifications, setNotifications] = useState<Notification[]>([]);
  const [title, setTitle] = useState('');
  const [message, setMessage] = useState('');
  const [category, setCategory] = useState<Category>('announcement');
  const [level, setLevel] = useState<Level>('info');
  const [pinned, setPinned] = useState(false);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  async function load() {
    setLoading(true);
    try {
      const result = await api<{ notifications: Notification[] }>(endpoint);
      setNotifications(result.notifications);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Không tải được danh sách thông báo.');
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => { void load(); }, []);

  async function create(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const cleanTitle = title.trim();
    const cleanMessage = message.trim();
    if (!cleanTitle || !cleanMessage) {
      const msg = 'Vui lòng nhập tiêu đề và nội dung thông báo.';
      setError(msg);
      toast.warning(msg);
      return;
    }
    setBusy(true); setError('');
    try {
      await api(endpoint, { method: 'POST', body: JSON.stringify({ title: cleanTitle, message: cleanMessage, category, level, pinned }) });
      setTitle(''); setMessage(''); setCategory('announcement'); setLevel('info'); setPinned(false);
      toast.success('Đã đăng thông báo mới.');
      await load();
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Không đăng được thông báo.';
      setError(msg);
      toast.error(msg);
    } finally {
      setBusy(false);
    }
  }

  async function update(notification: Notification, changes: { is_active?: boolean; pinned?: boolean }) {
    setBusy(true); setError('');
    try {
      await api(`${endpoint}/${notification.id}`, { method: 'PATCH', body: JSON.stringify(changes) });
      if (changes.is_active !== undefined) toast.info(changes.is_active ? 'Đã bật hiển thị thông báo.' : 'Đã ẩn thông báo.');
      if (changes.pinned !== undefined) toast.info(changes.pinned ? 'Đã ghim thông báo lên đầu.' : 'Đã bỏ ghim thông báo.');
      await load();
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Không cập nhật được thông báo.';
      setError(msg);
      toast.error(msg);
    } finally {
      setBusy(false);
    }
  }

  async function remove(notification: Notification) {
    if (!window.confirm(`Xóa vĩnh viễn thông báo “${notification.title}”?`)) return;
    setBusy(true); setError('');
    try {
      await api(`${endpoint}/${notification.id}`, { method: 'DELETE' });
      toast.success('Đã xóa thông báo.');
      await load();
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Không xóa được thông báo.';
      setError(msg);
      toast.error(msg);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div>
      {error && <p className="error" role="alert">{error}</p>}

      <div className="work-columns">
        <section className="panel" aria-labelledby="notification-form-heading">
          <h2 id="notification-form-heading">Soạn thông báo mới</h2>
          <form className="data-filters" onSubmit={create} aria-busy={busy}>
            <label className="field full-width">Tiêu đề <input value={title} onChange={(event) => setTitle(event.target.value)} maxLength={160} required placeholder="Nhập tiêu đề ngắn gọn, dễ hiểu" /></label>
            <label className="field">Loại <select value={category} onChange={(event) => setCategory(event.target.value as Category)}>
              {Object.entries(categories).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </select></label>
            <label className="field">Mức độ <select value={level} onChange={(event) => setLevel(event.target.value as Level)}>
              {Object.entries(levels).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </select></label>
            <label className="field full-width">Nội dung <textarea value={message} onChange={(event) => setMessage(event.target.value)} maxLength={4000} required placeholder="Nội dung chi tiết gửi đến người dùng…" /></label>
            <label className="check-option full-width"><input type="checkbox" checked={pinned} onChange={(event) => setPinned(event.target.checked)} /><span>Ghim lên đầu danh sách thông báo</span></label>
            <div className="full-width">
              <button className="button" type="submit" disabled={busy}>
                <Send size={15} aria-hidden="true" /><span>{busy ? 'Đang đăng…' : 'Đăng thông báo'}</span>
              </button>
            </div>
          </form>
        </section>

        <section className="panel" aria-labelledby="notification-list-heading">
          <div className="section-heading">
            <div>
              <h2 id="notification-list-heading">Thông báo đã đăng</h2>
              <p className="muted">Quản lý hiển thị, ghim và lượt xem thực tế</p>
            </div>
            <span className="badge">{notifications.length} mục</span>
          </div>
          {loading ? <CardListSkeleton count={3} label="Đang tải danh sách thông báo…" /> : notifications.length === 0 ? (!error && <p className="empty">Chưa có thông báo nào.</p>) : (
            <div className="stack">
              {notifications.map((notification) => (
                <article className="inset notification-card" key={notification.id}>
                  <div className="section-heading">
                    <h3>{notification.title}</h3>
                    <div className="detail-badges">
                      {notification.pinned && <span className="badge">Đã ghim</span>}
                      <span className="badge">{categories[notification.category]}</span>
                      <span className={`status-badge ${levelTone[notification.level]}`}>{levels[notification.level]}</span>
                      <span className={`status-badge ${notification.is_active ? 'success' : 'muted'}`}>{notification.is_active ? 'Đang hiện' : 'Đang ẩn'}</span>
                    </div>
                  </div>
                  <p className="notification-body">{notification.message}</p>
                  <div className="notification-footer">
                    <small className="muted">
                      Đã đọc {notification.read_count.toLocaleString('vi-VN')} · {new Date(notification.created_at * 1000).toLocaleString('vi-VN', { timeZone: 'Asia/Ho_Chi_Minh' })}
                    </small>
                    <div className="toolbar">
                      <button className="button secondary" type="button" disabled={busy} onClick={() => void update(notification, { is_active: !notification.is_active })}>
                        {notification.is_active ? <><EyeOff size={14} aria-hidden="true" /><span>Ẩn</span></> : <><Eye size={14} aria-hidden="true" /><span>Hiện</span></>}
                      </button>
                      <button className="button secondary" type="button" disabled={busy} onClick={() => void update(notification, { pinned: !notification.pinned })}>
                        {notification.pinned ? <><PinOff size={14} aria-hidden="true" /><span>Bỏ ghim</span></> : <><Pin size={14} aria-hidden="true" /><span>Ghim</span></>}
                      </button>
                      <button className="button danger" type="button" disabled={busy} onClick={() => void remove(notification)}>
                        <Trash2 size={14} aria-hidden="true" /><span>Xóa</span>
                      </button>
                    </div>
                  </div>
                </article>
              ))}
            </div>
          )}
        </section>
      </div>
    </div>
  );
}

export default NotificationsPage;
