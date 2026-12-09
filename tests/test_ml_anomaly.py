import numpy as np
import pandas as pd

from ml.train_anomaly import detect_series_anomalies


def _series(values, start='2026-01-01'):
    return pd.DataFrame({'time_vn': pd.date_range(start, periods=len(values), freq='h'), 'value': values})


def test_detect_temperature_spike_and_merge_adjacent_hours():
    n = 24 * 10
    hours = np.arange(n) % 24
    values = 22 + 6 * np.sin(2 * np.pi * hours / 24)
    values[24 * 5 + 10:24 * 5 + 12] += 8
    events = detect_series_anomalies(_series(values), '2m_temperature', max_anomalies=8)
    assert len(events) == 1
    assert events[0]['time_vn'] in pd.date_range('2026-01-06 10:00', periods=2, freq='h')


def test_detect_precipitation_ignores_zero_and_flags_heavy_rain():
    values = np.zeros(24 * 4)
    values[60] = 20.0
    events = detect_series_anomalies(_series(values), 'precipitation')
    assert len(events) == 1
    assert events[0]['reason_code'] == 'heavy_rain'
    assert all(event['value'] > 0 for event in events)


def test_detect_short_or_constant_series_returns_empty():
    assert detect_series_anomalies(_series(np.ones(23)), '2m_temperature') == []
    assert detect_series_anomalies(_series(np.full(48, 4.0)), '2m_temperature') == []


def test_output_schema_matches_era_chart_context_v1():
    values = np.full(24 * 4, 20.0)
    values[50] = 30.0
    events = detect_series_anomalies(_series(values), '2m_temperature')
    assert events
    required = {'time_utc', 'time_vn', 'plot_x', 'value', 'expected', 'delta', 'score', 'severity', 'reason_code', 'reason_vi'}
    assert set(events[0]) == required
    assert events[0]['severity'] in {'moderate', 'high', 'extreme'}
    assert isinstance(events[0]['score'], float)
    assert events[0]['plot_x'] == events[0]['time_vn'].strftime('%Y-%m-%d %H:%M')
