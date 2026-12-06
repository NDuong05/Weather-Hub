import { useCallback, useEffect, useState } from 'react';
import { KeyRound, Lock, LogOut, Shield, Trash2, Unlock, UserPlus, X } from 'lucide-react';
import Metrics from './Metrics';
import { api } from '../../api';
import { MetricsSkeleton, TableSkeleton } from '../../Skeleton';
import { toast } from '../../Toast';

type User = {
  id: number;
  username: string;
  is_admin: boolean;
  is_active: boolean;
  is_fixed_admin: boolean;
  created_at: number;
  last_login_at: number | null;
  last_active_at: number | null;
  idle_seconds: number | null;
  active_sessions: number;
  collections_count: number;
  observations_count: number;
  live_active_count: number;
  live_schedules_count: number;
  storage_bytes: number;
};

type UserResponse = Omit<User, 'is_admin' | 'is_active'> & { is_admin: number; is_active: number };
const normalizeUsers = (users: UserResponse[]): User[] => users.map(user => ({
  ...user, is_admin: Boolean(user.is_admin), is_active: Boolean(user.is_active),
}));

type CurrentUser = { id: number };
type UsersPageProps = { currentUser?: CurrentUser };

const base = '/api/v1/auth';
const formatTime = (value: number | null | undefined) => value == null ? '—' :
  new Date(value * 1000).toLocaleString('vi-VN', { timeZone: 'Asia/Ho_Chi_Minh' });
const formatBytes = (value: number) => {
  if (!value) return '0 B';
  const units = ['B', 'KB', 'MB', 'GB', 'TB'];
  const index = Math.min(Math.floor(Math.log(value) / Math.log(1024)), units.length - 1);
  return `${(value / 1024 ** index).toLocaleString('vi-VN', { maximumFractionDigits: 1 })} ${units[index]}`;
};
const status = (user: User) => !user.is_active ? 'Đã khóa' :
  user.idle_seconds != null && user.idle_seconds >= 7 * 86400 ? 'Không hoạt động' : 'Hoạt động';
const statusTone = (user: User) => !user.is_active ? 'danger' :
  user.idle_seconds != null && user.idle_seconds >= 7 * 86400 ? 'warning' : 'success';
const errorMessage = (error: unknown) => error instanceof Error ? error.message : 'Đã xảy ra lỗi. Vui lòng thử lại.';

