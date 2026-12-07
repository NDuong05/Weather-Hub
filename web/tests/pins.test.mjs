import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import ts from 'typescript';

const source = await readFile(new URL('../src/features/user/pins.ts', import.meta.url), 'utf8');
const javascript = ts.transpileModule(source, {
  compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.ES2022 },
}).outputText;

let revision = 0;
async function loadPins() {
  return import('data:text/javascript;base64,' + Buffer.from(javascript + `\n// rev ${++revision}`).toString('base64'));
}

function createStorage(throwOnSet = false) {
  const values = new Map();
  return {
    getItem: k => values.get(k) ?? null,
    setItem: (k, v) => {
      if (throwOnSet) throw new Error('quota exceeded');
      values.set(k, v);
    },
    removeItem: k => values.delete(k),
    values,
  };
}

test('Home chart pins helpers', async t => {
  const original = Object.fromEntries(['window', 'localStorage'].map(k => [k, Object.getOwnPropertyDescriptor(globalThis, k)]));
  t.after(() => {
    for (const [k, descriptor] of Object.entries(original)) {
      if (descriptor) Object.defineProperty(globalThis, k, descriptor);
      else delete globalThis[k];
    }
  });

  await t.test('pinStorageKey formats user id and guest fallback', async () => {
    globalThis.window = new EventTarget();
    globalThis.localStorage = createStorage();
    const pins = await loadPins();
    assert.equal(pins.MAX_HOME_PINS, 3);
    assert.equal(pins.MAX_LIVE_SCHEDULES, 5);
    assert.equal(pins.pinStorageKey(42), 'weatherhub.pins.42');
    assert.equal(pins.pinStorageKey('u-1'), 'weatherhub.pins.u-1');
    assert.equal(pins.pinStorageKey(undefined), 'weatherhub.pins.guest');
  });

  await t.test('readPinnedIds sanitizes invalid JSON, non-strings, duplicates without capping count', async () => {
    globalThis.window = new EventTarget();
    globalThis.localStorage = createStorage();
    const pins = await loadPins();
    const key = pins.pinStorageKey('u1');

    assert.deepEqual(pins.readPinnedIds(key), []);

    localStorage.setItem(key, '{bad-json');
    assert.deepEqual(pins.readPinnedIds(key), []);

    localStorage.setItem(key, JSON.stringify({ not: 'an array' }));
    assert.deepEqual(pins.readPinnedIds(key), []);

    localStorage.setItem(key, JSON.stringify(['a', 123, null, 'b', 'a', 'c', 'd', 'e', 'f']));
    assert.deepEqual(pins.readPinnedIds(key), ['a', 'b', 'c', 'd', 'e', 'f']);
  });

  await t.test('writePinnedIds preserves pin order, deduplicates, allows unlimited pins, and dispatches event', async () => {
    const browser = new EventTarget();
    globalThis.window = browser;
    globalThis.localStorage = createStorage();
    const pins = await loadPins();
    const key = pins.pinStorageKey('u2');

    let eventCount = 0;
    browser.addEventListener('weatherhub:pins-changed', () => { eventCount += 1; });

    const written = pins.writePinnedIds(key, ['first', 'second', 'first', 'third', 'fourth', 'fifth', 'sixth']);
    assert.deepEqual(written, ['first', 'second', 'third', 'fourth', 'fifth', 'sixth']);
    assert.deepEqual(JSON.parse(localStorage.getItem(key)), ['first', 'second', 'third', 'fourth', 'fifth', 'sixth']);
    assert.equal(eventCount, 1);
  });

  await t.test('writePinnedIds degrades gracefully when localStorage throws', async () => {
    const browser = new EventTarget();
    globalThis.window = browser;
    globalThis.localStorage = createStorage(true);
    const pins = await loadPins();

    let fired = false;
    browser.addEventListener('weatherhub:pins-changed', () => { fired = true; });

    assert.deepEqual(pins.writePinnedIds('k', ['x', 'y']), ['x', 'y']);
    assert.equal(fired, true);
  });

  await t.test('sortCollectionsByPriority prioritizes active live schedules first, then pin order, then recency', async () => {
    globalThis.window = new EventTarget();
    globalThis.localStorage = createStorage();
    const pins = await loadPins();

    const entries = [
      { id: 'an-giang' },
      { id: 'da-nang' },
      { id: 'hoang-sa' },
      { id: 'vung-tau' },
      { id: 'ha-noi' },
    ];
    const pinList = ['an-giang', 'da-nang', 'hoang-sa', 'vung-tau'];
    const activeLive = ['an-giang', 'da-nang', 'vung-tau'];

    const orderedIds = pins.prioritizeCollectionIds(pinList, activeLive);
    assert.deepEqual(orderedIds, ['an-giang', 'da-nang', 'vung-tau', 'hoang-sa']);

    const sorted = pins.sortCollectionsByPriority(entries, pinList, activeLive).map(e => e.id);
    assert.deepEqual(sorted, ['an-giang', 'da-nang', 'vung-tau', 'hoang-sa', 'ha-noi']);
  });
});
