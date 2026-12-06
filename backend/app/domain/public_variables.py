"""Six user-facing variables; wind components remain internal source data."""

VARIABLE_ALIASES = (
    ('temperature', '2m_temperature'),
    ('precipitation', 'total_precipitation'),
    ('dewpoint', '2m_dewpoint_temperature'),
    ('wind_speed',),
    ('wind_direction',),
    ('solar_radiation', 'surface_solar_radiation_downwards', 'ssrd'),
)
from backend.app.domain.open_meteo_variables import VARIABLES as OPEN_METEO_VARIABLES

PUBLIC_VARIABLES = frozenset(v for group in VARIABLE_ALIASES for v in group) | OPEN_METEO_VARIABLES.keys()


def public_variables(available):
    """Keep actual stored names, deduplicate aliases, derive wind only with both components."""
    available = set(available)
    if (available & {'wind_u', 'u10', '10m_u_component_of_wind'} and
            available & {'wind_v', 'v10', '10m_v_component_of_wind'}):
        available.update(('wind_speed', 'wind_direction'))
    result = [next(v for v in group if v in available)
              for group in VARIABLE_ALIASES if any(v in available for v in group)]
    return result + [name for name in OPEN_METEO_VARIABLES if name in available and
                     not any(name in group for group in VARIABLE_ALIASES)]
