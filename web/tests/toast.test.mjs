import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import ts from 'typescript';

const source = await readFile(new URL('../src/toastStore.ts', import.meta.url), 'utf8');
const javascript = ts.transpileModule(source, {
  compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.ES2022 },
}).outputText;

const store = await import('data:text/javascript;base64,' + Buffer.from(javascript).toString('base64'));

test('Toast notification store', async t => {
  t.beforeEach(() => { store.clearToasts(); });

  await t.test('creates success, error, warning, and info toasts with default titles', () => {
    const id1 = store.toast.success('Đã lưu cấu hình');
    const id2 = store.toast.error('Mất kết nối', 'Lỗi mạng');
    const id3 = store.toast.warning('Đã đạt giới hạn 5/5');
    const id4 = store.toast.info('Đang đồng bộ');

    const list = store.getToasts();
    assert.equal(list.length, 4);
    assert.deepEqual(list.map(x => x.id), [id1, id2, id3, id4]);
    assert.equal(list[0].title, 'Thành công');
    assert.equal(list[1].title, 'Lỗi mạng');
    assert.equal(list[2].tone, 'warning');
    assert.equal(list[3].tone, 'info');
  });

  await t.test('ignores blank messages and deduplicates rapid identical toasts', () => {
    assert.equal(store.toast.info('   '), -1);
    const first = store.toast.success('Đã ghim');
    const second = store.toast.success('Đã ghim');
    assert.equal(first, second);
    assert.equal(store.getToasts().length, 1);
  });

  await t.test('caps queue to MAX_TOASTS and notifies subscribers on dismiss', () => {
    const snapshots = [];
    const unsubscribe = store.subscribeToasts(s => snapshots.push(s.length));

    for (let i = 1; i <= 6; i++) store.toast.info(`Thông báo ${i}`);
    const list = store.getToasts();
    assert.equal(list.length, store.MAX_TOASTS);
    assert.equal(list[0].message, 'Thông báo 3');
    assert.equal(list[3].message, 'Thông báo 6');

    store.dismissToast(list[0].id);
    assert.equal(store.getToasts().length, 3);
    assert.equal(snapshots[snapshots.length - 1], 3);
    unsubscribe();
  });
});
