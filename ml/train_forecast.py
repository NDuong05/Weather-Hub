"""Train and serve multi-horizon weather forecasts."""
from __future__ import annotations
import json
from datetime import datetime, timezone
from pathlib import Path
import joblib
import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.metrics import mean_absolute_error, root_mean_squared_error, r2_score
from ml.features import DEFAULT_EXOG_VARS, FORECAST_LAG_HOURS, build_forecast_features

FORECAST_TARGETS = ('2m_temperature', 'wind_speed', 'total_precipitation')
FORECAST_HORIZONS = (1, 3, 6, 12, 24)
QUANTILE_TARGETS = ('2m_temperature', 'wind_speed')
TRAIN_END = '2026-09-30 23:59:59'
VAL_END = '2026-10-31 23:59:59'
TEST_START = '2026-11-01 00:00:00'


def _pivot_station_wide(df_station: pd.DataFrame) -> pd.DataFrame:
    work = df_station.copy()
    work['time_vn'] = pd.to_datetime(work['time_vn'], errors='coerce')
    work = work.dropna(subset=['time_vn'])
    wide = work.pivot_table(index='time_vn', columns='variable', values='value', aggfunc='last').sort_index()
    if len(wide) > 1:
        wide = wide.reindex(pd.date_range(wide.index.min(), wide.index.max(), freq='h'))
        wide.index.name = 'time_vn'
    return wide.sort_index()


def _coordinate(df: pd.DataFrame, column: str) -> float:
    values = pd.to_numeric(df[column], errors='coerce').dropna() if column in df else pd.Series(dtype=float)
    return float(values.iloc[0]) if not values.empty else float('nan')


def _model(**overrides: object) -> lgb.LGBMRegressor:
    params = {'n_estimators': 300, 'learning_rate': 0.05, 'num_leaves': 31,
              'min_child_samples': 30, 'subsample': 0.8, 'subsample_freq': 1,
              'colsample_bytree': 0.8, 'random_state': 42, 'n_jobs': -1, 'verbose': -1}
    params.update(overrides)
    return lgb.LGBMRegressor(**params)


def _fit(model, x_train, y_train, x_val, y_val):
    if len(x_val):
        model.fit(x_train, y_train, eval_set=[(x_val, y_val)], callbacks=[lgb.early_stopping(25, verbose=False)])
    else:
        model.fit(x_train, y_train)
    return model


