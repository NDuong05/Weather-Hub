from __future__ import annotations

import numpy as np
import pandas as pd
import pandas.testing as pdt

from ml.data_loader import normalize_observations_df
from ml.features import (
    ANOMALY_FEATURE_COLS,
    FORECAST_LAG_HOURS,
    build_anomaly_features,
    build_forecast_features,
)
from ml.units import (
    clean_place_name,
    derive_wind_speed_df,
    normalize_unit_value,
    variable_group,
)


def test_normalize_unit_value_kelvin_pa_m_and_passthrough() -> None:
    assert normalize_unit_value("temperature", "K", 302.55) == (29.4, "°C")
    assert normalize_unit_value("surface_pressure", "Pa", 101250.0) == (1012.5, "hPa")
    assert normalize_unit_value("precipitation", "m", 0.0042) == (4.2, "mm")
    assert normalize_unit_value("relative_humidity", "%", 72.0) == (72.0, "%")


def test_variable_group_and_clean_place_name() -> None:
    assert variable_group("temperature_2m") == "temperature"
    assert variable_group("total_precipitation") == "precipitation"
    assert variable_group("wind_speed") == "wind"
    assert variable_group("relative_humidity") == "general"
    assert clean_place_name("Hanoi (21.028, 105.854)") == "Hanoi"
    assert clean_place_name("Hanoi (21.028, 105.854) ") == "Hanoi"
    assert clean_place_name(None, fallback="Unknown") == "Unknown"
    assert clean_place_name("", fallback="Unknown") == "Unknown"


def test_normalize_observations_df_derives_wind_and_converts_utc7() -> None:
    observations = pd.DataFrame(
        [
            {"collection_id": "c1", "place_name": "Hanoi (21.028, 105.854)", "grid_latitude": 21.028, "grid_longitude": 105.854, "time_utc": "2024-01-01T00:00:00Z", "variable": "u10", "unit": "m/s", "value": 3.0},
            {"collection_id": "c1", "place_name": "Hanoi (21.028, 105.854)", "grid_latitude": 21.028, "grid_longitude": 105.854, "time_utc": "2024-01-01T00:00:00Z", "variable": "v10", "unit": "m/s", "value": 4.0},
            {"collection_id": "c1", "place_name": "Hanoi (21.028, 105.854)", "grid_latitude": 21.028, "grid_longitude": 105.854, "time_utc": "2024-01-01T00:00:00Z", "variable": "wind_speed", "unit": "m/s", "value": 5.0},
            {"collection_id": "c1", "place_name": "Hanoi (21.028, 105.854)", "grid_latitude": 21.028, "grid_longitude": 105.854, "time_utc": "2024-01-01T00:00:00Z", "variable": "temperature_2m", "unit": "K", "value": 302.55},
        ]
    )
    normalized = normalize_observations_df(observations)
    wind = normalized.loc[normalized["variable"] == "wind_speed"]
    assert len(wind) == 1
    assert wind.iloc[0]["value"] == 5.0
    assert wind.iloc[0]["unit"] == "m/s"
    assert pd.Timestamp(normalized["time_vn"].iloc[0]) == pd.Timestamp("2024-01-01 07:00:00")
    temperature = normalized.loc[normalized["variable"] == "temperature_2m"].iloc[0]
    assert temperature["value"] == 29.4
    assert temperature["unit"] == "°C"
    uv = observations[observations["variable"].isin(["u10", "v10"])].copy()
    derived = derive_wind_speed_df(uv)
    derived_wind = derived.loc[derived["variable"] == "wind_speed"]
    assert len(derived_wind) == 1
    assert derived_wind.iloc[0]["value"] == 5.0
    assert derived_wind.iloc[0]["unit"] == "m/s"

def test_build_anomaly_features_detects_spike_and_handles_constant_series() -> None:
    index = pd.date_range("2024-01-01", periods=24 * 10, freq="h", tz="UTC")
    values = 20.0 + 5.0 * np.sin(2.0 * np.pi * np.arange(len(index)) / 24.0)
    spike_position = 24 * 5 + 6
    values[spike_position] += 9.0
    series = pd.DataFrame({"time_utc": index, "value": values})
    features = build_anomaly_features(series, variable="temperature")
    assert list(ANOMALY_FEATURE_COLS) == ["diurnal_residual", "diurnal_robust_z", "delta_1h", "delta_3h", "zscore_24h"]
    assert all(column in features.columns for column in ANOMALY_FEATURE_COLS)
    assert features.iloc[spike_position]["diurnal_robust_z"] > 4.0
    afternoon_peak = 24 * 4 + 6
    assert abs(features.iloc[afternoon_peak]["diurnal_robust_z"]) < 1.0
    constant = pd.DataFrame({"time_utc": index, "value": np.full(len(index), 7.0)})
    constant_features = build_anomaly_features(constant)
    anomaly_values = constant_features[ANOMALY_FEATURE_COLS].to_numpy(dtype=float)
    assert np.isfinite(anomaly_values).all()
    assert np.all(anomaly_values == 0.0)


def test_build_forecast_features_strictly_causal_no_future_leakage() -> None:
    periods = 200
    index = pd.date_range("2024-01-01", periods=periods, freq="h", tz="UTC")
    base = pd.DataFrame({
        "time_utc": index,
        "target": np.arange(periods, dtype=float),
        "temperature": 10.0 + np.sin(np.arange(periods) / 8.0),
        "precipitation": np.arange(periods, dtype=float) % 5.0,
    })
    original_features, original_columns = build_forecast_features(base, target_col="target")
    assert isinstance(original_columns, list)
    assert FORECAST_LAG_HOURS == (1, 2, 3, 6, 12, 24, 48, 168)
    mutated = base.copy()
    future = mutated.index > 180
    for column in ["target", "temperature", "precipitation"]:
        mutated.loc[future, column] += 999.0
    mutated_features, mutated_columns = build_forecast_features(mutated, target_col="target")
    assert original_columns == mutated_columns
    pdt.assert_frame_equal(
        original_features.iloc[:181].reset_index(drop=True),
        mutated_features.iloc[:181].reset_index(drop=True),
        check_dtype=True,
    )

