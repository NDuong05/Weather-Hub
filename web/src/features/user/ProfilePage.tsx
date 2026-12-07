import { useEffect, useState, type FormEvent } from 'react';
import { CheckCircle2, KeyRound, Link2, LogOut, RefreshCw, ShieldCheck, Unlink, UserRound } from 'lucide-react';
import { api } from '../../api';
import { useAuth } from '../../auth';
import { confirmDialog } from '../../ConfirmDialog';
import { GoogleLogo } from '../../Login';
import { PageSkeleton } from '../../Skeleton';
import { toast } from '../../Toast';

type Profile = {
  id: number;
  username: string;
  display_name?: string | null;
  avatar_url?: string | null;
  is_admin: boolean;
  has_password: boolean;
  google_linked: boolean;
  google_email?: string | null;
  google_linked_at?: number | null;
  created_at?: number | null;
  last_login_at?: number | null;
  active_sessions: number;
};

const LINK_SUCCESS_MESSAGES: Record<string, { tone: 'success' | 'info'; text: string }> = {
  linked: { tone: 'success', text: 'Đã liên kết tài khoản Google thành công.' },
  changed: { tone: 'success', text: 'Đã đổi tài khoản Google thành công. Toàn bộ dữ liệu của bạn được giữ nguyên.' },
  same: { tone: 'info', text: 'Tài khoản Google bạn vừa chọn chính là tài khoản đang được liên kết.' },
};

const LINK_ERROR_MESSAGES: Record<string, string> = {
  already_linked: 'Tài khoản Google này đã được liên kết với một tài khoản Weather Hub khác.',
  already_has_google: 'Tài khoản của bạn đã liên kết Google. Hãy dùng nút «Đổi tài khoản Google».',
  not_linked: 'Tài khoản hiện chưa liên kết Google.',
  cancelled: 'Bạn đã hủy thao tác xác thực Google.',
  expired: 'Phiên xác nhận liên kết Google đã hết hạn. Vui lòng thử lại.',
  admin_not_allowed: 'Tài khoản quản trị viên không hỗ trợ liên kết Google.',
  account_disabled: 'Tài khoản không còn hoạt động.',
  failed: 'Không thể xác thực tài khoản Google. Vui lòng thử lại.',
};

const formatDate = (epoch?: number | null) => {
  if (!epoch) return '—';
  return new Date(epoch * 1000).toLocaleString('vi-VN', { timeZone: 'Asia/Ho_Chi_Minh' });
};

const message = (error: unknown) => (error instanceof Error ? error.message : String(error));

