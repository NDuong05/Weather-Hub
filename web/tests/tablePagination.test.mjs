import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import ts from 'typescript';

const source = await readFile(new URL('../src/features/user/tablePaginationUtils.ts', import.meta.url), 'utf8');
const javascript = ts.transpileModule(source, {
  compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.ES2022 },
}).outputText;

const utils = await import('data:text/javascript;base64,' + Buffer.from(javascript).toString('base64'));

test('Table pagination utilities', async t => {
  await t.test('clamps pages and computes slice bounds accurately', () => {
    assert.deepEqual(utils.clampPage(1, 25, 20), { totalPages: 2, safePage: 1, startIndex: 0, endIndex: 20 });
    assert.deepEqual(utils.clampPage(2, 25, 20), { totalPages: 2, safePage: 2, startIndex: 20, endIndex: 25 });
    assert.deepEqual(utils.clampPage(99, 25, 20), { totalPages: 2, safePage: 2, startIndex: 20, endIndex: 25 });
    assert.deepEqual(utils.clampPage(-3, 25, 20), { totalPages: 2, safePage: 1, startIndex: 0, endIndex: 20 });
    assert.deepEqual(utils.clampPage(1, 0, 20), { totalPages: 1, safePage: 1, startIndex: 0, endIndex: 0 });
  });

  await t.test('builds compact page list with ellipsis for large datasets', () => {
    assert.deepEqual(utils.buildPageItems(1, 2), [1, 2]);
    assert.deepEqual(utils.buildPageItems(4, 7), [1, 2, 3, 4, 5, 6, 7]);
    assert.deepEqual(utils.buildPageItems(1, 36), [1, 2, 'ellipsis', 36]);
    assert.deepEqual(utils.buildPageItems(18, 36), [1, 'ellipsis', 17, 18, 19, 'ellipsis', 36]);
    assert.deepEqual(utils.buildPageItems(36, 36), [1, 'ellipsis', 35, 36]);
  });

  await t.test('formats numeric cells cleanly without float precision artifacts', () => {
    assert.equal(utils.formatTableCellNumber(null), '—');
    assert.equal(utils.formatTableCellNumber(undefined), '—');
    assert.equal(utils.formatTableCellNumber(Number.NaN), '—');
    assert.equal(utils.formatTableCellNumber(-0.00001), '0');
    assert.equal(utils.formatTableCellNumber(-4.030000000000001), '-4.03');
    assert.equal(utils.formatTableCellNumber(-7.104076213141466), '-7.1041');
    assert.equal(utils.formatTableCellNumber(26.7), '26.7');
  });
});
