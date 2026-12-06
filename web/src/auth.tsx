import { createContext, useContext, useEffect, useState, type ReactNode } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { api, adminSurface, getSession, setSession, type Session } from './api';

type User = { id: number; username: string; is_admin: boolean; [key: string]: unknown };
type Auth = { user: User | null; session: Session | null; loading: boolean; error: string; login: (payload: Session) => Promise<void>; logout: () => Promise<void>; retry: () => void };
const Context = createContext<Auth>(null!);
export const useAuth = () => useContext(Context);
export function AuthProvider({ children }: { children: ReactNode }) {
  const [current, setCurrent] = useState(getSession);
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [revision, setRevision] = useState(0);
  const cache = useQueryClient();
  function clear() { setSession(null); setCurrent(null); setUser(null); cache.clear(); }
  async function login(payload: Session) {
    if (adminSurface && !payload.is_admin) throw new Error('Tài khoản này không có quyền quản trị.');
    cache.clear(); setUser(null); setSession(payload); setCurrent(payload);
    try {
      const verified = await api<User>('/api/v1/auth/me');
      if (adminSurface && !verified.is_admin) throw new Error('Tài khoản này không có quyền quản trị.');
      setUser(verified); setError('');
    } catch (e) { clear(); throw e; }
  }
  async function logout() {
    try { if (getSession()) await api('/api/v1/auth/logout', { method: 'POST', body: '{}' }); }
    finally { clear(); }
  }
  useEffect(() => {
    const listener = () => clear();
    window.addEventListener('weatherhub:unauthorized', listener);
    return () => window.removeEventListener('weatherhub:unauthorized', listener);
  }, [cache]);
  useEffect(() => {
    let active = true;
    async function restore() {
      setLoading(true); setError('');
      try {
        const params = new URLSearchParams(location.search);
        const handoff = params.get('handoff') || params.get('ticket') || params.get('admin_ticket');
        const googleTicket = params.get('google_ticket');
        if (googleTicket || (adminSurface && handoff)) {
          params.delete('handoff'); params.delete('ticket'); params.delete('admin_ticket'); params.delete('google_ticket');
          history.replaceState(null, '', location.pathname + (params.size ? '?' + params : ''));
          const verifier = sessionStorage.getItem('weatherhub.google.verifier');
          sessionStorage.removeItem('weatherhub.google.verifier');
          if (googleTicket && !verifier) throw new Error('Thiếu xác nhận trình duyệt Google. Hãy đăng nhập lại.');
          const payload = await api<Session>(googleTicket ? '/api/v1/auth/google/redeem' : '/api/v1/auth/admin/handoff/redeem', {
            method: 'POST', body: JSON.stringify(googleTicket ? { ticket: googleTicket, verifier } : { ticket: handoff }),
          });
          if (active) await login(payload);
        } else if (getSession()) {
          const result = await api<User>('/api/v1/auth/me', { passive: true });
          if (adminSurface && !result.is_admin) { clear(); throw new Error('Tài khoản không có quyền quản trị.'); }
          if (active) { setCurrent(getSession()); setUser(result); }
        }
        if (params.get('google_error')) throw new Error('Không đăng nhập được bằng Google.');
      } catch (e) { if (active) setError(e instanceof Error ? e.message : 'Không khôi phục được phiên.'); }
      finally { if (active) setLoading(false); }
    }
    void restore();
    return () => { active = false; };
  }, [revision]);
  useEffect(() => {
    if (!current) return;
    const timeout = setTimeout(clear, Math.max(0, current.expires_at * 1000 - Date.now()));
    return () => clearTimeout(timeout);
  }, [current]);
  return <Context.Provider value={{ user, session: current, loading, error, login, logout, retry: () => setRevision(n => n + 1) }}>{children}</Context.Provider>;
}
