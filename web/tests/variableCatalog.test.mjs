import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import ts from 'typescript';

const source = await readFile(new URL('../src/features/user/variableCatalog.ts', import.meta.url), 'utf8');
const javascript = ts.transpileModule(source, {
  compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.ES2022 },
}).outputText;

const catalog = await import('data:text/javascript;base64,' + Buffer.from(javascript).toString('base64'));

test('variableCatalog helpers', async t => {
  await t.test('variableMeta resolves remote > built-in catalog > fallback', () => {
    const builtin = catalog.variableMeta('2m_temperature');
    assert.equal(builtin.unit, '°C');
    assert.equal(builtin.chart, 'line');

    const remoteOverride = catalog.variableMeta('2m_temperature', {
      '2m_temperature': { label: 'Custom Temp', shortLabel: 'Temp', unit: 'K', chart: 'bar', group: 'temperature' },
    });
    assert.equal(remoteOverride.label, 'Custom Temp');
    assert.equal(remoteOverride.unit, 'K');

    const unknown = catalog.variableMeta('custom_metric');
    assert.deepEqual(unknown, { label: 'custom_metric', shortLabel: 'custom_metric', unit: '', chart: 'line', group: 'other' });
  });

  await t.test('uniqueVariables deduplicates and derives wind_speed/wind_direction when both u & v exist', () => {
    const withWind = catalog.uniqueVariables({
      variables: [{ variable: 'u10' }, { variable: 'v10' }, { variable: 'u10' }],
      metadata: { primary_variable: '2m_temperature' },
    });
    assert.deepEqual(withWind, ['u10', 'v10', '2m_temperature', 'wind_speed', 'wind_direction']);

    const onlyU = catalog.uniqueVariables({
      variables: [{ variable: '10m_u_component_of_wind' }],
    });
    assert.deepEqual(onlyU, ['10m_u_component_of_wind']);
  });

  await t.test('hasNumericData and isDataValue reject null, NaN, Infinity, and strings', () => {
    assert.equal(catalog.isDataValue(0), true);
    assert.equal(catalog.isDataValue(-12.5), true);
    assert.equal(catalog.isDataValue(NaN), false);
    assert.equal(catalog.isDataValue(Infinity), false);
    assert.equal(catalog.isDataValue('10'), false);
    assert.equal(catalog.isDataValue(null), false);

    assert.equal(catalog.hasNumericData(undefined), false);
    assert.equal(catalog.hasNumericData([{ value: null }, { value: NaN }]), false);
    assert.equal(catalog.hasNumericData([{ value: null }, { value: 25.4 }]), true);
  });

  await t.test('localTime and formatByFrequency format UTC timestamps into UTC+7', () => {
    assert.equal(catalog.localTime('2026-05-01T00:00:00Z'), '2026-05-01T07:00:00');
    assert.equal(catalog.localTime('not-a-date'), 'not-a-date');

    assert.equal(catalog.formatByFrequency(undefined, 'hourly'), '—');
    assert.equal(catalog.formatByFrequency('invalid', 'daily'), '—');
    assert.match(catalog.formatByFrequency('2026-05-01T00:00:00Z', 'hourly'), /01\/05\/2026/);
    assert.match(catalog.formatByFrequency('2026-05-01T00:00:00Z', 'hourly'), /07:00/);
    assert.equal(catalog.formatByFrequency('2026-05-01T00:00:00Z', 'daily'), '01/05/2026');
    assert.match(catalog.formatByFrequency('2026-05-01T00:00:00Z', 'monthly'), /05.*2026/);
  });

  await t.test('splitDirectionJumps inserts null on wrap-around > 180 deg without mutating input', () => {
    const input = [
      { t: 1, value: 350 },
      { t: 2, value: 10 },
      { t: 3, value: 45 },
      { t: 4, value: null },
      { t: 5, value: 300 },
    ];
    const result = catalog.splitDirectionJumps(input);
    assert.deepEqual(result.map(p => p.value), [350, null, 45, null, 300]);
    assert.equal(input[1].value, 10);
  });

  await t.test('buildAxisTicks thins labels cleanly for large hourly and daily series', () => {
    const startMs = Date.parse('2026-11-30T00:00:00+07:00');
    const hourly7Days = Array.from({ length: 168 }, (_, i) => ({
      time: new Date(startMs + i * 3600000).toISOString(),
    }));
    const ticks7d = catalog.buildAxisTicks(hourly7Days, 'hourly', 7);
    assert.ok(ticks7d.values.length >= 2 && ticks7d.values.length <= 7);
    assert.equal(ticks7d.values.length, ticks7d.text.length);
    assert.ok(ticks7d.text.every(label => /^\d{2}\/\d{2}$/.test(label)));

    const daily45Days = Array.from({ length: 45 }, (_, i) => ({
      time: new Date(startMs + i * 86400000).toISOString(),
    }));
    const ticksDaily = catalog.buildAxisTicks(daily45Days, 'daily', 7);
    assert.ok(ticksDaily.values.length >= 2 && ticksDaily.values.length <= 7);
  });

  await t.test('cleanPlaceName and formatCollectionTitle strip legacy prefix, coordinates, and UTC+7', () => {
    assert.equal(
      catalog.cleanPlaceName('Nhiệt độ — Thành phố Hồ Chí Minh, Việt Nam (10.8230, 106.6296) — 20/11/2026 đến 07/12/2026 (UTC+7)'),
      'Thành phố Hồ Chí Minh, Việt Nam',
    );
    assert.equal(
      catalog.cleanPlaceName('Thành phố Hồ Chí Minh, Việt Nam (10.8230, 106.6296)'),
      'Thành phố Hồ Chí Minh, Việt Nam',
    );
    const entry = {
      id: 'col-1',
      metadata: {
        place_name: 'Thành phố Hồ Chí Minh, Việt Nam (10.8230, 106.6296)',
        requested_start: '2026-11-20T00:00:00+07:00',
        requested_end: '2026-12-07T00:00:00+07:00',
      },
    };
    assert.equal(catalog.formatCollectionTitle(entry), 'Thành phố Hồ Chí Minh, Việt Nam');
    assert.equal(
      catalog.formatCollectionTitle(entry, { withDates: true }),
      'Thành phố Hồ Chí Minh, Việt Nam · 20/11 – 07/12/2026',
    );
  });

  await t.test('filterComparableCollections matches overlapping date ranges and computes exact overlap intervals', () => {
    const makeEntry = (id, startDay, endDay, extra = {}) => ({
      id,
      status: 'complete',
      metadata: {
        place_name: `Địa điểm ${id}`,
        primary_variable: '2m_temperature',
        requested_start: `2026-11-${String(startDay).padStart(2, '0')}T00:00:00+07:00`,
        requested_end: `2026-11-${String(endDay).padStart(2, '0')}T23:00:00+07:00`,
      },
      variables: [{ variable: '2m_temperature' }],
      grids: [{ latitude: 10.5, longitude: 106.5 }],
      ...extra,
    });

    const base = makeEntry('col-1', 4, 23);
    const col2 = makeEntry('col-2', 1, 18);
    const col3 = makeEntry('col-3', 8, 30);
    const col4 = makeEntry('col-4', 1, 30);
    const col5 = makeEntry('col-5', 9, 15);
    const col6Disjoint = makeEntry('col-6', 25, 30);
    const col7NoVar = makeEntry('col-7', 1, 30, {
      metadata: {
        place_name: 'Không có biến',
        primary_variable: 'total_precipitation',
        requested_start: '2026-11-01T00:00:00+07:00',
        requested_end: '2026-11-30T23:00:00+07:00',
      },
      variables: [{ variable: 'total_precipitation' }],
    });
    const col8Failed = makeEntry('col-8', 1, 30, { status: 'failed' });
    const col9NoGrid = makeEntry('col-9', 1, 30, { grids: [] });

    const all = [base, col2, col3, col4, col5, col6Disjoint, col7NoVar, col8Failed, col9NoGrid];
    const matches = catalog.filterComparableCollections(all, base, { variable: '2m_temperature' });

    assert.deepEqual(matches.map(m => m.entry.id), ['col-2', 'col-3', 'col-4', 'col-5']);
    assert.deepEqual(
      matches.map(m => catalog.formatShortDateRange(m.overlap.start, m.overlap.end)),
      ['04/11 – 18/11/2026', '08/11 – 23/11/2026', '04/11 – 23/11/2026', '09/11 – 15/11/2026'],
    );

    // Narrowed applied filter window on base (10/11 – 14/11) restricts overlap accordingly
    const narrowed = catalog.filterComparableCollections(all, base, {
      variable: '2m_temperature',
      filterStart: '2026-11-10T00:00',
      filterEnd: '2026-11-14T23:00',
    });
    assert.deepEqual(narrowed.map(m => m.entry.id), ['col-2', 'col-3', 'col-4', 'col-5']);
    assert.equal(
      catalog.formatShortDateRange(narrowed[0].overlap.start, narrowed[0].overlap.end),
      '10/11 – 14/11/2026',
    );
  });

  await t.test('intersectTimeRanges rejects intervals with no hourly observation', () => {
    const empty = catalog.intersectTimeRanges(
      { start: '2026-11-05T00:15:00+07:00', end: '2026-11-05T00:45:00+07:00' },
      { start: '2026-11-05T00:00:00+07:00', end: '2026-11-05T00:50:00+07:00' },
    );
    assert.equal(empty, null);

    const exactHour = catalog.intersectTimeRanges(
      { start: '2026-11-05T00:00:00+07:00', end: '2026-11-05T00:00:00+07:00' },
      { start: '2026-11-04T00:00:00+07:00', end: '2026-11-05T00:00:00+07:00' },
    );
    assert.deepEqual(exactHour, {
      start: '2026-11-05T00:00:00+07:00',
      end: '2026-11-05T00:00:00+07:00',
    });
  });
});
