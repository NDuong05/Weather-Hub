"""Units, variable grouping, and derived weather observations."""

from __future__ import annotations

import re
from typing import Any

import numpy as np
import pandas as pd


VARIABLE_GROUPS: dict[str, set[str]] = {
    'temperature': {
        '2m_temperature', 'temperature_2m', 'temperature',
        '2m_dewpoint_temperature', 'dewpoint_2m', 'dewpoint',
    },
    'precipitation': {
        'total_precipitation', 'precipitation', 'rain', 'showers',
    },
    'wind': {
        'wind_speed', 'wind_speed_10m', 'wind_speed_80m', 'wind_gusts_10m',
    },
    'general': {
        'relative_humidity_2m', 'pressure_msl', 'surface_pressure',
        'surface_solar_radiation_downwards', 'cloud_cover', 'cloud_cover_low',
        'cloud_cover_mid', 'cloud_cover_high', 'visibility', 'snow_depth',
        'wind_direction', 'wind_direction_80m',
    },
}

_COORDINATE_SUFFIX = re.compile(
    r"\s*\(\s*[+-]?(?:\d+(?:\.\d*)?|\.\d+)\s*,\s*"
    r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)\s*\)\s*$"
)


def normalize_unit_value(variable: str, unit: str, value: float) -> tuple[float, str]:
    clean_unit = (unit or '').strip()
    numeric_value = float(value)
    if clean_unit.upper() == 'K':
        return round(numeric_value - 273.15, 6), '°C'
    if clean_unit == 'Pa' and 'pressure' in variable:
        return round(numeric_value / 100.0, 6), 'hPa'
    if clean_unit == 'm' and variable in {
        'precipitation', 'total_precipitation', 'rain', 'tp',
    }:
        return round(numeric_value * 1000.0, 6), 'mm'
    return numeric_value, clean_unit


def variable_group(variable: str) -> str:
    for group, variables in VARIABLE_GROUPS.items():
        if variable in variables:
            return group
    return 'general'


def clean_place_name(place_name: str | None, fallback: str = '') -> str:
    if place_name is None:
        return fallback
    value = _COORDINATE_SUFFIX.sub('', str(place_name))
    cleaned = ' '.join(value.strip().split())
    return cleaned or fallback


def derive_wind_speed_df(df: pd.DataFrame) -> pd.DataFrame:
    """Append wind speed observations calculated from horizontal components."""
    if df.empty or not {'collection_id', 'time_utc', 'variable', 'value'} <= set(df.columns):
        return df.copy()

    result = df.copy()
    key = ['collection_id', 'time_utc']
    additions: list[pd.DataFrame] = []
    for collection_id, collection in result.groupby('collection_id', sort=False, dropna=False):
        variables = set(collection['variable'].dropna().astype(str))
        if 'wind_speed' in variables:
            continue
        pairs = (
            ('10m_u_component_of_wind', '10m_v_component_of_wind'),
            ('u_component_of_wind_10m', 'v_component_of_wind_10m'),
            ('u10', 'v10'),
        )
        pair = next((candidate for candidate in pairs if set(candidate) <= variables), None)
        if pair is None:
            continue
        u = collection.loc[collection['variable'].eq(pair[0]), key + ['value']].copy()
        v = collection.loc[collection['variable'].eq(pair[1]), key + ['value']].copy()
        u = u.rename(columns={'value': '_u'}).drop_duplicates(key, keep='last')
        v = v.rename(columns={'value': '_v'}).drop_duplicates(key, keep='last')
        merged = u.merge(v, on=key, how='inner')
        if merged.empty:
            continue
        merged['value'] = np.hypot(
            pd.to_numeric(merged.pop('_u'), errors='coerce'),
            pd.to_numeric(merged.pop('_v'), errors='coerce'),
        )
        merged = merged[np.isfinite(merged['value'])]
        if merged.empty:
            continue
        template = collection.loc[
            collection['variable'].eq(pair[0]),
        ].drop_duplicates(key, keep='last').set_index(key)
        derived = merged.set_index(key).join(
            template.drop(columns=['variable', 'unit', 'value'], errors='ignore'),
            how='left',
        ).reset_index()
        derived['variable'] = 'wind_speed'
        derived['unit'] = 'm/s'
        derived = derived.reindex(columns=result.columns)
        additions.append(derived)

    if additions:
        result = pd.concat([result, *additions], ignore_index=True)
    return result
