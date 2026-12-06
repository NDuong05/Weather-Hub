export type Session = { access_token: string; expires_at: number; username: string; is_admin: boolean };
declare global {
  interface Window { WEATHERHUB_CONFIG?: { surface?: string; userUrl?: string; adminUrl?: string } }
}
export const config = window.WEATHERHUB_CONFIG || {};
export const adminSurface = config.surface === 'admin' || import.meta.env.VITE_SURFACE === 'admin';
const sessionKey = `weatherhub.react.session.${adminSurface ? 'admin' : 'user'}`;
let session: Session | null = null;
try {
  const saved = JSON.parse(sessionStorage.getItem(sessionKey) || 'null');
  if (saved && typeof saved.access_token === 'string' && saved.expires_at > Date.now() / 1000) session = saved;
} catch { /* Storage may be unavailable. */ }
export function getSession() { return session; }
export function setSession(value: Session | null) {
  session = value;
  try { if (value) sessionStorage.setItem(sessionKey, JSON.stringify(value)); else sessionStorage.removeItem(sessionKey); } catch { /* Memory session still works. */ }
}
export class ApiError extends Error {
  constructor(message: string, public status: number) { super(message); }
}
async function request(path: string, options: RequestInit & { passive?: boolean } = {}) {
  const { passive, ...init } = options;
  const headers = new Headers(init.headers);
  if (session) headers.set('Authorization', `Bearer ${session.access_token}`);
  if (passive) headers.set('X-Weather-Activity', 'passive');
  if (init.body && !(init.body instanceof FormData) && !(init.body instanceof ArrayBuffer) && !ArrayBuffer.isView(init.body)) headers.set('Content-Type', 'application/json');
  let response: Response;
  try {
    response = await fetch(path, { ...init, headers, signal: init.signal || AbortSignal.timeout(180_000), cache: 'no-store' });
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') throw error;
    throw new ApiError('Không kết nối được API hoặc yêu cầu quá thời gian. Vui lòng thử lại.', 0);
  }
  if (!response.ok) {
    const payload = await response.json().catch(() => null);
    const detail = payload?.detail;
    const message = typeof detail === 'string' ? detail : Array.isArray(detail) ? detail.map((item: { msg: string }) => item.msg).join('; ') : `Yêu cầu thất bại (${response.status}).`;
    if (response.status === 401 && session) {
      setSession(null);
      window.dispatchEvent(new Event('weatherhub:unauthorized'));
    }
    throw new ApiError(message, response.status);
  }
  return response;
}
export async function api<T = any>(path: string, options?: RequestInit & { passive?: boolean }): Promise<T> {
  const response = await request(path, options);
  return response.status === 204 ? undefined as T : response.json();
}
export async function download(path: string, filename: string) {
  const response = await request(path);
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement('a');
  link.href = url; link.download = filename; link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
