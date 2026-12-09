"""Train and run grouped weather anomaly detectors."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import StandardScaler

from ml.units import variable_group
from ml.features import ANOMALY_FEATURE_COLS, build_anomaly_features

CONTAMINATION_BY_GROUP = {'temperature': 0.015, 'precipitation': 0.02, 'wind': 0.02, 'general': 0.015}
TRAIN_CUTOFF = '2026-10-31 23:59:59'
_GROUPS = ('temperature', 'precipitation', 'wind', 'general')


def _score_to_unit(raw: np.ndarray, model: dict) -> np.ndarray:
    low = float(model.get('score_p95', 0.0))
    high = float(model.get('score_p995', low + 1.0))
    if high <= low + 1e-12:
        return (raw >= high).astype(float)
    return np.clip((raw - low) / (high - low), 0.0, 1.0)


def train_anomaly_models(parquet_path: str | Path = 'ml/data/hourly_clean.parquet', out_path: str | Path = 'ml/artifacts/anomaly_models.joblib') -> dict:
    source = pd.read_parquet(parquet_path).copy()
    source['time_vn'] = pd.to_datetime(source['time_vn'], errors='coerce')
    source = source[source['time_vn'] <= pd.Timestamp(TRAIN_CUTOFF)]
    grouped: dict[str, list[pd.DataFrame]] = {group: [] for group in _GROUPS}
    for (_, var), sub in source.groupby(['collection_id', 'variable'], dropna=False):
        features = build_anomaly_features(sub[['time_vn', 'value']], variable=str(var))
        grouped[variable_group(str(var))].append(features)
    models: dict[str, dict] = {}
    for group in _GROUPS:
        if not grouped[group]:
            continue
        data = pd.concat(grouped[group], ignore_index=True).replace([np.inf, -np.inf], np.nan).dropna(subset=ANOMALY_FEATURE_COLS)
        if group == 'precipitation':
            positive = data[pd.to_numeric(data['value'], errors='coerce') > 0]
            if len(positive) >= 24:
                data = positive
        if len(data) < 2:
            continue
        scaler = StandardScaler()
        X = scaler.fit_transform(data[ANOMALY_FEATURE_COLS].to_numpy(dtype=np.float64))
        forest = IsolationForest(n_estimators=150, contamination=CONTAMINATION_BY_GROUP[group], random_state=42, n_jobs=-1)
        forest.fit(X)
        raw = -forest.score_samples(X)
        models[group] = {'scaler': scaler, 'iforest': forest,
                         'score_p95': float(np.percentile(raw, 95)),
                         'score_p985': float(np.percentile(raw, 98.5)),
                         'score_p995': float(np.percentile(raw, 99.5))}
    bundle = {'version': '1.0', 'feature_cols': list(ANOMALY_FEATURE_COLS), 'train_cutoff': TRAIN_CUTOFF,
              'trained_at': datetime.now(timezone.utc).isoformat(), 'models': models}
    destination = Path(out_path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(bundle, destination, compress=3)
    return bundle


def _as_time_vn(df: pd.DataFrame) -> pd.Series:
    if 'time_vn' in df.columns:
        return pd.to_datetime(df['time_vn'], errors='coerce')
    times = pd.to_datetime(df['time_utc'], utc=True, errors='coerce')
    return (times + pd.Timedelta(hours=7)).dt.tz_localize(None)


def detect_series_anomalies(df_series: pd.DataFrame, variable: str, bundle: dict | None = None, *, max_anomalies: int = 8, merge_window_hours: int = 3) -> list[dict]:
    work = df_series.copy()
    work['time_vn'] = _as_time_vn(work)
    work['value'] = pd.to_numeric(work['value'], errors='coerce')
    work = work.dropna(subset=['time_vn', 'value']).sort_values('time_vn').reset_index(drop=True)
    if len(work) < 24 or float(work['value'].std(ddof=0)) < 1e-6:
        return []
    feat = build_anomaly_features(work[['time_vn', 'value']], variable=variable).reset_index(drop=True)
    z_abs = np.abs(feat['diurnal_robust_z'].to_numpy(dtype=float))
    jump_abs = np.abs(feat['zscore_24h'].to_numpy(dtype=float))
    jump_norm = np.clip((jump_abs - 2.5) / 3.5, 0.0, 1.0)
    jump_norm[:24] = 0.0
    statistical = np.maximum(np.clip((z_abs - 2.5) / 3.5, 0.0, 1.0), jump_norm)
    group = variable_group(variable)
    model = (bundle or {}).get('models', {}).get(group) if bundle else None
    if model is not None:
        X = model['scaler'].transform(feat[ANOMALY_FEATURE_COLS].to_numpy(dtype=np.float64))
        raw = -model['iforest'].score_samples(X)
        scores = 0.55 * _score_to_unit(raw, model) + 0.45 * statistical
    else:
        scores = statistical
    values = work['value'].to_numpy(float)
    if group == 'precipitation':
        flagged = (values >= 5.0) & ((scores >= 0.65) | (values >= 15.0))
    else:
        flagged = (scores >= 0.65) & ((z_abs >= 2.8) | (jump_abs >= 3.0))
    candidates = [i for i, yes in enumerate(flagged) if yes]
    clusters: list[list[int]] = []
    for index in candidates:
        if clusters and work.loc[index, 'time_vn'] - work.loc[clusters[-1][-1], 'time_vn'] <= pd.Timedelta(hours=merge_window_hours):
            clusters[-1].append(index)
        else:
            clusters.append([index])
    peaks = sorted((max(cluster, key=lambda i: scores[i]) for cluster in clusters), key=lambda i: scores[i], reverse=True)[:max(0, max_anomalies)]

    result = []
    for i in peaks:
        row = feat.iloc[i]; timestamp = work.loc[i, 'time_vn']; value = float(values[i]); residual = float(row['diurnal_residual']); delta_1h = float(row['delta_1h']); score = float(np.clip(scores[i], 0.0, 1.0))
        severity = 'extreme' if score >= 0.90 else ('high' if score >= 0.78 else 'moderate')
        if group == 'precipitation': reason_code, reason_vi = 'heavy_rain', f'Mưa lớn đột biến ({value:.1f} mm/h)'
        elif group == 'wind': reason_code, reason_vi = 'strong_wind', f'Gió mạnh bất thường ({value:.1f} m/s, cao hơn mức giờ này +{residual:.1f})'
        elif abs(delta_1h) >= 3.5 and delta_1h > 0: reason_code, reason_vi = 'sudden_jump', f'Tăng đột ngột +{delta_1h:.1f} chỉ trong 1 giờ'
        elif abs(delta_1h) >= 3.5: reason_code, reason_vi = 'sudden_drop', f'Giảm đột ngột {delta_1h:.1f} chỉ trong 1 giờ'
        elif residual > 0: reason_code, reason_vi = 'diurnal_high', f'Cao hơn rõ rệt mức trung bình khung giờ {timestamp.hour:02d}:00 (+{residual:.1f})'
        else: reason_code, reason_vi = 'diurnal_low', f'Thấp hơn rõ rệt mức trung bình khung giờ {timestamp.hour:02d}:00 ({residual:.1f})'
        result.append({'time_utc': timestamp - pd.Timedelta(hours=7), 'time_vn': timestamp, 'plot_x': timestamp.strftime('%Y-%m-%d %H:%M'), 'value': value, 'expected': float(row['diurnal_median']), 'delta': residual, 'score': round(score, 3), 'severity': severity, 'reason_code': reason_code, 'reason_vi': reason_vi})
    return sorted(result, key=lambda item: item['score'], reverse=True)


def evaluate_anomaly_detector(parquet_path: str | Path, bundle: dict) -> dict:
    source = pd.read_parquet(parquet_path).copy()
    source['time_vn'] = pd.to_datetime(source['time_vn'], errors='coerce')
    source = source[source['time_vn'] >= pd.Timestamp('2026-11-01')]
    rng = np.random.default_rng(42)
    injected_count = 0
    detected = 0
    false_positives = 0
    for (_, variable), series in source.groupby(['collection_id', 'variable'], dropna=False):
        var_name = str(variable)
        group = variable_group(var_name)
        if group not in {'temperature', 'wind', 'precipitation'} or len(series) < 24:
            continue
        clean_series = series[['time_vn', 'value']].sort_values('time_vn').reset_index(drop=True).copy()
        baseline_hits = {
            pd.Timestamp(item['time_vn'])
            for item in detect_series_anomalies(clean_series, var_name, bundle, max_anomalies=30)
        }
        mutated = clean_series.copy()
        count = min(3, max(1, len(mutated) // 72))
        candidate_idx = [
            idx for idx in range(12, len(mutated) - 2)
            if not any(abs(mutated.loc[idx, 'time_vn'] - bt) <= pd.Timedelta(hours=4) for bt in baseline_hits)
        ]
        if len(candidate_idx) < count:
            continue
        chosen = sorted(int(i) for i in rng.choice(candidate_idx, size=count, replace=False))
        # Ensure injected points are separated by > 4 hours so they don't merge into one cluster
        spaced: list[int] = []
        for idx in chosen:
            if not spaced or idx - spaced[-1] >= 6:
                spaced.append(idx)
        local_injected: list[pd.Timestamp] = []
        for idx in spaced:
            delta = (
                float(rng.choice([rng.uniform(6.5, 9.5), -rng.uniform(6.5, 9.5)]))
                if group == 'temperature'
                else (float(rng.uniform(8.0, 12.0)) if group == 'wind' else float(rng.uniform(25.0, 40.0)))
            )
            mutated.loc[idx, 'value'] += delta
            local_injected.append(pd.Timestamp(mutated.loc[idx, 'time_vn']))

        hits = detect_series_anomalies(mutated, var_name, bundle, max_anomalies=30)
        new_hit_times = [
            pd.Timestamp(item['time_vn'])
            for item in hits
            if not any(abs(pd.Timestamp(item['time_vn']) - bt) <= pd.Timedelta(hours=1) for bt in baseline_hits)
        ]
        matched_hits: set[int] = set()
        for ts in local_injected:
            for hi, ht in enumerate(new_hit_times):
                if hi not in matched_hits and abs(ht - ts) <= pd.Timedelta(hours=1):
                    matched_hits.add(hi)
                    detected += 1
                    break
        false_positives += len(new_hit_times) - len(matched_hits)
        injected_count += len(local_injected)

    precision = detected / (detected + false_positives) if (detected + false_positives) else 0.0
    recall = detected / injected_count if injected_count else 0.0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0
    return {
        'precision': round(precision, 4),
        'recall': round(recall, 4),
        'f1': round(f1, 4),
        'injected_count': injected_count,
        'detected_true_positives': detected,
        'false_positives': false_positives,
    }


if __name__ == '__main__':
    bundle = train_anomaly_models(); print(__import__('json').dumps(evaluate_anomaly_detector('ml/data/hourly_clean.parquet', bundle), default=str))
