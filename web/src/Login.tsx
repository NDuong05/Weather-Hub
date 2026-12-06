import { useState, type FormEvent } from 'react';
import { api, adminSurface, type Session } from './api';
import { useAuth } from './auth';
import { toast } from './Toast';
export default function Login() {
  const auth = useAuth();
  const [register, setRegister] = useState(false);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setBusy(true); setError('');
    const fields = new FormData(event.currentTarget);
    try {
      await auth.login(await api<Session>('/api/v1/auth/' + (register ? 'register' : 'login'), {
        method: 'POST', body: JSON.stringify({ username: fields.get('username'), password: fields.get('password') }),
      }));
      toast.success(register ? 'Đã tạo tài khoản và đăng nhập thành công.' : 'Đăng nhập thành công.');
    } catch (e) { const msg = (e as Error).message; setError(msg); toast.error(msg); } finally { setBusy(false); }
  }
  async function google() {
    setError('');
    try {
      const hex = (bytes: Uint8Array) => Array.from(bytes, n => n.toString(16).padStart(2, '0')).join('');
      const verifier = hex(crypto.getRandomValues(new Uint8Array(32)));
      const challenge = hex(new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(verifier))));
      sessionStorage.setItem('weatherhub.google.verifier', verifier);
      location.assign('/api/v1/auth/google/start?challenge=' + challenge);
    } catch { setError('Không thể khởi tạo đăng nhập Google trong trình duyệt này.'); }
  }
  return <section className="panel login-panel">
    <span className="eyebrow">{adminSurface ? 'CỔNG QUẢN TRỊ' : 'WEATHER HUB'}</span>
    <h1>{register ? 'Tạo tài khoản' : 'Đăng nhập'}</h1>
    <p className="muted">{adminSurface ? 'Quản lý và vận hành hệ thống khí tượng.' : 'Tiếp tục với dữ liệu và không gian phân tích của bạn.'}</p>
    <form onSubmit={submit} className="stack" aria-busy={busy}>
      <label className="field">Tên tài khoản<input name="username" required minLength={3} maxLength={32} pattern="[A-Za-z0-9_.-]+" autoComplete="username" /></label>
      <label className="field">Mật khẩu<input name="password" type="password" required minLength={register ? 8 : 1} maxLength={128} autoComplete={register ? 'new-password' : 'current-password'} /></label>
      {(error || auth.error) && <p className="error" role="alert">{error || auth.error}</p>}
      <button className="button" disabled={busy}>{busy ? 'Đang xử lý…' : register ? 'Đăng ký' : 'Đăng nhập'}</button>
    </form>
    {!adminSurface && <div className="stack login-alternatives"><button className="button secondary" disabled={busy} onClick={google}>Đăng nhập bằng Google</button><button className="text-button" disabled={busy} onClick={() => { setRegister(!register); setError(''); }}>{register ? 'Đã có tài khoản? Đăng nhập' : 'Chưa có tài khoản? Đăng ký'}</button></div>}
  </section>;
}
