import { useCallback, useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import { KeyRound, Lock, LogOut, Shield, Trash2, Unlock, UserPlus, X } from 'lucide-react';
import Metrics from './Metrics';
import { api } from '../../api';
import { confirmDialog } from '../../ConfirmDialog';
import CustomSelect from '../../CustomSelect';
import DetailModal from '../../DetailModal';
import { MetricsSkeleton, TableSkeleton } from '../../Skeleton';
import { toast } from '../../Toast';
import TablePagination, { clampPage } from '../user/TablePagination';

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
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(10);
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
      try { await load(); } catch (err) { toast.warning(`Thao tác thành công nhưng không thể tải lại danh sách: ${errorMessage(err)}`); }
      return true;
    } catch (err) { toast.error(errorMessage(err)); return false; }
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
  const { safePage, startIndex, endIndex } = clampPage(page, rows.length, pageSize);
  const visibleRows = rows.slice(startIndex, endIndex);
  const protectedUser = !me || selected?.is_fixed_admin || selected?.id === me.id;

  const createUser = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const name = username.trim();
    if (!/^[A-Za-z0-9_.-]{3,32}$/.test(name)) { toast.warning('Tên đăng nhập cần 3–32 ký tự gồm chữ, số, dấu chấm, gạch dưới hoặc gạch ngang.'); return; }
    if (password.length < 8 || password.length > 128) { toast.warning('Mật khẩu cần từ 8 đến 128 ký tự.'); return; }
    if (!(await confirmDialog({
      title: 'Tạo tài khoản mới',
      message: `Tạo tài khoản “${name}” với vai trò ${admin ? 'Quản trị viên' : 'Người dùng'}?`,
      confirmLabel: 'Tạo tài khoản',
      tone: 'primary',
    }))) return;
    if (await perform(() => api(`${base}/users`, { method: 'POST', body: JSON.stringify({ username: name, password, is_admin: admin }) }), `Đã tạo tài khoản ${name}.`)) {
      setCreating(false); setUsername(''); setPassword(''); setAdmin(false);
    }
  };
  const update = async (label: string, body: object) => {
    if (!selected) return;
    const isRisky = label.includes('Vô hiệu hóa') || label.includes('Thu hồi');
    if (await confirmDialog({
      title: label,
      message: `Thực hiện thao tác “${label}” cho tài khoản ${selected.username}?`,
      confirmLabel: label,
      tone: isRisky ? 'danger' : 'warning',
    })) {
      void perform(() => api(`${base}/users/${selected.id}`, { method: 'PATCH', body: JSON.stringify(body) }), `Đã thực hiện thao tác «${label}» cho ${selected.username}.`);
    }
  };

  const closeCreateModal = useCallback(() => {
    if (busy) return;
    setCreating(false);
    setPassword('');
  }, [busy]);

  useEffect(() => {
    if (!creating) return;
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key !== 'Escape') return;
      if (document.querySelector('.custom-select-popover, .confirm-backdrop')) return;
      event.preventDefault();
      closeCreateModal();
    };
    document.addEventListener('keydown', onKeyDown);
    return () => {
      document.body.style.overflow = prevOverflow;
      document.removeEventListener('keydown', onKeyDown);
    };
  }, [creating, closeCreateModal]);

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

          {creating && createPortal(
            <div
              className="form-modal-backdrop"
              role="presentation"
              onMouseDown={event => {
                if (event.target === event.currentTarget) closeCreateModal();
              }}
            >
              <form
                className="form-modal"
                role="dialog"
                aria-modal="true"
                aria-labelledby="create-user-modal-title"
                onSubmit={createUser}
              >
                <div className="form-modal-head">
                  <span className="confirm-icon tone-primary" aria-hidden="true">
                    <UserPlus size={19} />
                  </span>
                  <div className="confirm-copy">
                    <h2 id="create-user-modal-title">Tạo tài khoản mới</h2>
                    <p>Tên đăng nhập từ 3–32 ký tự; mật khẩu tối thiểu 8 ký tự.</p>
                  </div>
                  <button
                    type="button"
                    className="icon-button confirm-close"
                    aria-label="Đóng hộp thoại tạo tài khoản"
                    disabled={busy}
                    onClick={closeCreateModal}
                  >
                    <X size={17} aria-hidden="true" />
                  </button>
                </div>
                <div className="form-modal-body">
                  <label className="field">Tên đăng nhập <input autoFocus value={username} onChange={e => setUsername(e.target.value)} maxLength={32} required autoComplete="off" placeholder="vd: nguyenvana" /></label>
                  <label className="field">Mật khẩu <input type="password" value={password} onChange={e => setPassword(e.target.value)} minLength={8} maxLength={128} required autoComplete="new-password" placeholder="Tối thiểu 8 ký tự" /></label>
                  <label className="field">Vai trò <CustomSelect ariaLabel="Vai trò tài khoản mới" value={admin ? 'admin' : 'user'} options={[{ value: 'user', label: 'Người dùng' }, { value: 'admin', label: 'Quản trị viên' }]} onChange={value => setAdmin(value === 'admin')} /></label>
                </div>
                <div className="form-modal-actions">
                  <button className="button secondary" type="button" disabled={busy} onClick={closeCreateModal}>Hủy</button>
                  <button className="button" type="submit" disabled={busy}>
                    <UserPlus size={15} aria-hidden="true" />
                    <span>{busy ? 'Đang tạo…' : 'Tạo tài khoản'}</span>
                  </button>
                </div>
              </form>
            </div>,
            document.body,
          )}

          <section className="panel">
            <div className="section-heading">
              <div>
                <h2>Danh sách người dùng</h2>
                <p className="muted">Chọn một tài khoản để xem hồ sơ chi tiết và thực hiện thao tác quản trị.</p>
              </div>
              <div className="toolbar">
                <span className="badge">{rows.length}/{users.length} tài khoản</span>
                <button className="button" type="button" aria-haspopup="dialog" onClick={() => setCreating(true)} disabled={busy}>
                  <UserPlus size={16} aria-hidden="true" /><span>Tạo tài khoản</span>
                </button>
              </div>
            </div>
            <div className="grid filter-bar">
              <label className="field">Tìm tài khoản <input value={search} onChange={e => { setSearch(e.target.value); setPage(1); }} placeholder="Tên đăng nhập hoặc #ID" /></label>
              <label className="field">Trạng thái <CustomSelect ariaLabel="Lọc theo trạng thái" value={statusFilter} options={['Tất cả', 'Hoạt động', 'Không hoạt động', 'Đã khóa'].map(item => ({ value: item, label: item }))} onChange={value => { setStatusFilter(value); setPage(1); }} /></label>
              <label className="field">Vai trò <CustomSelect ariaLabel="Lọc theo vai trò" value={roleFilter} options={['Tất cả', 'Người dùng', 'Quản trị viên'].map(item => ({ value: item, label: item }))} onChange={value => { setRoleFilter(value); setPage(1); }} /></label>
              <label className="field">Sắp xếp <CustomSelect ariaLabel="Sắp xếp tài khoản" value={sort} options={[{ value: 'activity', label: 'Hoạt động gần nhất' }, { value: 'storage', label: 'Dung lượng giảm dần' }, { value: 'collections', label: 'Nhiều bộ dữ liệu nhất' }, { value: 'created', label: 'Mới tạo nhất' }]} onChange={value => { setSort(value); setPage(1); }} /></label>
            </div>
            <div className="table-wrap" tabIndex={0} role="region" aria-label="Danh sách người dùng">
              <table>
                <thead>
                  <tr><th>Tài khoản</th><th>Trạng thái</th><th>Vai trò</th><th>Hoạt động cuối</th><th>Phiên mở</th><th>Kho dữ liệu</th><th>Lịch tự động</th><th>Dung lượng</th></tr>
                </thead>
                <tbody>
                  {visibleRows.map(user => (
                    <tr key={user.id} className={selectedId === user.id ? 'selected-row' : undefined}>
                      <td>
                        <button className="text-button" aria-pressed={selectedId === user.id} type="button" onClick={() => { setSelectedId(user.id); setResetting(false); setNewPassword(''); setDeleting(false); setDeleteName(''); }}>
                          {user.username} <span className="muted">#{user.id}</span>
                        </button>
                      </td>
                      <td><span className={`status-badge ${statusTone(user)}`}>{status(user)}</span></td>
                      <td><span className={user.is_admin ? 'badge' : 'status-badge muted'}>{user.is_admin ? 'Quản trị viên' : 'Người dùng'}</span></td>
                      <td className="table-time-cell">{formatTime(user.last_active_at ?? user.last_login_at)}</td>
                      <td>{user.active_sessions}</td>
                      <td>{user.collections_count}</td>
                      <td>{user.live_active_count}/5</td>
                      <td className="table-time-cell">{formatBytes(user.storage_bytes)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {!rows.length && <p className="empty">Không tìm thấy tài khoản phù hợp với bộ lọc.</p>}
            <TablePagination
              totalItems={rows.length}
              page={safePage}
              pageSize={pageSize}
              onPageChange={setPage}
              onPageSizeChange={setPageSize}
              ariaLabel="Phân trang danh sách người dùng"
            />
          </section>

          <DetailModal
            open={Boolean(selected)}
            onClose={() => setSelectedId(null)}
            disabledClose={busy}
            size="lg"
            ariaLabel={selected ? `Hồ sơ tài khoản ${selected.username}` : 'Hồ sơ tài khoản'}
            closeLabel="Đóng hồ sơ"
            header={selected && (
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
            )}
          >
            {selected && (
              <>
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
                        <button className="button secondary" disabled={busy} onClick={async () => {
                          if (await confirmDialog({
                            title: 'Thu hồi phiên đăng nhập',
                            message: `Đăng xuất toàn bộ phiên đang mở của tài khoản ${selected.username}?`,
                            confirmLabel: 'Thu hồi phiên',
                            tone: 'warning',
                          })) {
                            void perform(() => api(`${base}/users/${selected.id}/revoke-sessions`, { method: 'POST' }), `Đã thu hồi phiên của ${selected.username}.`);
                          }
                        }}>
                          <LogOut size={15} aria-hidden="true" /><span>Thu hồi phiên</span>
                        </button>
                      </div>
                    </div>

                    {resetting && (
                      <form className="inset stack" onSubmit={async e => {
                        e.preventDefault();
                        if (!(await confirmDialog({
                          title: 'Đặt lại mật khẩu',
                          message: `Xác nhận đặt lại mật khẩu mới cho tài khoản ${selected.username}?`,
                          confirmLabel: 'Đặt lại mật khẩu',
                          tone: 'warning',
                        }))) return;
                        if (await perform(() => api(`${base}/users/${selected.id}/reset-password`, { method: 'POST', body: JSON.stringify({ password: newPassword, revoke_sessions: revoke }) }), `Đã đặt lại mật khẩu cho ${selected.username}.`)) {
                          setResetting(false); setNewPassword('');
                        }
                      }}>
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
                        <form className="stack" onSubmit={async e => {
                          e.preventDefault();
                          if (deleteName !== selected.username) return;
                          if (!(await confirmDialog({
                            title: 'Xóa vĩnh viễn tài khoản',
                            message: `Xóa vĩnh viễn tài khoản ${selected.username} cùng toàn bộ ${selected.collections_count} bộ dữ liệu và ${selected.live_schedules_count} lịch tự động? Thao tác không thể hoàn tác.`,
                            confirmLabel: 'Xóa vĩnh viễn',
                            tone: 'danger',
                          }))) return;
                          if (await perform(() => api(`${base}/users/${selected.id}`, { method: 'DELETE' }), `Đã xóa tài khoản ${selected.username}.`)) {
                            setSelectedId(null); setDeleting(false); setDeleteName('');
                          }
                        }}>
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
              </>
            )}
          </DetailModal>
        </>
      )}
    </div>
  );
}

export default UsersPage;
