import assert from 'node:assert/strict';
import test from 'node:test';
import { computeClimateInsights } from '../src/features/user/climateInsightsUtils.ts';

test('Climate insights computes extremes, spread, coverage, and Vietnamese highlights', () => {
  const result = computeClimateInsights([
    {
      variable: 'temperature_2m',
      label: 'Nhiệt độ 2m',
      unit: '°C',
      data: [
        { time: '2026-12-07T00:00:00Z', value: 24.5 },
        { time: '2026-12-07T07:00:00Z', value: 36.2 },
        { time: '2026-12-07T08:00:00Z', value: null },
        { time: '2026-12-07T12:00:00Z', value: 28.1 },
      ],
    },
    {
      variable: 'precipitation',
      label: 'Lượng mưa',
      unit: 'mm',
      data: [
        { time: '2026-12-07T00:00:00Z', value: 0 },
        { time: '2026-12-07T07:00:00Z', value: 12.4 },
        { time: '2026-12-07T08:00:00Z', value: 2.6 },
      ],
    },
  ]);

  assert.equal(result.variables.length, 2);
  const temp = result.variables[0];
  assert.equal(temp.max, 36.2);
  assert.equal(temp.min, 24.5);
  assert.equal(temp.coveragePct, 75);
  assert.ok(Math.abs(temp.spread - 11.7) < 0.001);

  const rain = result.variables[1];
  assert.equal(rain.sum, 15);
  assert.equal(rain.coveragePct, 100);

  assert.ok(result.highlights.some(h => h.includes('nắng nóng')));
  assert.ok(result.highlights.some(h => h.includes('mưa lớn')));
  assert.ok(result.highlights.some(h => h.includes('75.0%')));
});

test('Climate insights skips empty series cleanly', () => {
  const result = computeClimateInsights([
    { variable: 'temperature_2m', label: 'Nhiệt độ', unit: '°C', data: [{ time: '2026-12-07T00:00:00Z', value: null }] },
  ]);
  assert.deepEqual(result.variables, []);
  assert.deepEqual(result.highlights, []);
});
