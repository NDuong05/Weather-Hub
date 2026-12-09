"""Load, normalize, and export hourly weather observations."""

from __future__ import annotations

import argparse
import io
import json
import os
import subprocess
from pathlib import Path

import numpy as np
import pandas as pd
import psycopg

from ml.units import clean_place_name, derive_wind_speed_df


_STANDARD_COLUMNS = [
    'collection_id', 'place_name', 'grid_latitude', 'grid_longitude',
    'time_utc', 'variable', 'unit', 'value', 'time_vn',
]


def normalize_observations_df(df: pd.DataFrame) -> pd.DataFrame:
    """Normalize raw observations into the model's canonical hourly format."""
    if df.empty:
        return pd.DataFrame(columns=_STANDARD_COLUMNS)

    result = df.copy()
    result['place_name'] = result['place_name'].map(clean_place_name)
    result['variable'] = result['variable'].astype('string')
    units = result['unit'].fillna('').astype(str).str.strip()
    values = pd.to_numeric(result['value'], errors='coerce').astype('float64')

    kelvin = units.str.upper().eq('K')
    pressure = units.eq('Pa') & result['variable'].str.contains('pressure', na=False)
    precipitation = units.eq('m') & result['variable'].isin({
        'precipitation', 'total_precipitation', 'rain', 'tp',
    })
    values = values.where(~kelvin, (values - 273.15).round(6))
    values = values.where(~pressure, (values / 100.0).round(6))
    values = values.where(~precipitation, (values * 1000.0).round(6))
    result['value'] = values
    result['unit'] = units
    result.loc[kelvin, 'unit'] = '°C'
    result.loc[pressure, 'unit'] = 'hPa'
    result.loc[precipitation, 'unit'] = 'mm'

    result['time_utc'] = pd.to_datetime(
        result['time_utc'], utc=True, format='mixed', errors='coerce'
    )
    result['time_vn'] = (
        result['time_utc'] + pd.Timedelta(hours=7)
    ).dt.tz_localize(None).astype('datetime64[ns]')
    result = result[np.isfinite(result['value'])]
    result = result.drop_duplicates(
        subset=['collection_id', 'variable', 'time_utc'], keep='last'
    )
    result = derive_wind_speed_df(result)
    return result.sort_values(
        ['collection_id', 'variable', 'time_utc'], kind='stable'
    ).reset_index(drop=True)


def export_hourly_parquet(
    *,
    via_docker: bool = False,
    db_name: str = 'weatherhub_sqlite_20261202',
    db_user: str = 'weatherhub',
    database_url: str | None = None,
    user_id: int | None = 2,
    all_users: bool = False,
    min_rows: int = 50000,
    out_path: str | Path = 'ml/data/hourly_clean.parquet',
) -> dict:
    """Export eligible observations from PostgreSQL as a normalized Parquet file."""
    user_filter = '' if all_users or user_id in (None, 0) else f'\n      AND o.user_id = {int(user_id)}'
    sql = f"""
WITH eligible_collections AS (
    SELECT o.collection_id, o.user_id
    FROM weatherhub.collection_observations o
    JOIN weatherhub.collections c
      ON c.user_id = o.user_id AND c.id = o.collection_id
    WHERE c.status IN ('complete', 'completed'){user_filter}
    GROUP BY o.collection_id, o.user_id
    HAVING COUNT(*) >= {int(min_rows)}
)
SELECT o.collection_id,
       COALESCE(c.metadata::jsonb->>'place_name', o.collection_id) AS place_name,
       o.grid_latitude, o.grid_longitude, o.time_utc, o.variable, o.unit, o.value
FROM weatherhub.collection_observations o
JOIN weatherhub.collections c
  ON c.user_id = o.user_id AND c.id = o.collection_id
JOIN eligible_collections e
  ON e.collection_id = o.collection_id AND e.user_id = o.user_id
WHERE c.status IN ('complete', 'completed'){user_filter}
""".strip()

    if via_docker:
        completed = subprocess.run(
            [
                'docker', 'compose', 'exec', '-T', 'postgres', 'psql', '-U',
                db_user, '-d', db_name, '-c',
                f'COPY ({sql}) TO STDOUT WITH CSV HEADER',
            ], capture_output=True, check=True,
        )
        observations = pd.read_csv(io.StringIO(
            completed.stdout.decode('utf-8', errors='replace')
        ))
    else:
        with psycopg.connect(database_url or os.environ['DATABASE_URL']) as connection:
            observations = pd.read_sql_query(sql, connection)

    normalized = normalize_observations_df(observations)
    destination = Path(out_path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    normalized.to_parquet(destination, index=False)

    summary = {
        'rows': int(len(normalized)),
        'collections': int(normalized['collection_id'].nunique()),
        'stations': int(normalized[['grid_latitude', 'grid_longitude']].drop_duplicates().shape[0]),
        'variables': sorted(normalized['variable'].dropna().astype(str).unique().tolist()),
        'variables_count': int(normalized['variable'].nunique()),
        'min_time_vn': normalized['time_vn'].min().isoformat() if not normalized.empty else None,
        'max_time_vn': normalized['time_vn'].max().isoformat() if not normalized.empty else None,
        'out_path': str(destination),
    }
    return summary


def load_clean_parquet(
    path: str | Path = 'ml/data/hourly_clean.parquet',
) -> pd.DataFrame:
    """Load a previously exported normalized observation file."""
    return pd.read_parquet(path)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--via-docker', action='store_true')
    parser.add_argument('--db-name', default='weatherhub_sqlite_20261202')
    parser.add_argument('--db-user', default='weatherhub')
    parser.add_argument('--database-url')
    parser.add_argument('--user-id', type=int, default=2)
    parser.add_argument('--all-users', action='store_true')
    parser.add_argument('--min-rows', type=int, default=50000)
    parser.add_argument('--out', default='ml/data/hourly_clean.parquet')
    args = parser.parse_args()
    options = vars(args)
    options['out_path'] = options.pop('out')
    print(json.dumps(
        export_hourly_parquet(**options), ensure_ascii=False, indent=2
    ))