export default function ProfilePage() {
  const auth = useAuth();
  const [profile, setProfile] = useState<Profile | null>(null);
  const [googleEnabled, setGoogleEnabled] = useState<boolean | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  // Profile identity form
  const [displayName, setDisplayName] = useState('');
  const [username, setUsername] = useState('');
  const [savingProfile, setSavingProfile] = useState(false);

  // Password form
  const [currentPassword, setCurrentPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [revokeOthersOnPw, setRevokeOthersOnPw] = useState(true);
  const [savingPassword, setSavingPassword] = useState(false);

  // Google link / change / unlink state
  const [googleAction, setGoogleAction] = useState<'change' | 'unlink' | null>(null);
  const [googlePassword, setGooglePassword] = useState('');
  const [googleBusy, setGoogleBusy] = useState(false);
  const [revokingSessions, setRevokingSessions] = useState(false);

  async function loadProfile() {
    const data = await api<Profile>('/api/v1/auth/profile');
    setProfile(data);
    setDisplayName(data.display_name || data.username);
    setUsername(data.username);
  }

  useEffect(() => {
    let active = true;
    const params = new URLSearchParams(window.location.search);
    const linked = params.get('google_linked');
    const linkError = params.get('google_link_error');
    if (linked || linkError) {
      params.delete('google_linked');
      params.delete('google_link_error');
      window.history.replaceState(null, '', window.location.pathname + (params.size ? '?' + params : ''));
      if (linked) {
        const item = LINK_SUCCESS_MESSAGES[linked] || { tone: 'success' as const, text: 'Đã cập nhật liên kết Google.' };
        if (item.tone === 'info') toast.info(item.text);
        else toast.success(item.text);
      } else if (linkError) {
        const text = LINK_ERROR_MESSAGES[linkError] || LINK_ERROR_MESSAGES.failed;
        if (linkError === 'cancelled') toast.info(text);
        else toast.error(text);
      }
    }

    setLoading(true);
    Promise.all([
      api<Profile>('/api/v1/auth/profile'),
      api<{ enabled: boolean }>('/api/v1/auth/google/status', { passive: true }).catch(() => ({ enabled: false })),
    ])
      .then(([data, status]) => {
        if (!active) return;
        setProfile(data);
        setDisplayName(data.display_name || data.username);
        setUsername(data.username);
        setGoogleEnabled(Boolean(status.enabled));
        if (linked) void auth.refresh();
      })
      .catch(e => { if (active) setError(message(e)); })
      .finally(() => { if (active) setLoading(false); });

    return () => { active = false; };
  }, []);

  async function saveProfile(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!profile) return;
    const cleanDisplay = displayName.trim();
    const cleanUsername = username.trim();
    if (!cleanDisplay) {
      toast.warning('Tên hiển thị không được để trống.');
      return;
    }
    if (!/^[A-Za-z0-9_.-]{3,32}$/.test(cleanUsername)) {
      toast.warning('Tên đăng nhập cần 3–32 ký tự gồm chữ, số, dấu chấm, gạch dưới hoặc gạch ngang.');
      return;
    }
    setSavingProfile(true);
    setError('');
    try {
      const updated = await api<Profile>('/api/v1/auth/profile', {
        method: 'PATCH',
        body: JSON.stringify({
          display_name: cleanDisplay,
          ...(profile.is_admin ? {} : { username: cleanUsername }),
        }),
      });
      setProfile(updated);
      setDisplayName(updated.display_name || updated.username);
      setUsername(updated.username);
      await auth.refresh();
      toast.success('Đã cập nhật thông tin cá nhân.');
    } catch (e) {
      toast.error(message(e));
    } finally {
      setSavingProfile(false);
    }
  }

  async function savePassword(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!profile) return;
    if (newPassword.length < 8 || newPassword.length > 128) {
      toast.warning('Mật khẩu mới cần từ 8 đến 128 ký tự.');
      return;
    }
    if (newPassword !== confirmPassword) {
      toast.warning('Mật khẩu xác nhận không khớp.');
      return;
    }
    if (profile.has_password && !currentPassword) {
      toast.warning('Vui lòng nhập mật khẩu hiện tại.');
      return;
    }
    setSavingPassword(true);
    setError('');
    try {
      const result = await api<{ revoked_sessions: number }>('/api/v1/auth/profile/password', {
        method: 'POST',
        body: JSON.stringify({
          current_password: profile.has_password ? currentPassword : null,
          new_password: newPassword,
          revoke_other_sessions: revokeOthersOnPw,
        }),
      });
      setCurrentPassword('');
      setNewPassword('');
      setConfirmPassword('');
      await loadProfile();
      await auth.refresh();
      toast.success(
        profile.has_password
          ? result.revoked_sessions > 0
            ? `Đã đổi mật khẩu và đăng xuất ${result.revoked_sessions} thiết bị khác.`
            : 'Đã đổi mật khẩu thành công.'
          : 'Đã tạo mật khẩu đăng nhập thành công.',
      );
    } catch (e) {
      toast.error(message(e));
    } finally {
      setSavingPassword(false);
    }
  }

  async function startGoogleFlow(mode: 'link' | 'change') {
    if (!profile) return;
    if (googleEnabled === false) {
      toast.warning('Chưa cấu hình Google OAuth trong .env (GOOGLE_CLIENT_ID & GOOGLE_CLIENT_SECRET).');
      return;
    }
    if (mode === 'change' && profile.has_password && !googlePassword) {
      toast.warning('Nhập mật khẩu hiện tại để xác nhận đổi tài khoản Google.');
      return;
    }
    setGoogleBusy(true);
    setError('');
    try {
      const { intent } = await api<{ intent: string }>('/api/v1/auth/google/link/prepare', {
        method: 'POST',
        body: JSON.stringify({
          mode,
          current_password: mode === 'change' && profile.has_password ? googlePassword : null,
        }),
      });
      window.location.assign(`/api/v1/auth/google/link/start?intent=${encodeURIComponent(intent)}`);
    } catch (e) {
      toast.error(message(e));
      setGoogleBusy(false);
    }
  }

  async function submitUnlink(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!googlePassword) {
      toast.warning('Nhập mật khẩu hiện tại để gỡ liên kết Google.');
      return;
    }
    setGoogleBusy(true);
    setError('');
    try {
      const updated = await api<Profile>('/api/v1/auth/profile/google/unlink', {
        method: 'POST',
        body: JSON.stringify({ current_password: googlePassword }),
      });
      setProfile(updated);
      setGoogleAction(null);
      setGooglePassword('');
      await auth.refresh();
      toast.info('Đã gỡ liên kết tài khoản Google. Bạn vẫn có thể đăng nhập bằng tên tài khoản và mật khẩu.');
    } catch (e) {
      toast.error(message(e));
    } finally {
      setGoogleBusy(false);
    }
  }

  async function revokeOtherSessions() {
    if (!(await confirmDialog({
      title: 'Đăng xuất thiết bị khác',
      message: 'Đăng xuất tất cả các thiết bị/trình duyệt khác đang mở tài khoản này?',
      confirmLabel: 'Đăng xuất tất cả',
      tone: 'warning',
    }))) return;
    setRevokingSessions(true);
    try {
      const result = await api<{ revoked_sessions: number }>('/api/v1/auth/profile/sessions/revoke-others', {
        method: 'POST',
        body: '{}',
      });
      await loadProfile();
      toast.success(
        result.revoked_sessions > 0
          ? `Đã đăng xuất ${result.revoked_sessions} phiên đăng nhập khác.`
          : 'Hiện không có thiết bị nào khác đang đăng nhập.',
      );
    } catch (e) {
      toast.error(message(e));
    } finally {
      setRevokingSessions(false);
    }
  }

  if (loading) return <PageSkeleton label="Đang tải thông tin cá nhân…" />;
  if (!profile) return <section className="panel"><p className="error" role="alert">{error || 'Không tải được hồ sơ cá nhân.'}</p></section>;

  const effectiveDisplayName = profile.display_name || profile.username;
  const profileDirty = displayName.trim() !== effectiveDisplayName || username.trim().toLowerCase() !== profile.username.toLowerCase();

  return (
    <div className="stack profile-page">
      <section className="panel profile-hero-card">
        <div className="profile-hero-main">
          {profile.avatar_url ? (
            <img className="profile-hero-avatar" src={profile.avatar_url} alt={effectiveDisplayName} referrerPolicy="no-referrer" />
          ) : (
            <div className="profile-hero-avatar profile-hero-monogram" aria-hidden="true">
              {effectiveDisplayName.slice(0, 1).toLocaleUpperCase('vi-VN')}
            </div>
          )}
          <div className="profile-hero-info">
            <h2>{effectiveDisplayName}</h2>
            <p className="muted">@{profile.username} · Tham gia {formatDate(profile.created_at)}</p>
            <div className="detail-badges">
              <span className={`status-badge ${profile.google_linked ? 'success' : 'muted'}`}>
                {profile.google_linked ? `Google: ${profile.google_email || 'Đã liên kết'}` : 'Chưa liên kết Google'}
              </span>
              <span className={`status-badge ${profile.has_password ? 'success' : 'warning'}`}>
                {profile.has_password ? 'Đã có mật khẩu' : 'Chưa đặt mật khẩu'}
              </span>
              <span className="badge">{profile.active_sessions} phiên đang mở</span>
            </div>
          </div>
        </div>
        <div className="profile-hero-meta muted">
          <span>Đăng nhập gần nhất: <strong>{formatDate(profile.last_login_at)}</strong></span>
        </div>
      </section>

      <div className="work-columns">
        <section className="panel">
          <div className="section-heading">
            <div>
              <h2>Thông tin cá nhân</h2>
              <p className="muted">Tên hiển thị sẽ xuất hiện trên giao diện; tên đăng nhập dùng khi đăng nhập bằng mật khẩu.</p>
            </div>
            <UserRound size={18} className="muted" aria-hidden="true" />
          </div>
          <form className="stack" onSubmit={saveProfile} aria-busy={savingProfile}>
            <label className="field">
              Tên hiển thị
              <input
                value={displayName}
                onChange={e => setDisplayName(e.target.value)}
                maxLength={80}
                required
                placeholder="Ví dụ: Nguyễn Dương"
              />
            </label>
            <label className="field">
              Tên đăng nhập (username)
              <input
                value={username}
                onChange={e => setUsername(e.target.value)}
                minLength={3}
                maxLength={32}
                pattern="[A-Za-z0-9_.-]+"
                required
                disabled={profile.is_admin}
                placeholder="vd: nguyenduong"
              />
            </label>
            <p className="muted profile-hint">
              Đổi tên hiển thị hoặc username không làm ảnh hưởng đến kho dữ liệu, biểu đồ hay lịch tự động của bạn.
            </p>
            <div className="toolbar">
              <button className="button" disabled={savingProfile || !profileDirty}>
                <span>{savingProfile ? 'Đang lưu…' : 'Lưu thông tin'}</span>
              </button>
              {profileDirty && <span className="status-badge warning">Có thay đổi chưa lưu</span>}
            </div>
          </form>
        </section>

        <section className="panel">
          <div className="section-heading">
            <div>
              <h2>Tài khoản Google</h2>
              <p className="muted">Đăng nhập nhanh 1 chạm hoặc đổi sang tài khoản Google khác mà không mất dữ liệu.</p>
            </div>
            <GoogleLogo size={20} />
          </div>

          {profile.is_admin ? (
            <p className="empty">Tài khoản quản trị viên chỉ sử dụng đăng nhập bằng mật khẩu để đảm bảo an toàn cổng quản trị.</p>
          ) : (
            <div className="stack">
              <div className="inset profile-google-box">
                {profile.google_linked ? (
                  <>
                    <div className="profile-google-status">
                      <CheckCircle2 size={18} className="profile-ok-icon" aria-hidden="true" />
                      <div>
                        <strong>{profile.google_email || 'Đã liên kết với Google'}</strong>
                        <p className="muted">Liên kết lúc: {formatDate(profile.google_linked_at)}</p>
                      </div>
                    </div>
                    <p className="muted profile-hint">
                      Khi đổi sang tài khoản Google mới, toàn bộ bộ dữ liệu, lịch tự động và địa điểm đã ghim của bạn vẫn được giữ nguyên 100%.
                    </p>
                  </>
                ) : (
                  <>
                    <div className="profile-google-status">
                      <Link2 size={18} className="muted" aria-hidden="true" />
                      <div>
                        <strong>Chưa liên kết tài khoản Google</strong>
                        <p className="muted">Gắn Google vào tài khoản hiện tại để đăng nhập nhanh hơn mà vẫn giữ nguyên dữ liệu đã lưu.</p>
                      </div>
                    </div>
                  </>
                )}
              </div>

              {googleEnabled === false && (
                <p className="muted profile-hint">
                  Google OAuth chưa được bật trong <code>.env</code> (cần điền <code>GOOGLE_CLIENT_ID</code> và <code>GOOGLE_CLIENT_SECRET</code>).
                </p>
              )}

              {!profile.google_linked ? (
                <div className="toolbar">
                  <button
                    type="button"
                    className="button google-auth-btn"
                    disabled={googleBusy || googleEnabled === false}
                    onClick={() => void startGoogleFlow('link')}
                  >
                    <GoogleLogo size={17} />
                    <span>{googleBusy ? 'Đang chuyển tới Google…' : 'Liên kết tài khoản Google'}</span>
                  </button>
                </div>
              ) : (
                <>
                  <div className="toolbar">
                    <button
                      type="button"
                      className="button secondary"
                      disabled={googleBusy || googleEnabled === false}
                      onClick={() => {
                        setGooglePassword('');
                        setGoogleAction(current => (current === 'change' ? null : 'change'));
                      }}
                    >
                      <RefreshCw size={15} aria-hidden="true" />
                      <span>Đổi tài khoản Google</span>
                    </button>
                    <button
                      type="button"
                      className="button danger"
                      disabled={googleBusy || !profile.has_password}
                      title={!profile.has_password ? 'Cần tạo mật khẩu đăng nhập trước khi gỡ Google' : undefined}
                      onClick={() => {
                        setGooglePassword('');
                        setGoogleAction(current => (current === 'unlink' ? null : 'unlink'));
                      }}
                    >
                      <Unlink size={15} aria-hidden="true" />
                      <span>Gỡ liên kết</span>
                    </button>
                  </div>

                  {!profile.has_password && (
                    <p className="muted profile-hint">
                      Tài khoản tạo bằng Google chưa có mật khẩu riêng. Bạn có thể <strong>Đổi tài khoản Google</strong> trực tiếp, hoặc tạo mật khẩu bên dưới trước khi muốn gỡ liên kết Google hoàn toàn.
                    </p>
                  )}

                  {googleAction === 'change' && (
                    <form
                      className="inset stack"
                      onSubmit={e => { e.preventDefault(); void startGoogleFlow('change'); }}
                    >
                      <strong>Xác nhận đổi tài khoản Google</strong>
                      <p className="muted profile-hint">
                        Bạn sẽ được chuyển tới màn hình chọn tài khoản Google mới. Tài khoản Google cũ sẽ tự động được thay thế mà không mất dữ liệu.
                      </p>
                      {profile.has_password && (
                        <label className="field">
                          Nhập mật khẩu hiện tại để xác nhận
                          <input
                            type="password"
                            required
                            autoComplete="current-password"
                            value={googlePassword}
                            onChange={e => setGooglePassword(e.target.value)}
                          />
                        </label>
                      )}
                      <div className="toolbar">
                        <button className="button" disabled={googleBusy}>
                          <GoogleLogo size={16} />
                          <span>{googleBusy ? 'Đang chuyển hướng…' : 'Chọn tài khoản Google mới'}</span>
                        </button>
                        <button type="button" className="button secondary" onClick={() => setGoogleAction(null)}>Hủy</button>
                      </div>
                    </form>
                  )}

                  {googleAction === 'unlink' && profile.has_password && (
                    <form className="inset stack" onSubmit={submitUnlink}>
                      <strong>Xác nhận gỡ liên kết Google</strong>
                      <label className="field">
                        Nhập mật khẩu hiện tại
                        <input
                          type="password"
                          required
                          autoComplete="current-password"
                          value={googlePassword}
                          onChange={e => setGooglePassword(e.target.value)}
                        />
                      </label>
                      <div className="toolbar">
                        <button className="button danger" disabled={googleBusy}>
                          {googleBusy ? 'Đang xử lý…' : 'Xác nhận gỡ liên kết'}
                        </button>
                        <button type="button" className="button secondary" onClick={() => setGoogleAction(null)}>Hủy</button>
                      </div>
                    </form>
                  )}
                </>
              )}
            </div>
          )}
        </section>
      </div>

      <div className="work-columns">
        <section className="panel">
          <div className="section-heading">
            <div>
              <h2>{profile.has_password ? 'Đổi mật khẩu' : 'Tạo mật khẩu đăng nhập'}</h2>
              <p className="muted">
                {profile.has_password
                  ? 'Nên sử dụng mật khẩu tối thiểu 8 ký tự, kết hợp chữ và số.'
                  : 'Đặt thêm mật khẩu để đăng nhập bằng username hoặc làm phương án dự phòng khi cần gỡ Google.'}
              </p>
            </div>
            <KeyRound size={18} className="muted" aria-hidden="true" />
          </div>
          <form className="stack" onSubmit={savePassword} aria-busy={savingPassword}>
            {profile.has_password && (
              <label className="field">
                Mật khẩu hiện tại
                <input
                  type="password"
                  required
                  autoComplete="current-password"
                  value={currentPassword}
                  onChange={e => setCurrentPassword(e.target.value)}
                />
              </label>
            )}
            <div className="field-grid">
              <label className="field">
                Mật khẩu mới
                <input
                  type="password"
                  required
                  minLength={8}
                  maxLength={128}
                  autoComplete="new-password"
                  value={newPassword}
                  onChange={e => setNewPassword(e.target.value)}
                  placeholder="Tối thiểu 8 ký tự"
                />
              </label>
              <label className="field">
                Nhập lại mật khẩu mới
                <input
                  type="password"
                  required
                  minLength={8}
                  maxLength={128}
                  autoComplete="new-password"
                  value={confirmPassword}
                  onChange={e => setConfirmPassword(e.target.value)}
                />
              </label>
            </div>
            {profile.has_password && (
              <label className="check-option">
                <input type="checkbox" checked={revokeOthersOnPw} onChange={e => setRevokeOthersOnPw(e.target.checked)} />
                <span>Đăng xuất tất cả các thiết bị khác sau khi đổi mật khẩu</span>
              </label>
            )}
            <div className="toolbar">
              <button className="button" disabled={savingPassword}>
                {savingPassword ? 'Đang cập nhật…' : profile.has_password ? 'Cập nhật mật khẩu' : 'Tạo mật khẩu'}
              </button>
            </div>
          </form>
        </section>

        <section className="panel">
          <div className="section-heading">
            <div>
              <h2>Bảo mật &amp; Phiên đăng nhập</h2>
              <p className="muted">Kiểm soát các trình duyệt và thiết bị đang giữ phiên đăng nhập của bạn.</p>
            </div>
            <ShieldCheck size={18} className="muted" aria-hidden="true" />
          </div>
          <div className="stack">
            <div className="inset">
              <p style={{ margin: '0 0 6px' }}>
                Hiện có <strong>{profile.active_sessions}</strong> phiên đăng nhập đang hoạt động trên tài khoản này.
              </p>
              <p className="muted profile-hint">
                Nếu bạn vừa đăng nhập ở máy công cộng hoặc nghi ngờ bị lộ phiên, hãy bấm nút bên dưới để thu hồi toàn bộ phiên khác mà vẫn giữ phiên hiện tại.
              </p>
            </div>
            <div className="toolbar">
              <button
                type="button"
                className="button secondary"
                disabled={revokingSessions || profile.active_sessions <= 1}
                onClick={() => void revokeOtherSessions()}
              >
                <LogOut size={15} aria-hidden="true" />
                <span>{revokingSessions ? 'Đang xử lý…' : 'Đăng xuất tất cả thiết bị khác'}</span>
              </button>
            </div>
          </div>
        </section>
      </div>
    </div>
  );
}