export function UsersPage({ currentUser }: UsersPageProps) {
  const [users, setUsers] = useState<User[]>([]);
  const [me, setMe] = useState<CurrentUser | null>(currentUser ?? null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('Tất cả');
  const [roleFilter, setRoleFilter] = useState('Tất cả');
  const [sort, setSort] = useState('activity');
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [creating, setCreating] = useState(false);
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [admin, setAdmin] = useState(false);
  const [resetting, setResetting] = useState(false);
  const [newPassword, setNewPassword] = useState('');
  const [revoke, setRevoke] = useState(true);
  const [deleting, setDeleting] = useState(false);
  const [deleteName, setDeleteName] = useState('');

  const load = useCallback(async () => {
    const result = await api<{ users: UserResponse[] }>(`${base}/users`);
    setUsers(normalizeUsers(result.users));
  }, []);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    Promise.all([
      api<{ users: UserResponse[] }>(`${base}/users`),
      currentUser ? Promise.resolve(currentUser) : api<CurrentUser>(`${base}/me`),
    ])
      .then(([result, user]) => { if (!cancelled) { setUsers(normalizeUsers(result.users)); setMe(user); } })
      .catch((err: unknown) => { if (!cancelled) setError(errorMessage(err)); })
      .finally(() => { if (!cancelled) setLoading(false); });
    return () => { cancelled = true; };
  }, [currentUser?.id]);

  const perform = async (action: () => Promise<unknown>, message: string) => {
    setBusy(true); setError('');
    try {
      await action();
      toast.success(message);
      try { await load(); } catch (err) { const msg = `Thao tác thành công nhưng không thể tải lại danh sách: ${errorMessage(err)}`; setError(msg); toast.warning(msg); }
      return true;
    } catch (err) { const msg = errorMessage(err); setError(msg); toast.error(msg); return false; }
    finally { setBusy(false); }
  };

  const query = search.trim().toLocaleLowerCase();
  const rows = users.filter(user => {
    const idMatch = query.replace(/^#/, '') === String(user.id);
    return (idMatch || (!query.startsWith('#') && user.username.toLocaleLowerCase().includes(query))) &&
      (statusFilter === 'Tất cả' || status(user) === statusFilter) &&
      (roleFilter === 'Tất cả' || (user.is_admin ? 'Quản trị viên' : 'Người dùng') === roleFilter);
  }).sort((a, b) => {
    const value = (user: User) => sort === 'storage' ? user.storage_bytes : sort === 'collections' ? user.collections_count :
      sort === 'created' ? user.created_at : user.last_active_at ?? user.last_login_at ?? 0;
    return value(b) - value(a);
  });
  const selected = rows.find(user => user.id === selectedId);
  const protectedUser = !me || selected?.is_fixed_admin || selected?.id === me.id;

  const createUser = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const name = username.trim();
    if (!/^[A-Za-z0-9_.-]{3,32}$/.test(name)) { const msg = 'Tên đăng nhập cần 3–32 ký tự gồm chữ, số, dấu chấm, gạch dưới hoặc gạch ngang.'; setError(msg); toast.warning(msg); return; }
    if (password.length < 8 || password.length > 128) { const msg = 'Mật khẩu cần từ 8 đến 128 ký tự.'; setError(msg); toast.warning(msg); return; }
    if (!window.confirm(`Tạo tài khoản ${name}?`)) return;
    if (await perform(() => api(`${base}/users`, { method: 'POST', body: JSON.stringify({ username: name, password, is_admin: admin }) }), `Đã tạo tài khoản ${name}.`)) {
      setCreating(false); setUsername(''); setPassword(''); setAdmin(false);
    }
  };
  const update = (label: string, body: object) => {
    if (selected && window.confirm(`${label} cho tài khoản ${selected.username}?`))
      void perform(() => api(`${base}/users/${selected.id}`, { method: 'PATCH', body: JSON.stringify(body) }), `Đã thực hiện thao tác «${label}» cho ${selected.username}.`);
  };

  return (
    <div>
      {error && <p className="error" role="alert">{error}</p>}

      {loading ? (
        <div className="stack">
          <section className="panel"><MetricsSkeleton count={4} label="Đang tải thống kê tài khoản…" /></section>
          <section className="panel"><TableSkeleton rows={6} label="Đang tải danh sách tài khoản…" /></section>
        </div>
      ) : (
        <>
          <section className="panel" aria-label="Thống kê tài khoản">
            <Metrics items={[
              ['Tổng tài khoản', users.length.toLocaleString('vi-VN')],
              ['Hoạt động (7 ngày)', users.filter(user => status(user) === 'Hoạt động').length.toLocaleString('vi-VN')],
              ['Phiên đang mở', users.reduce((sum, user) => sum + (user.active_sessions || 0), 0).toLocaleString('vi-VN')],
              ['Đã vô hiệu hóa', users.filter(user => !user.is_active).length.toLocaleString('vi-VN')],
            ]} />
          </section>

          {creating && (
            <form className="panel data-filters" onSubmit={createUser}>
              <div className="section-heading full-width">
                <div>
                  <h2>Tạo tài khoản mới</h2>
                  <p className="muted">Tên đăng nhập từ 3–32 ký tự; mật khẩu tối thiểu 8 ký tự.</p>
                </div>
              </div>
              <label className="field">Tên đăng nhập <input value={username} onChange={e => setUsername(e.target.value)} maxLength={32} required autoComplete="off" placeholder="vd: nguyenvana" /></label>
              <label className="field">Mật khẩu <input type="password" value={password} onChange={e => setPassword(e.target.value)} minLength={8} maxLength={128} required autoComplete="new-password" placeholder="Tối thiểu 8 ký tự" /></label>
              <label className="field">Vai trò <select value={admin ? 'admin' : 'user'} onChange={e => setAdmin(e.target.value === 'admin')}><option value="user">Người dùng</option><option value="admin">Quản trị viên</option></select></label>
              <div className="toolbar full-width">
                <button className="button" disabled={busy}>{busy ? 'Đang tạo…' : 'Tạo tài khoản'}</button>
                <button className="button secondary" type="button" onClick={() => { setCreating(false); setPassword(''); }}>Hủy</button>
              </div>
            </form>
          )}

          <section className="panel">
            <div className="section-heading">
              <div>
                <h2>Danh sách người dùng</h2>
                <p className="muted">Chọn một tài khoản để xem hồ sơ chi tiết và thực hiện thao tác quản trị.</p>
              </div>
              <div className="toolbar">
                <span className="badge">{rows.length}/{users.length} tài khoản</span>
                <button className="button" type="button" aria-expanded={creating} onClick={() => setCreating(!creating)} disabled={busy}>
                  {creating ? <><X size={16} aria-hidden="true" /><span>Đóng biểu mẫu</span></> : <><UserPlus size={16} aria-hidden="true" /><span>Tạo tài khoản</span></>}
                </button>
              </div>
            </div>
            <div className="grid filter-bar">
              <label className="field">Tìm tài khoản <input value={search} onChange={e => setSearch(e.target.value)} placeholder="Tên đăng nhập hoặc #ID" /></label>
              <label className="field">Trạng thái <select value={statusFilter} onChange={e => setStatusFilter(e.target.value)}>{['Tất cả', 'Hoạt động', 'Không hoạt động', 'Đã khóa'].map(item => <option key={item}>{item}</option>)}</select></label>
              <label className="field">Vai trò <select value={roleFilter} onChange={e => setRoleFilter(e.target.value)}>{['Tất cả', 'Người dùng', 'Quản trị viên'].map(item => <option key={item}>{item}</option>)}</select></label>
              <label className="field">Sắp xếp <select value={sort} onChange={e => setSort(e.target.value)}><option value="activity">Hoạt động gần nhất</option><option value="storage">Dung lượng giảm dần</option><option value="collections">Nhiều bộ dữ liệu nhất</option><option value="created">Mới tạo nhất</option></select></label>
            </div>
            <div className="table-wrap" tabIndex={0} role="region" aria-label="Danh sách người dùng">
              <table>
                <thead>
                  <tr><th>Tài khoản</th><th>Trạng thái</th><th>Vai trò</th><th>Hoạt động cuối</th><th>Phiên mở</th><th>Kho dữ liệu</th><th>Lịch tự động</th><th>Dung lượng</th></tr>
                </thead>
                <tbody>
                  {rows.map(user => (
                    <tr key={user.id} className={selectedId === user.id ? 'selected-row' : undefined}>
                      <td>
                        <button className="text-button" aria-pressed={selectedId === user.id} type="button" onClick={() => { setSelectedId(user.id); setResetting(false); setNewPassword(''); setDeleting(false); setDeleteName(''); }}>
                          {user.username} <span className="muted">#{user.id}</span>
                        </button>
                      </td>
                      <td><span className={`status-badge ${statusTone(user)}`}>{status(user)}</span></td>
                      <td><span className={user.is_admin ? 'badge' : 'status-badge muted'}>{user.is_admin ? 'Quản trị viên' : 'Người dùng'}</span></td>
                      <td>{formatTime(user.last_active_at ?? user.last_login_at)}</td>
                      <td>{user.active_sessions}</td>
                      <td>{user.collections_count}</td>
                      <td>{user.live_active_count}/5</td>
                      <td>{formatBytes(user.storage_bytes)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {!rows.length && <p className="empty">Không tìm thấy tài khoản phù hợp với bộ lọc.</p>}
          </section>

          {selected && (
            <section className="panel admin-detail-card">
              <div className="detail-header">
                <div className="admin-user-title">
                  <span className="sidebar-avatar admin-detail-avatar" aria-hidden="true">{selected.username.slice(0, 1).toLocaleUpperCase('vi-VN')}</span>
                  <div>
                    <h2>{selected.username} <span className="muted">#{selected.id}</span></h2>
                    <div className="detail-badges">
                      <span className={`status-badge ${statusTone(selected)}`}>{status(selected)}</span>
                      <span className={selected.is_admin ? 'badge' : 'status-badge muted'}>{selected.is_admin ? 'Quản trị viên' : 'Người dùng'}</span>
                      {protectedUser && <span className="status-badge warning">Tài khoản được bảo vệ</span>}
                    </div>
                  </div>
                </div>
                <button className="icon-button" type="button" aria-label="Đóng hồ sơ" onClick={() => setSelectedId(null)}><X size={18} /></button>
              </div>

              <div className="profile-columns">
                <section className="inset">
                  <h3>Truy cập tài khoản</h3>
                  <dl className="profile-facts">
                    <dt>Ngày tạo</dt><dd>{formatTime(selected.created_at)}</dd>
                    <dt>Đăng nhập gần nhất</dt><dd>{formatTime(selected.last_login_at)}</dd>
                    <dt>Hoạt động gần nhất</dt><dd>{formatTime(selected.last_active_at)}</dd>
                    <dt>Phiên đang mở</dt><dd>{selected.active_sessions}</dd>
                  </dl>
                </section>
                <section className="inset">
                  <h3>Tài nguyên đã lưu</h3>
                  <dl className="profile-facts">
                    <dt>Bộ dữ liệu</dt><dd>{selected.collections_count}</dd>
                    <dt>Điểm quan trắc</dt><dd>{selected.observations_count.toLocaleString('vi-VN')}</dd>
                    <dt>Dung lượng</dt><dd>{formatBytes(selected.storage_bytes)}</dd>
                  </dl>
                </section>
                <section className="inset">
                  <h3>Cập nhật tự động</h3>
                  <dl className="profile-facts">
                    <dt>Lịch đang bật</dt><dd>{selected.live_active_count}/5</dd>
                    <dt>Tổng lịch</dt><dd>{selected.live_schedules_count}</dd>
                  </dl>
                  <p className="muted">Trạng thái hoạt động được đánh giá theo mốc 7 ngày gần nhất.</p>
                </section>
              </div>

              <div className="toolbar action-row">
                <button className="button secondary" type="button" onClick={() => { window.location.assign('/collections'); }}>Xem thu thập của tài khoản</button>
                <button className="button secondary" type="button" onClick={() => { window.location.assign('/live'); }}>Xem lịch Live</button>
              </div>

              {!protectedUser && (
                <div className="stack">
                  <div>
                    <h3>Thao tác quản trị</h3>
                    <div className="toolbar">
                      <button className="button secondary" disabled={busy} onClick={() => update(selected.is_admin ? 'Thu hồi quyền quản trị' : 'Cấp quyền quản trị', { is_admin: !selected.is_admin })}>
                        <Shield size={15} aria-hidden="true" /><span>{selected.is_admin ? 'Thu hồi quyền quản trị' : 'Cấp quyền quản trị'}</span>
                      </button>
                      <button className="button secondary" disabled={busy} onClick={() => update(selected.is_active ? 'Vô hiệu hóa' : 'Kích hoạt lại', { is_active: !selected.is_active })}>
                        {selected.is_active ? <><Lock size={15} aria-hidden="true" /><span>Vô hiệu hóa</span></> : <><Unlock size={15} aria-hidden="true" /><span>Kích hoạt lại</span></>}
                      </button>
                      <button className="button secondary" aria-expanded={resetting} disabled={busy} onClick={() => { setResetting(!resetting); setNewPassword(''); }}>
                        <KeyRound size={15} aria-hidden="true" /><span>Đặt lại mật khẩu</span>
                      </button>
                      <button className="button secondary" disabled={busy} onClick={() => { if (window.confirm(`Thu hồi phiên của ${selected.username}?`)) void perform(() => api(`${base}/users/${selected.id}/revoke-sessions`, { method: 'POST' }), `Đã thu hồi phiên của ${selected.username}.`); }}>
                        <LogOut size={15} aria-hidden="true" /><span>Thu hồi phiên</span>
                      </button>
                    </div>
                  </div>

                  {resetting && (
                    <form className="inset stack" onSubmit={async e => { e.preventDefault(); if (!window.confirm(`Đặt lại mật khẩu cho ${selected.username}?`)) return; if (await perform(() => api(`${base}/users/${selected.id}/reset-password`, { method: 'POST', body: JSON.stringify({ password: newPassword, revoke_sessions: revoke }) }), `Đã đặt lại mật khẩu cho ${selected.username}.`)) { setResetting(false); setNewPassword(''); } }}>
                      <h3>Đặt lại mật khẩu cho {selected.username}</h3>
                      <label className="field">Mật khẩu mới <input type="password" value={newPassword} onChange={e => setNewPassword(e.target.value)} minLength={8} maxLength={128} required autoComplete="new-password" placeholder="Tối thiểu 8 ký tự" /></label>
                      <label className="check-option"><input type="checkbox" checked={revoke} onChange={e => setRevoke(e.target.checked)} /><span>Thu hồi toàn bộ phiên đăng nhập đang mở</span></label>
                      <div className="toolbar">
                        <button className="button" disabled={busy}>Xác nhận đặt lại</button>
                        <button className="button secondary" type="button" onClick={() => { setResetting(false); setNewPassword(''); }}>Hủy</button>
                      </div>
                    </form>
                  )}

                  <div className="danger-box">
                    <div className="section-heading">
                      <div>
                        <h3>Vùng thao tác nguy hiểm</h3>
                        <p className="muted">Xóa vĩnh viễn tài khoản cùng toàn bộ dữ liệu và lịch tự động liên quan.</p>
                      </div>
                      <button className="button danger" aria-expanded={deleting} disabled={busy} onClick={() => { setDeleting(!deleting); setDeleteName(''); }}>
                        <Trash2 size={15} aria-hidden="true" /><span>{deleting ? 'Hủy xóa' : 'Xóa vĩnh viễn'}</span>
                      </button>
                    </div>
                    {deleting && (
                      <form className="stack" onSubmit={async e => { e.preventDefault(); if (deleteName !== selected.username || !window.confirm(`Xóa vĩnh viễn ${selected.username} và toàn bộ dữ liệu?`)) return; if (await perform(() => api(`${base}/users/${selected.id}`, { method: 'DELETE' }), `Đã xóa tài khoản ${selected.username}.`)) { setSelectedId(null); setDeleting(false); setDeleteName(''); } }}>
                        <p className="error">Thao tác không thể hoàn tác: sẽ xóa {selected.collections_count} bộ dữ liệu, {formatBytes(selected.storage_bytes)} và {selected.live_schedules_count} lịch tự động.</p>
                        <label className="field">Nhập chính xác tên đăng nhập “{selected.username}” để xác nhận <input value={deleteName} onChange={e => setDeleteName(e.target.value)} autoComplete="off" /></label>
                        <div className="toolbar">
                          <button className="button danger" disabled={busy || deleteName !== selected.username}>Xác nhận xóa vĩnh viễn</button>
                          <button className="button secondary" type="button" onClick={() => { setDeleting(false); setDeleteName(''); }}>Hủy</button>
                        </div>
                      </form>
                    )}
                  </div>
                </div>
              )}
            </section>
          )}
        </>
      )}
    </div>
  );
}

export default UsersPage;
