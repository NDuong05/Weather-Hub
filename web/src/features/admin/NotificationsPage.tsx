import { useEffect, useState } from 'react';
import type { FormEvent } from 'react';
import {
  Bot,
  Eye,
  EyeOff,
  Globe,
  Pin,
  PinOff,
  Search,
  Send,
  Trash2,
  User,
  Users,
  X,
} from 'lucide-react';
import { api } from '../../api';
import { confirmDialog } from '../../ConfirmDialog';
import CustomSelect from '../../CustomSelect';
import { CardListSkeleton } from '../../Skeleton';
import { toast } from '../../Toast';

type Category = 'announcement' | 'changelog';
type Level = 'info' | 'warning' | 'maintenance';
type Scope = 'global' | 'personal';
type Source = 'manual' | 'system';
type ListFilter = 'all' | 'global' | 'personal' | 'system';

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
  scope?: Scope;
  source?: Source;
  recipient_user_id?: number | null;
  recipient_username?: string | null;
  recipient_display_name?: string | null;
  event_type?: string | null;
};

type UserOption = {
  id: number;
  username: string;
  display_name?: string | null;
  is_admin?: boolean;
  is_active?: boolean;
};

const categories: Record<Category, string> = { announcement: 'Thông báo', changelog: 'Dòng thời gian' };
const levels: Record<Level, string> = { info: 'Thông tin', warning: 'Cảnh báo', maintenance: 'Bảo trì' };
const levelTone: Record<Level, string> = { info: 'success', warning: 'warning', maintenance: 'danger' };
const endpoint = '/api/v1/auth/admin/notifications';

function recipientDisplayLabel(notification: Notification) {
  if (notification.recipient_display_name && notification.recipient_username) {
    return `${notification.recipient_display_name} (@${notification.recipient_username})`;
  }
  if (notification.recipient_username) return `@${notification.recipient_username}`;
  if (notification.recipient_user_id != null) return `User #${notification.recipient_user_id}`;
  return 'Toàn hệ thống';
}

