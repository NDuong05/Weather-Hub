import { Component, Suspense, lazy, useEffect, useRef, useState, type ReactNode } from 'react';
import { NavLink, Navigate, Route, Routes, useLocation } from 'react-router-dom';
import { Home, CloudDownload, FolderOpen, ChartNoAxesCombined, Users, CalendarClock, Bell, Settings, ChevronsLeft, ChevronsRight, Sun, Moon, LogOut, Shield, Image, Sparkles } from 'lucide-react';
import { adminSurface, api, config } from './api';
import { useAuth } from './auth';
import Login from './Login';
import ConfirmDialogHost from './ConfirmDialog';
import Notifications from './Notifications';
import { PageSkeleton } from './Skeleton';
import ToastViewport, { toast } from './Toast';
import EraDrawer from './features/user/EraDrawer';
const UserPages = lazy(() => import('./features/user/index'));
const AdminPages = lazy(() => import('./features/admin/AdminPages'));
const userNavigation = [
  ['/', 'Trang chủ', Home, 'Tổng quan thời tiết & địa điểm đã ghim'],
  ['/collect', 'Thu thập', CloudDownload, 'Thu thập chuỗi dữ liệu khí hậu theo giờ'],
  ['/library', 'Kho dữ liệu', FolderOpen, 'Quản lý dữ liệu đã lưu & lịch cập nhật'],
  ['/charts', 'Biểu đồ', ChartNoAxesCombined, 'Phân tích chuỗi thời gian & xuất dữ liệu'],
] as const;
const adminNavigation = [
  ['/', 'Tổng quan', Home, 'Giám sát vận hành & lưu trữ hệ thống'],
  ['/users', 'Tài khoản', Users, 'Quản lý người dùng & phân quyền'],
  ['/collections', 'Thu thập', FolderOpen, 'Theo dõi tác vụ & dữ liệu toàn hệ thống'],
  ['/live', 'Lịch trực tiếp', CalendarClock, 'Điều phối lịch cập nhật tự động'],
  ['/notifications', 'Thông báo', Bell, 'Soạn & quản lý thông báo hệ thống'],
  ['/poster', 'Quản lý Poster', Image, 'Cấu hình ảnh bìa & thông điệp Trang chủ'],
  ['/era', 'Trợ lý ERA', Sparkles, 'Quản lý thẻ tri thức & giám sát ERA'],
  ['/system', 'Hệ thống', Settings, 'Theo dõi & bảo trì bộ nhớ đệm dùng chung'],
] as const;
class ErrorBoundary extends Component<{ children: ReactNode }, { error: string }> {
  state = { error: '' };
  static getDerivedStateFromError(error: Error) { return { error: error.message }; }
  render() { return this.state.error ? <section className="panel"><h1>Không tải được giao diện</h1><p className="error">{this.state.error}</p><button className="button" onClick={() => window.location.reload()}>Tải lại</button></section> : this.props.children; }
}
export default function App() {
  const auth = useAuth();
  const location = useLocation();
  const [theme, setTheme] = useState(document.documentElement.dataset.theme || 'light');
  const [collapsed, setCollapsed] = useState(() => { try { return localStorage.getItem('era5.sidebar.collapsed') === 'true'; } catch { return false; } });
  const [drawer, setDrawer] = useState(false);
  const drawerButton = useRef<HTMLButtonElement>(null);
  const closeDrawer = () => { setDrawer(false); drawerButton.current?.focus(); };
  useEffect(() => {
    if (!drawer) return;
    const onKey = (event: KeyboardEvent) => { if (event.key === 'Escape') closeDrawer(); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [drawer]);
  useEffect(() => { setDrawer(false); }, [location.pathname]);
  const navigation = adminSurface ? adminNavigation : userNavigation;
  const currentNav = navigation.find(([path]) => path === location.pathname);
  const currentTitle = currentNav?.[1]
    || (location.pathname === '/profile' ? 'Thông tin cá nhân' : location.pathname === '/login' ? 'Đăng nhập' : 'Tài khoản');
  const currentDescription = currentNav?.[3]
    || (location.pathname === '/profile' ? 'Hồ sơ tài khoản, bảo mật & liên kết Google' : location.pathname === '/login' ? 'Đăng nhập để đồng bộ dữ liệu thời tiết' : '');
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    try { localStorage.setItem('era5.appearance.v1', theme); localStorage.setItem('era5.sidebar.collapsed', String(collapsed)); } catch { /* Storage is optional for appearance. */ }
  }, [theme, collapsed]);
  useEffect(() => {
    const frame = requestAnimationFrame(() => window.dispatchEvent(new Event('resize')));
    return () => cancelAnimationFrame(frame);
  }, [collapsed]);
  async function openAdmin() {
    try {
      const { ticket } = await api('/api/v1/auth/admin/handoff', { method: 'POST', body: '{}' });
      const url = new URL(config.adminUrl || 'http://localhost:8502');
      url.searchParams.set('handoff', ticket); window.location.assign(url.href);
    } catch (e) { toast.error((e as Error).message); }
  }
  const protectedPage = (page: string) => auth.loading ? <PageSkeleton label="Đang kiểm tra phiên đăng nhập…" /> : !auth.user ? <Login /> : adminSurface ? <AdminPages page={page} theme={theme} onThemeChange={setTheme} /> : <UserPages page={page} theme={theme} />;
  return <div className={'workspace' + (collapsed ? ' collapsed' : '') + (adminSurface ? ' admin-mode' : ' user-mode')}>
    <a className="skip-link" href="#main">Đến nội dung chính</a>
    {drawer && <button className="drawer-backdrop" aria-label="Đóng menu" onClick={closeDrawer} />}
    <aside className={'sidebar' + (drawer ? ' drawer-open' : '')}><header className="brand-row"><button className="icon-button drawer-close" aria-label="Đóng menu" onClick={closeDrawer}>×</button><NavLink to="/" className="wordmark" aria-label="Weather Hub">Weather <span>Hub</span></NavLink><button className="icon-button collapse-control" aria-expanded={!collapsed} aria-controls="primary-navigation" onClick={() => setCollapsed(!collapsed)} aria-label={collapsed ? 'Mở rộng thanh điều hướng' : 'Thu gọn thanh điều hướng'}>{collapsed ? <ChevronsRight size={18} /> : <ChevronsLeft size={18} />}</button></header>
      <small className="sidebar-caption">{adminSurface ? 'QUẢN TRỊ HỆ THỐNG' : 'KHÔNG GIAN LÀM VIỆC'}</small>
      <nav id="primary-navigation" aria-label="Điều hướng chính">{navigation.map(([path, label, Icon]) => <NavLink to={path} end={path === '/'} key={path} aria-label={label} title={label}><Icon size={20} /><span>{label}</span></NavLink>)}</nav>
      <footer className="sidebar-footer">{!auth.user && <button className="sidebar-action" aria-label={theme === 'dark' ? 'Giao diện sáng' : 'Giao diện tối'} onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')}>{theme === 'dark' ? <Sun size={20} /> : <Moon size={20} />}<span>{theme === 'dark' ? 'Giao diện sáng' : 'Giao diện tối'}</span></button>}
        {auth.user?.is_admin && !adminSurface && <button className="sidebar-action" aria-label="Cổng quản trị" onClick={openAdmin}><Shield size={20} /><span>Cổng quản trị</span></button>}
        {auth.user ? (
          <div className="sidebar-profile">
            {adminSurface ? (
              <div className="sidebar-profile-identity">
                <span className="sidebar-avatar" aria-hidden="true">{(auth.user.display_name || auth.user.username).slice(0, 1).toLocaleUpperCase('vi-VN')}</span>
                <div className="account-label" title={auth.user.display_name || auth.user.username}>{auth.user.display_name || auth.user.username}</div>
              </div>
            ) : (
              <NavLink to="/profile" className="sidebar-profile-identity sidebar-profile-link" title="Thông tin cá nhân" aria-label="Thông tin cá nhân">
                {auth.user.avatar_url
                  ? <img className="sidebar-avatar sidebar-avatar-img" src={auth.user.avatar_url} alt="" referrerPolicy="no-referrer" />
                  : <span className="sidebar-avatar" aria-hidden="true">{(auth.user.display_name || auth.user.username).slice(0, 1).toLocaleUpperCase('vi-VN')}</span>}
                <div className="account-label">{auth.user.display_name || auth.user.username}</div>
              </NavLink>
            )}
            <button className="icon-button" aria-label={theme === 'dark' ? 'Giao diện sáng' : 'Giao diện tối'} title={theme === 'dark' ? 'Giao diện sáng' : 'Giao diện tối'} onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')}>{theme === 'dark' ? <Sun size={20} /> : <Moon size={20} />}</button>
            <button className="icon-button" aria-label="Đăng xuất" title="Đăng xuất" onClick={() => void auth.logout().then(() => toast.info('Đã đăng xuất khỏi tài khoản.')).catch(e => toast.error(e.message))}><LogOut size={20} /></button>
          </div>
        ) : <NavLink className="sidebar-action" aria-label="Đăng nhập" to="/login"><Users size={20} /><span>Đăng nhập</span></NavLink>}
      </footer>
    </aside>
    <div className="main-shell"><header className="topbar"><button ref={drawerButton} className="icon-button drawer-toggle" aria-label="Mở menu" aria-expanded={drawer} aria-controls="primary-navigation" onClick={() => setDrawer(true)}>☰</button><div className="topbar-heading" key={location.pathname}><div className="topbar-heading-text"><span className="topbar-page-title">{currentTitle}</span>{currentDescription && <span className="topbar-page-desc">{currentDescription}</span>}</div></div><span className="timezone">UTC+7</span><Notifications /></header><main id="main" tabIndex={-1}>{auth.error && auth.user && <p className="error" role="alert">{auth.error}</p>}<ErrorBoundary key={location.pathname + ':' + auth.user?.id}><Suspense fallback={<PageSkeleton />}><div className="page-transition" key={location.pathname}><Routes>
      <Route path="/login" element={auth.user ? <Navigate to="/" replace /> : auth.loading ? <PageSkeleton label="Đang khôi phục phiên…" /> : <Login />} />
      {adminSurface ? adminNavigation.map(([path]) => <Route key={path} path={path} element={protectedPage(path === '/' ? 'overview' : path.slice(1))} />) : <><Route path="/" element={auth.loading ? <PageSkeleton label="Đang khôi phục phiên…" /> : <UserPages page="home" theme={theme} />} /><Route path="/collect" element={protectedPage('collect')} /><Route path="/library" element={protectedPage('library')} /><Route path="/charts" element={protectedPage('charts')} /><Route path="/profile" element={protectedPage('profile')} /></>}
      <Route path="*" element={<section className="panel"><h1>Không tìm thấy trang</h1><NavLink to="/">Về trang chủ</NavLink></section>} />
    </Routes></div></Suspense></ErrorBoundary></main></div>
    <ToastViewport />
    <ConfirmDialogHost />
    <EraDrawer enabled={Boolean(auth.user && !adminSurface)} />
  </div>;
}
