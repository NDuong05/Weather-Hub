import { createContext, useContext, useEffect, useState, type ReactNode } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { api, adminSurface, getSession, setSession, type Session } from './api';
import { toast } from './Toast';

export type User = {
  id: number;
  username: string;
  is_admin: boolean;
  display_name?: string | null;
  avatar_url?: string | null;
  has_password?: boolean;
  google_linked?: boolean;
  google_email?: string | null;
  google_linked_at?: number | null;
  [key: string]: unknown;
};

type Auth = {
  user: User | null;
  session: Session | null;
  loading: boolean;
  error: string;
  login: (payload: Session) => Promise<void>;
  logout: () => Promise<void>;
  refresh: () => Promise<void>;
  retry: () => void;
};

const GOOGLE_ERROR_MESSAGES: Record<string, string> = {
  cancelled: 'Bạn đã hủy đăng nhập bằng Google.',
  admin_not_allowed: 'Tài khoản quản trị viên không dùng đăng nhập Google. Vui lòng đăng nhập bằng mật khẩu.',
  account_disabled: 'Tài khoản này đã bị vô hiệu hóa.',
};

const Context = createContext<Auth>(null!);
export const useAuth = () => useContext(Context);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [current, setCurrent] = useState(getSession);
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [revision, setRevision] = useState(0);
  const cache = useQueryClient();

  function clear() {
    setSession(null);
    setCurrent(null);
    setUser(null);
    cache.clear();
  }

  async function login(payload: Session) {
    if (adminSurface && !payload.is_admin) throw new Error('Tài khoản này không có quyền quản trị.');
    cache.clear();
    setUser(null);
    setSession(payload);
    setCurrent(payload);
    try {
      const verified = await api<User>('/api/v1/auth/me');
      if (adminSurface && !verified.is_admin) throw new Error('Tài khoản này không có quyền quản trị.');
      setUser(verified);
      setError('');
    } catch (e) {
      clear();
      throw e;
    }
  }

  async function refresh() {
    if (!getSession()) return;
    const verified = await api<User>('/api/v1/auth/me', { passive: true });
    if (adminSurface && !verified.is_admin) {
      clear();
      return;
    }
    setUser(verified);
  }

  async function logout() {
    try {
      if (getSession()) await api('/api/v1/auth/logout', { method: 'POST', body: '{}' });
    } finally {
      clear();
    }
  }

  useEffect(() => {
    const listener = () => clear();
    window.addEventListener('weatherhub:unauthorized', listener);
    return () => window.removeEventListener('weatherhub:unauthorized', listener);
  }, [cache]);

  useEffect(() => {
    let active = true;
    async function restore() {
      setLoading(true);
      setError('');
      try {
        const params = new URLSearchParams(location.search);
        const handoff = params.get('handoff') || params.get('ticket') || params.get('admin_ticket');
        const googleTicket = params.get('google_ticket');
        const googleError = params.get('google_error');

        if (googleTicket || googleError || (adminSurface && handoff)) {
          params.delete('handoff');
          params.delete('ticket');
          params.delete('admin_ticket');
          params.delete('google_ticket');
          params.delete('google_error');
          history.replaceState(null, '', location.pathname + (params.size ? '?' + params : ''));
        }

        if (googleTicket || (adminSurface && handoff)) {
          const verifier = sessionStorage.getItem('weatherhub.google.verifier');
          sessionStorage.removeItem('weatherhub.google.verifier');
          if (googleTicket && !verifier) {
            throw new Error('Thiếu xác nhận trình duyệt Google. Hãy đăng nhập lại.');
          }
          const payload = await api<Session>(
            googleTicket ? '/api/v1/auth/google/redeem' : '/api/v1/auth/admin/handoff/redeem',
            {
              method: 'POST',
              body: JSON.stringify(googleTicket ? { ticket: googleTicket, verifier } : { ticket: handoff }),
            },
          );
          if (active) {
            await login(payload);
            if (googleTicket) toast.success('Đăng nhập bằng Google thành công.');
          }
        } else if (getSession()) {
          const result = await api<User>('/api/v1/auth/me', { passive: true });
          if (adminSurface && !result.is_admin) {
            clear();
            throw new Error('Tài khoản không có quyền quản trị.');
          }
          if (active) {
            setCurrent(getSession());
            setUser(result);
          }
        }

        if (googleError) {
          const msg = GOOGLE_ERROR_MESSAGES[googleError] || 'Không đăng nhập được bằng Google. Vui lòng thử lại.';
          if (googleError === 'cancelled') toast.info(msg);
          else toast.error(msg);
          return;
        }
      } catch (e) {
        if (active) setError(e instanceof Error ? e.message : 'Không khôi phục được phiên.');
      } finally {
        if (active) setLoading(false);
      }
    }
    void restore();
    return () => {
      active = false;
    };
  }, [revision]);

  useEffect(() => {
    if (!current) return;
    const timeout = setTimeout(clear, Math.max(0, current.expires_at * 1000 - Date.now()));
    return () => clearTimeout(timeout);
  }, [current]);

  return (
    <Context.Provider
      value={{
        user,
        session: current,
        loading,
        error,
        login,
        logout,
        refresh,
        retry: () => setRevision(n => n + 1),
      }}
    >
      {children}
    </Context.Provider>
  );
}