export function NotificationsPage() {
  const [notifications, setNotifications] = useState<Notification[]>([]);
  const [users, setUsers] = useState<UserOption[]>([]);
  const [targetScope, setTargetScope] = useState<Scope>('global');
  const [selectedUserIds, setSelectedUserIds] = useState<number[]>([]);
  const [userQuery, setUserQuery] = useState('');
  const [listFilter, setListFilter] = useState<ListFilter>('all');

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
      const [notiResult, usersResult] = await Promise.all([
        api<{ notifications: Notification[] }>(endpoint),
        api<{ users: UserOption[] }>('/api/v1/auth/users').catch(() => ({ users: [] })),
      ]);
      setNotifications(notiResult.notifications);
      setUsers(usersResult.users);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Không tải được danh sách thông báo.');
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => { void load(); }, []);

  const normalizedQuery = userQuery.trim().toLocaleLowerCase('vi-VN');
  const filteredUsers = users.filter((u) => {
    if (!normalizedQuery) return true;
    const haystack = `${u.display_name || ''} ${u.username}`.toLocaleLowerCase('vi-VN');
    return haystack.includes(normalizedQuery);
  });
  const selectedUsers = selectedUserIds
    .map((id) => users.find((u) => u.id === id))
    .filter((u): u is UserOption => Boolean(u));

  function toggleUser(userId: number) {
    setSelectedUserIds((current) =>
      current.includes(userId) ? current.filter((id) => id !== userId) : [...current, userId],
    );
  }

  function selectAllFiltered() {
    const activeIds = filteredUsers.filter((u) => u.is_active !== false).map((u) => u.id);
    setSelectedUserIds((current) => [...new Set([...current, ...activeIds])]);
  }

  async function create(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const cleanTitle = title.trim();
    const cleanMessage = message.trim();
    if (!cleanTitle || !cleanMessage) {
      toast.warning('Vui lòng nhập tiêu đề và nội dung thông báo.');
      return;
    }
    if (targetScope === 'personal' && selectedUserIds.length === 0) {
      toast.warning('Vui lòng chọn ít nhất 1 người dùng nhận thông báo riêng.');
      return;
    }
    setBusy(true); setError('');
    try {
      const body: Record<string, unknown> = {
        title: cleanTitle,
        message: cleanMessage,
        category,
        level,
        pinned,
      };
      if (targetScope === 'personal') {
        body.recipient_user_ids = selectedUserIds;
      }
      const res = await api<{ created_count?: number }>(endpoint, {
        method: 'POST',
        body: JSON.stringify(body),
      });
      setTitle(''); setMessage(''); setCategory('announcement'); setLevel('info'); setPinned(false);
      if (targetScope === 'personal') {
        const count = res.created_count || selectedUserIds.length;
        setSelectedUserIds([]);
        setUserQuery('');
        toast.success(`Đã gửi thông báo riêng cho ${count} người dùng.`);
      } else {
        toast.success('Đã đăng thông báo toàn hệ thống.');
      }
      await load();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Không đăng được thông báo.');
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
      toast.error(err instanceof Error ? err.message : 'Không cập nhật được thông báo.');
    } finally {
      setBusy(false);
    }
  }

  async function remove(notification: Notification) {
    if (!(await confirmDialog({
      title: 'Xóa thông báo',
      message: `Xóa vĩnh viễn thông báo “${notification.title}”?`,
      confirmLabel: 'Xóa vĩnh viễn',
      tone: 'danger',
    }))) return;
    setBusy(true); setError('');
    try {
      await api(`${endpoint}/${notification.id}`, { method: 'DELETE' });
      toast.success('Đã xóa thông báo.');
      await load();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Không xóa được thông báo.');
    } finally {
      setBusy(false);
    }
  }

  const globalCount = notifications.filter((n) => (n.scope ?? (n.recipient_user_id != null ? 'personal' : 'global')) === 'global').length;
  const personalCount = notifications.filter((n) => (n.scope ?? (n.recipient_user_id != null ? 'personal' : 'global')) === 'personal').length;
  const systemCount = notifications.filter((n) => n.source === 'system').length;

  const visibleNotifications = notifications.filter((n) => {
    const scope = n.scope ?? (n.recipient_user_id != null ? 'personal' : 'global');
    if (listFilter === 'global') return scope === 'global';
    if (listFilter === 'personal') return scope === 'personal';
    if (listFilter === 'system') return n.source === 'system';
    return true;
  });

  return (
    <div>
      {error && <p className="error" role="alert">{error}</p>}

      <div className="work-columns">
        <section className="panel" aria-labelledby="notification-form-heading">
          <h2 id="notification-form-heading">Soạn thông báo mới</h2>
          <form className="data-filters" onSubmit={create} aria-busy={busy}>
            <div className="field full-width">
              <span>Đối tượng nhận</span>
              <div className="notice-scope-toggle" role="radiogroup" aria-label="Đối tượng nhận thông báo">
                <button
                  type="button"
                  role="radio"
                  aria-checked={targetScope === 'global'}
                  className={`notice-scope-btn${targetScope === 'global' ? ' active' : ''}`}
                  onClick={() => setTargetScope('global')}
                >
                  <Globe size={15} aria-hidden="true" />
                  <span>Toàn hệ thống</span>
                </button>
                <button
                  type="button"
                  role="radio"
                  aria-checked={targetScope === 'personal'}
                  className={`notice-scope-btn${targetScope === 'personal' ? ' active' : ''}`}
                  onClick={() => setTargetScope('personal')}
                >
                  <Users size={15} aria-hidden="true" />
                  <span>Người dùng cụ thể</span>
                </button>
              </div>
            </div>

            {targetScope === 'personal' && (
              <div className="recipient-picker full-width">
                <div className="recipient-picker-head">
                  <div className="recipient-search-box">
                    <Search size={15} aria-hidden="true" />
                    <input
                      type="search"
                      value={userQuery}
                      onChange={(event) => setUserQuery(event.target.value)}
                      placeholder="Tìm theo tên hiển thị hoặc @username…"
                      aria-label="Tìm người dùng nhận thông báo"
                    />
                  </div>
                  <div className="recipient-picker-actions">
                    <button type="button" className="link-btn" onClick={selectAllFiltered}>
                      Chọn tất cả
                    </button>
                    {selectedUserIds.length > 0 && (
                      <button type="button" className="link-btn" onClick={() => setSelectedUserIds([])}>
                        Bỏ chọn ({selectedUserIds.length})
                      </button>
                    )}
                  </div>
                </div>

                {selectedUsers.length > 0 && (
                  <div className="recipient-chips" aria-label="Người dùng đã chọn">
                    {selectedUsers.map((u) => (
                      <span className="recipient-chip" key={u.id}>
                        <span>{u.display_name || `@${u.username}`}</span>
                        <button
                          type="button"
                          aria-label={`Bỏ chọn ${u.username}`}
                          onClick={() => toggleUser(u.id)}
                        >
                          <X size={12} aria-hidden="true" />
                        </button>
                      </span>
                    ))}
                  </div>
                )}

                <div className="recipient-list" role="listbox" aria-multiselectable="true" aria-label="Danh sách người dùng">
                  {filteredUsers.length === 0 ? (
                    <p className="muted recipient-empty">Không tìm thấy người dùng phù hợp.</p>
                  ) : (
                    filteredUsers.map((u) => {
                      const checked = selectedUserIds.includes(u.id);
                      return (
                        <label
                          key={u.id}
                          className={`recipient-row${checked ? ' selected' : ''}`}
                        >
                          <input
                            type="checkbox"
                            checked={checked}
                            onChange={() => toggleUser(u.id)}
                          />
                          <span className="recipient-avatar" aria-hidden="true">
                            {(u.display_name || u.username).slice(0, 1).toLocaleUpperCase('vi-VN')}
                          </span>
                          <span className="recipient-info">
                            <strong>{u.display_name || u.username}</strong>
                            <small className="muted">@{u.username}</small>
                          </span>
                          <span className="recipient-tags">
                            {u.is_admin && <span className="badge">Admin</span>}
                            {u.is_active === false && <span className="status-badge danger">Đã khóa</span>}
                          </span>
                        </label>
                      );
                    })
                  )}
                </div>
              </div>
            )}

            <label className="field full-width">Tiêu đề <input value={title} onChange={(event) => setTitle(event.target.value)} maxLength={160} required placeholder="Nhập tiêu đề ngắn gọn, dễ hiểu" /></label>
            <label className="field">Loại <CustomSelect ariaLabel="Loại thông báo" value={category} options={Object.entries(categories).map(([value, label]) => ({ value, label }))} onChange={value => setCategory(value as Category)} /></label>
            <label className="field">Mức độ <CustomSelect ariaLabel="Mức độ thông báo" value={level} options={Object.entries(levels).map(([value, label]) => ({ value, label }))} onChange={value => setLevel(value as Level)} /></label>
            <label className="field full-width">Nội dung <textarea value={message} onChange={(event) => setMessage(event.target.value)} maxLength={4000} required placeholder="Nội dung chi tiết gửi đến người dùng…" /></label>
            <label className="check-option full-width"><input type="checkbox" checked={pinned} onChange={(event) => setPinned(event.target.checked)} /><span>Ghim lên đầu danh sách thông báo</span></label>
            <div className="full-width">
              <button
                className="button"
                type="submit"
                disabled={busy || (targetScope === 'personal' && selectedUserIds.length === 0)}
              >
                <Send size={15} aria-hidden="true" />
                <span>
                  {busy
                    ? 'Đang gửi…'
                    : targetScope === 'personal'
                      ? `Gửi riêng (${selectedUserIds.length} người dùng)`
                      : 'Đăng thông báo toàn hệ thống'}
                </span>
              </button>
            </div>
          </form>
        </section>

        <section className="panel" aria-labelledby="notification-list-heading">
          <div className="section-heading">
            <div>
              <h2 id="notification-list-heading">Thông báo đã đăng</h2>
              <p className="muted">Quản lý thông báo chung, gửi riêng theo người dùng và thông báo tự động</p>
            </div>
            <span className="badge">{visibleNotifications.length} mục</span>
          </div>

          <div className="notice-filter-tabs" role="tablist" aria-label="Lọc danh sách thông báo">
            {([
              ['all', 'Tất cả', notifications.length],
              ['global', 'Toàn hệ thống', globalCount],
              ['personal', 'Gửi riêng', personalCount],
              ['system', 'Tự động', systemCount],
            ] as const).map(([key, label, count]) => (
              <button
                key={key}
                type="button"
                role="tab"
                aria-selected={listFilter === key}
                className={`notice-filter-pill${listFilter === key ? ' active' : ''}`}
                onClick={() => setListFilter(key)}
              >
                <span>{label}</span>
                <span className="notice-filter-count">{count}</span>
              </button>
            ))}
          </div>

          {loading ? <CardListSkeleton count={3} label="Đang tải danh sách thông báo…" /> : visibleNotifications.length === 0 ? (!error && <p className="empty">Chưa có thông báo nào trong mục này.</p>) : (
            <div className="stack">
              {visibleNotifications.map((notification) => {
                const isPersonal = (notification.scope ?? (notification.recipient_user_id != null ? 'personal' : 'global')) === 'personal';
                const isSystem = notification.source === 'system';
                return (
                  <article className="inset notification-card" key={notification.id}>
                    <div className="section-heading">
                      <h3>{notification.title}</h3>
                      <div className="detail-badges">
                        {isPersonal ? (
                          <span className="notice-meta-chip chip-personal" title={`Gửi riêng cho ${recipientDisplayLabel(notification)}`}>
                            <User size={12} aria-hidden="true" />
                            <span>{recipientDisplayLabel(notification)}</span>
                          </span>
                        ) : (
                          <span className="notice-meta-chip chip-global">
                            <Globe size={12} aria-hidden="true" />
                            <span>Toàn hệ thống</span>
                          </span>
                        )}
                        {isSystem && (
                          <span className="notice-meta-chip chip-system">
                            <Bot size={12} aria-hidden="true" />
                            <span>Tự động</span>
                          </span>
                        )}
                        {notification.pinned && <span className="badge">Đã ghim</span>}
                        <span className="badge">{categories[notification.category]}</span>
                        <span className={`status-badge ${levelTone[notification.level]}`}>{levels[notification.level]}</span>
                        <span className={`status-badge ${notification.is_active ? 'success' : 'muted'}`}>{notification.is_active ? 'Đang hiện' : 'Đang ẩn'}</span>
                      </div>
                    </div>
                    <p className="notification-body">{notification.message}</p>
                    <div className="notification-footer">
                      <small className="muted">
                        {isPersonal
                          ? (notification.read_count > 0 ? 'Đã đọc' : 'Chưa đọc')
                          : `Đã đọc ${notification.read_count.toLocaleString('vi-VN')}`}
                        {' · '}
                        {new Date(notification.created_at * 1000).toLocaleString('vi-VN', { timeZone: 'Asia/Ho_Chi_Minh' })}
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
                );
              })}
            </div>
          )}
        </section>
      </div>
    </div>
  );
}

export default NotificationsPage;
