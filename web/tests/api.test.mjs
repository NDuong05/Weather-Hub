import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import ts from 'typescript';

const source = await readFile(new URL('../src/api.ts', import.meta.url), 'utf8');
const javascript = ts.transpileModule(source.replace('import.meta.env.VITE_SURFACE', 'undefined'), {
  compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.ES2022 },
}).outputText;
const session = { access_token: 'test-token', expires_at: 4102444800, username: 'qa', is_admin: false };
let revision = 0;
function storage() {
  const values = new Map();
  return { getItem: k => values.get(k) ?? null, setItem: (k, v) => values.set(k, v), removeItem: k => values.delete(k), values };
}
async function setup(surface = 'user') {
  const browser = new EventTarget();
  browser.WEATHERHUB_CONFIG = { surface };
  globalThis.window = browser;
  globalThis.sessionStorage = storage();
  globalThis.localStorage = storage();
  return () => import('data:text/javascript;base64,' + Buffer.from(javascript + `\n// instance ${++revision}`).toString('base64'));
}

test('React API/session regression checks', async t => {
  const original = Object.fromEntries(['window', 'sessionStorage', 'localStorage', 'fetch'].map(k => [k, Object.getOwnPropertyDescriptor(globalThis, k)]));
  t.after(() => { for (const [k, descriptor] of Object.entries(original)) { if (descriptor) Object.defineProperty(globalThis, k, descriptor); else delete globalThis[k]; } });

  await t.test('stores token in sessionStorage only and clears on logout', async () => {
    const load = await setup(); const api = await load();
    api.setSession(session);
    assert.deepEqual(JSON.parse(sessionStorage.getItem('weatherhub.react.session.user')), session);
    assert.equal(localStorage.values.size, 0);
    api.setSession(null);
    assert.equal(sessionStorage.getItem('weatherhub.react.session.user'), null);
  });
  await t.test('expired user sessions are not restored', async () => {
    const load = await setup();
    sessionStorage.setItem('weatherhub.react.session.user', JSON.stringify({ ...session, expires_at: 1 }));
    assert.equal((await load()).getSession(), null);
  });
  await t.test('admin does not restore a user-surface session', async () => {
    const load = await setup('admin');
    sessionStorage.setItem('weatherhub.react.session.user', JSON.stringify(session));
    const api = await load(); assert.equal(api.getSession(), null);
    api.setSession({ ...session, is_admin: true });
    assert.ok(sessionStorage.getItem('weatherhub.react.session.admin'));
  });
  await t.test('bearer/passive headers without URL token', async () => {
    const load = await setup(); const api = await load(); api.setSession(session);
    let request;
    globalThis.fetch = async (path, init) => { request = { path, init }; return new Response('{"ok":true}'); };
    assert.deepEqual(await api.api('/api/v1/jobs', { passive: true }), { ok: true });
    assert.equal(request.path, '/api/v1/jobs');
    assert.equal(request.init.headers.get('Authorization'), 'Bearer test-token');
    assert.equal(request.init.headers.get('X-Weather-Activity'), 'passive');
    assert.equal(request.init.cache, 'no-store');
  });
  await t.test('401 clears session; 403 preserves it', async () => {
    const load = await setup(); const api = await load();
    let events = 0; window.addEventListener('weatherhub:unauthorized', () => events++);
    for (const status of [403, 401]) {
      api.setSession(session);
      globalThis.fetch = async () => new Response('{"detail":"denied"}', { status });
      await assert.rejects(api.api('/api/v1/auth/me'), e => e.status === status && e.message === 'denied');
      assert.deepEqual(api.getSession(), status === 401 ? null : session);
    }
    assert.equal(events, 1);
  });
  await t.test('empty success and network failures', async () => {
    const load = await setup(); const api = await load();
    globalThis.fetch = async () => new Response(null, { status: 204 });
    assert.equal(await api.api('/api/v1/notifications/read', { method: 'POST' }), undefined);
    globalThis.fetch = async () => { throw new TypeError('offline'); };
    await assert.rejects(api.api('/api/v1/jobs'), e => e.status === 0);
  });
});