def train_forecast_models(parquet_path: str | Path = 'ml/data/hourly_clean.parquet', out_path: str | Path = 'ml/artifacts/forecast_24h.joblib') -> dict:
    df = pd.read_parquet(parquet_path)
    df['time_vn'] = pd.to_datetime(df['time_vn'], errors='coerce')
    feature_names_by_target, models, metrics = {}, {}, {}
    prepared: dict[str, list[tuple[pd.DataFrame, pd.Series]]] = {target: [] for target in FORECAST_TARGETS}
    for _, station_rows in df.groupby('collection_id', sort=False):
        wide = _pivot_station_wide(station_rows)
        if wide.empty:
            continue
        lat, lon = _coordinate(station_rows, 'grid_latitude'), _coordinate(station_rows, 'grid_longitude')
        for target in FORECAST_TARGETS:
            if target not in wide:
                continue
            features, names = build_forecast_features(wide, target_col=target)
            features = features.copy()
            features['station_lat'], features['station_lon'] = lat, lon
            features['time_vn'] = features.index
            raw = pd.to_numeric(wide[target], errors='coerce').reindex(features.index)
            features['_raw_target'] = raw
            features['_diurnal'] = raw.shift(24 - 1)
            feature_names_by_target.setdefault(target, names + ['station_lat', 'station_lon'])
            prepared[target].append((features, raw))
    for target in FORECAST_TARGETS:
        if not prepared[target]:
            continue
        names = feature_names_by_target[target]
        models[target], metrics[target] = {}, {}
        for h in FORECAST_HORIZONS:
            rows = []
            for frame, raw in prepared[target]:
                row = frame.set_index('time_vn')[names].copy()
                row['y'], row['_diurnal'] = raw.shift(-h).to_numpy(), raw.shift(24 - h).to_numpy()
                rows.append(row)
            all_rows = pd.concat(rows).sort_index().dropna(subset=['y', 'target_lag_24h'])
            times = pd.to_datetime(all_rows.index)
            train = all_rows[times <= pd.Timestamp(TRAIN_END)]
            val = all_rows[(times > pd.Timestamp(TRAIN_END)) & (times <= pd.Timestamp(VAL_END))]
            test = all_rows[times >= pd.Timestamp(TEST_START)]
            if train.empty:
                continue
            x_train, y_train, x_val, y_val = train[names], train['y'], val[names], val['y']
            model = _fit(_model(), x_train, y_train, x_val, y_val)
            entry = {'model': model}
            if target in QUANTILE_TARGETS:
                entry['p10'] = _fit(_model(objective='quantile', alpha=0.1, n_estimators=200), x_train, y_train, x_val, y_val)
                entry['p90'] = _fit(_model(objective='quantile', alpha=0.9, n_estimators=200), x_train, y_train, x_val, y_val)
            models[target][h] = entry
            if test.empty:
                continue
            x_test, y_test = test[names], test['y']
            pred = np.asarray(model.predict(x_test), dtype=float)
            if target == 'total_precipitation':
                pred = np.maximum(pred, 0.0)
            mae = mean_absolute_error(y_test, pred)
            diurnal = x_test['target_now'].to_numpy() if h == 24 else test['_diurnal'].to_numpy()
            diurnal_mae = mean_absolute_error(y_test, diurnal)
            metrics[target][h] = {'mae': float(mae), 'rmse': float(root_mean_squared_error(y_test, pred)), 'r2': float(r2_score(y_test, pred)), 'persistence_mae': float(mean_absolute_error(y_test, x_test['target_now'])), 'diurnal_naive_mae': float(diurnal_mae), 'improvement_vs_diurnal_pct': round(100.0 * (diurnal_mae - mae) / max(diurnal_mae, 1e-6), 2)}

    bundle = {'version': '1.0', 'targets': list(FORECAST_TARGETS), 'horizons': list(FORECAST_HORIZONS), 'split': {'train_end': TRAIN_END, 'val_end': VAL_END, 'test_start': TEST_START}, 'trained_at': datetime.now(timezone.utc).isoformat(), 'feature_names': feature_names_by_target, 'models': models, 'metrics': metrics}
    output = Path(out_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(bundle, output, compress=3)
    return bundle


def predict_24h_from_station_wide(df_station_wide: pd.DataFrame, target_col: str, bundle: dict | None, *, latitude: float = 16.0, longitude: float = 106.0) -> dict:
    unavailable = {'available': False, 'horizons': [], 'next_24h_min': None, 'next_24h_max': None}
    if bundle is None or target_col not in bundle.get('models', {}) or len(df_station_wide) < 25:
        return unavailable
    try:
        features, _ = build_forecast_features(df_station_wide, target_col=target_col)
        names = bundle['feature_names'][target_col]
        features = features.copy()
        features['station_lat'], features['station_lon'] = latitude, longitude
        row = features.reindex(columns=names).astype(float).iloc[[-1]]
        t_last = pd.to_datetime(features.index[-1])
        results, values = [], []
        for h in bundle['horizons']:
            entry = bundle['models'][target_col].get(h, bundle['models'][target_col].get(str(h)))
            if not entry:
                continue
            pred = float(entry['model'].predict(row)[0])
            p10 = float(entry['p10'].predict(row)[0]) if 'p10' in entry else pred
            p90 = float(entry['p90'].predict(row)[0]) if 'p90' in entry else pred
            if target_col == 'total_precipitation':
                pred, p10, p90 = max(0.0, pred), max(0.0, p10), max(0.0, p90)
            p10, p90 = min(p10, pred), max(p90, pred)
            values.append(pred)
            results.append({'horizon_hours': h, 'prediction': round(pred, 2), 'p10': round(p10, 2), 'p90': round(p90, 2), 'time_vn': (t_last + pd.Timedelta(hours=h)).strftime('%H:%M %d/%m/%Y')})
        if not results:
            return unavailable
        peak = max(results, key=lambda item: item['prediction'])
        return {'available': True, 'horizons': results, 'next_24h_min': round(min(values), 2), 'next_24h_max': round(max(values), 2), 'peak_time_vn': peak['time_vn']}
    except (KeyError, ValueError, TypeError, IndexError):
        return unavailable


if __name__ == '__main__':
    result = train_forecast_models()
    print(json.dumps(result['metrics'], indent=2, default=str))
