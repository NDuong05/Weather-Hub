"""Layer 1 anomaly and forecast evaluation report."""
from __future__ import annotations

import json
import time
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from ml.train_forecast import predict_24h_from_station_wide


ARTIFACT_DIR = Path('ml/artifacts')
DATA_PATH = Path('ml/data/hourly_clean.parquet')


def evaluate_layer1() -> dict:
    from ml.train_anomaly import detect_series_anomalies, evaluate_anomaly_detector

    anomaly_path = ARTIFACT_DIR / 'anomaly_models.joblib'
    forecast_path = ARTIFACT_DIR / 'forecast_24h.joblib'
    anomaly_bundle = joblib.load(anomaly_path)
    forecast_bundle = joblib.load(forecast_path)

    data = pd.read_parquet(DATA_PATH)
    data['time_vn'] = pd.to_datetime(data['time_vn'], errors='coerce')
    station = data['collection_id'].iloc[0]
    station_rows = data[data['collection_id'] == station]
    target = '2m_temperature' if '2m_temperature' in set(station_rows['variable']) else str(station_rows['variable'].iloc[0])
    series = (
        station_rows[station_rows['variable'] == target][['time_vn', 'value']]
        .sort_values('time_vn')
        .tail(720)
        .copy()
    )
    series['value'] = pd.to_numeric(series['value'], errors='coerce')
    station_wide = (
        station_rows.pivot_table(index='time_vn', columns='variable', values='value', aggfunc='last')
        .sort_index()
        .tail(720)
    )
    lat = float(station_rows['grid_latitude'].iloc[0]) if 'grid_latitude' in station_rows else 16.0
    lon = float(station_rows['grid_longitude'].iloc[0]) if 'grid_longitude' in station_rows else 106.0

    anomaly_metrics = evaluate_anomaly_detector(DATA_PATH, anomaly_bundle)
    anomaly_f1 = float(anomaly_metrics['f1'])

    forecast_metrics = forecast_bundle.get('metrics', {})
    temp_horizons = forecast_metrics.get('2m_temperature', {})
    temp_improvements = [
        float(v['improvement_vs_diurnal_pct'])
        for v in temp_horizons.values()
        if isinstance(v, dict) and v.get('improvement_vs_diurnal_pct') is not None
    ]
    temp_avg_improvement_pct = round(float(np.mean(temp_improvements)), 2) if temp_improvements else None
    temp_24h_entry = temp_horizons.get(24, temp_horizons.get('24', {}))
    temp_24h_improvement_pct = temp_24h_entry.get('improvement_vs_diurnal_pct')

    # Warmup once, then time 5 realistic 720-hour CPU inference calls
    detect_series_anomalies(series, target, anomaly_bundle)
    predict_24h_from_station_wide(station_wide, target, forecast_bundle, latitude=lat, longitude=lon)

    timings: list[float] = []
    for _ in range(5):
        start = time.perf_counter()
        detect_series_anomalies(series, target, anomaly_bundle)
        predict_24h_from_station_wide(station_wide, target, forecast_bundle, latitude=lat, longitude=lon)
        timings.append((time.perf_counter() - start) * 1000.0)
    cpu_latency_ms = round(float(np.mean(timings)), 2)

    checks = {
        'anomaly_f1': anomaly_f1 >= 0.80,
        'temp_multi_horizon_improvement_pct': temp_avg_improvement_pct is not None and temp_avg_improvement_pct >= 15.0,
        'cpu_latency_ms': cpu_latency_ms < 150.0,
    }
    report = {
        'anomaly': anomaly_metrics,
        'forecast_2m_temperature': temp_horizons,
        'forecast_wind_speed': forecast_metrics.get('wind_speed', {}),
        'forecast_total_precipitation': forecast_metrics.get('total_precipitation', {}),
        'summary': {
            'anomaly_f1': anomaly_f1,
            'temp_avg_improvement_vs_diurnal_pct': temp_avg_improvement_pct,
            'temp_24h_improvement_vs_diurnal_pct': temp_24h_improvement_pct,
            'cpu_latency_720h_ms': cpu_latency_ms,
            'anomaly_artifact_mb': round(anomaly_path.stat().st_size / (1024 * 1024), 2),
            'forecast_artifact_mb': round(forecast_path.stat().st_size / (1024 * 1024), 2),
        },
        'targets': {
            'anomaly_f1': 0.80,
            'temp_multi_horizon_improvement_pct': 15.0,
            'cpu_latency_ms': 150.0,
        },
        'checks': checks,
        'passed': all(checks.values()),
    }
    ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)
    (ARTIFACT_DIR / 'layer1_metrics.json').write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding='utf-8')
    print(json.dumps(report['summary'], indent=2, ensure_ascii=False))
    print('CHECKS:', json.dumps(checks), 'PASSED:', report['passed'])
    return report


if __name__ == '__main__':
    evaluate_layer1()
