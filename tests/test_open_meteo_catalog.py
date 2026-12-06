from datetime import datetime

import pytest

from backend.app.api.sources import open_meteo_variables
from backend.app.domain.open_meteo_variables import VARIABLES
from backend.app.domain.public_variables import public_variables
from backend.app.providers.open_meteo import FIELDS, OpenMeteoProvider
from backend.app.services.aggregation import resolve_aggregation


def test_catalog_is_source_driven_and_not_limited_to_six():
    catalog = open_meteo_variables()['variables']
    assert len(catalog) > 6
    assert {v['variable'] for v in catalog} == set(VARIABLES)
    assert len({v['upstream_field'] for v in catalog}) == len(catalog)
    assert all(v['label'] and v['unit'] for v in catalog)
    assert next(v for v in catalog if v['variable'] == '2m_temperature')['unit'] == '°C'


def test_public_catalog_keeps_new_variables_and_derives_wind():
    result = public_variables(['relative_humidity_2m', 'pressure_msl', 'wind_u', 'wind_v'])
    assert {'relative_humidity_2m', 'pressure_msl', 'wind_speed', 'wind_direction'} <= set(result)


def test_parser_accepts_all_catalog_fields_and_missing_optional_values():
    stamp = datetime(2026, 1, 1)
    payload = {'latitude': 16.0, 'longitude': 108.0,
               'hourly': {'time': [stamp.isoformat()]}, 'hourly_units': {}}
    for field, unit, _ in FIELDS.values():
        payload['hourly'][field] = [1.0]
        payload['hourly_units'][field] = unit
    _, series = OpenMeteoProvider._parse_payload(payload, stamp, stamp)
    assert all(series[name] for name in VARIABLES)
    assert series['2m_temperature'][0].value == pytest.approx(274.15)
    payload['hourly']['relative_humidity_2m'] = [None]
    _, series = OpenMeteoProvider._parse_payload(payload, stamp, stamp)
    assert series['relative_humidity_2m'] == []
    assert series['2m_temperature']


@pytest.mark.parametrize('variable,expected', [
    ('wind_direction', 'circular_mean'), ('wind_direction_80m', 'circular_mean'),
    ('showers', 'sum'), ('total_precipitation', 'sum'), ('pressure_msl', 'mean'),
])
def test_auto_aggregation_respects_variable_semantics(variable, expected):
    assert resolve_aggregation(variable, 'auto') == expected


def test_direction_does_not_allow_sum():
    with pytest.raises(ValueError):
        resolve_aggregation('wind_direction_80m', 'sum')
