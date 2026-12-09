"""Causal anomaly and forecast feature construction."""

from __future__ import annotations

import numpy as np
import pandas as pd

from .units import variable_group


ANOMALY_FEATURE_COLS = [
    'diurnal_residual', 'diurnal_robust_z', 'delta_1h', 'delta_3h', 'zscore_24h',
]
FORECAST_LAG_HOURS = (1, 2, 3, 6, 12, 24, 48, 168)
DEFAULT_EXOG_VARS = (
    '2m_temperature', '2m_dewpoint_temperature', 'relative_humidity_2m',
    'pressure_msl', 'cloud_cover', 'surface_solar_radiation_downwards',
    'wind_speed', 'total_precipitation',
)


def _finite_float(series: pd.Series) -> pd.Series:
    return pd.to_numeric(series, errors='coerce').replace([np.inf, -np.inf], np.nan).fillna(0.0).astype('float64')


def build_anomaly_features(df_series: pd.DataFrame, variable: str = 'general') -> pd.DataFrame:
    out = df_series.copy()
    if 'time_vn' not in out.columns and 'time_utc' in out.columns:
        ts_utc = pd.to_datetime(out['time_utc'], utc=True, errors='coerce')
        out['time_vn'] = (ts_utc + pd.Timedelta(hours=7)).dt.tz_localize(None)
    else:
        out['time_vn'] = pd.to_datetime(out['time_vn'], errors='coerce')
    out = out.sort_values('time_vn', kind='mergesort')
    values = pd.to_numeric(out['value'], errors='coerce').astype('float64')
    hour = out['time_vn'].dt.hour
    day_of_year = out['time_vn'].dt.day_of_year
    angle = 2.0 * np.pi * hour / 24.0
    doy_angle = 2.0 * np.pi * day_of_year / 365.25
    out['hour_vn'] = hour
    out['hour_sin'] = np.sin(angle)
    out['hour_cos'] = np.cos(angle)
    out['doy_sin'] = np.sin(doy_angle)
    out['doy_cos'] = np.cos(doy_angle)

    diurnal_median = values.groupby(hour, dropna=False).transform('median')
    diurnal_mad = (values - diurnal_median).abs().groupby(hour, dropna=False).transform('median')
    residual = values - diurnal_median
    eps = 0.1 if variable_group(variable) == 'precipitation' else 0.25
    out['diurnal_median'] = diurnal_median
    out['diurnal_mad'] = diurnal_mad
    out['diurnal_residual'] = residual
    out['diurnal_robust_z'] = (0.6745 * residual / np.maximum(diurnal_mad, eps)).clip(-20.0, 20.0)
    out['delta_1h'] = values.diff(1).fillna(0.0)
    out['delta_3h'] = values.diff(3).fillna(0.0)
    out['delta_24h'] = values.diff(24).fillna(0.0)

    past = values.shift(1)
    roll_6 = past.rolling(6, min_periods=1)
    roll_24 = past.rolling(24, min_periods=1)
    out['roll_mean_6h'] = roll_6.mean()
    out['roll_mean_24h'] = roll_24.mean()
    roll_std = roll_24.std(ddof=0)
    out['roll_std_24h'] = np.maximum(roll_std, eps)
    out['roll_max_24h'] = roll_24.max()
    out['zscore_24h'] = ((values - out['roll_mean_24h']) / np.maximum(roll_std, eps)).clip(-20.0, 20.0)
    for column in ANOMALY_FEATURE_COLS:
        out[column] = _finite_float(out[column])
    return out


def build_forecast_features(
    df_station_wide: pd.DataFrame,
    target_col: str,
    exog_cols: tuple[str, ...] = DEFAULT_EXOG_VARS,
    lag_hours: tuple[int, ...] = FORECAST_LAG_HOURS,
) -> tuple[pd.DataFrame, list[str]]:
    work = df_station_wide.copy()
    if 'time_vn' in work.columns:
        index = pd.to_datetime(work.pop('time_vn'), errors='coerce')
        work.index = index
    else:
        work.index = pd.to_datetime(work.index, errors='coerce')
    work = work.sort_index(kind='mergesort')
    features = pd.DataFrame(index=work.index)
    hour = work.index.hour
    doy_angle = 2.0 * np.pi * work.index.day_of_year / 365.25
    hour_angle = 2.0 * np.pi * hour / 24.0
    features['hour_sin'] = np.sin(hour_angle)
    features['hour_cos'] = np.cos(hour_angle)
    features['doy_sin'] = np.sin(doy_angle)
    features['doy_cos'] = np.cos(doy_angle)

    target = pd.to_numeric(work[target_col], errors='coerce')
    features['target_now'] = target
    for hours in lag_hours:
        features[f'target_lag_{hours}h'] = target.shift(hours)
    features['target_delta_1h'] = target.diff(1).fillna(0.0)
    features['target_delta_3h'] = target.diff(3).fillna(0.0)
    features['target_delta_24h'] = target.diff(24).fillna(0.0)
    rolling = target.rolling(24, min_periods=1)
    features['target_roll_mean_6h'] = target.rolling(6, min_periods=1).mean()
    features['target_roll_mean_24h'] = rolling.mean()
    features['target_roll_std_24h'] = rolling.std(ddof=0)
    features['target_roll_min_24h'] = rolling.min()
    features['target_roll_max_24h'] = rolling.max()
    for column in exog_cols:
        if column in work.columns and column != target_col:
            exog = pd.to_numeric(work[column], errors='coerce')
            features[f'exog_{column}'] = exog
            features[f'exog_{column}_delta_3h'] = exog.diff(3).fillna(0.0)
    return features, list(features.columns)
