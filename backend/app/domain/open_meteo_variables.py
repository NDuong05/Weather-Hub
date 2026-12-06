"""Historical Forecast GFS hourly fields and their canonical stored representation.

The GFS API documentation lists model availability separately from the generic
Historical Forecast field list. Keep this conservative where that matrix is
ambiguous; old stored keys are retained for compatibility.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Variable:
    field: str
    upstream_unit: str
    unit: str
    label: str
    scale: float = 1.0
    offset: float = 0.0


VARIABLES = {
    "2m_temperature": Variable("temperature_2m", "°C", "K", "Nhiệt độ ở độ cao 2 m", offset=273.15),
    "total_precipitation": Variable("precipitation", "mm", "mm", "Lượng mưa"),
    "2m_dewpoint_temperature": Variable("dew_point_2m", "°C", "K", "Điểm sương ở độ cao 2 m", offset=273.15),
    "surface_solar_radiation_downwards": Variable("shortwave_radiation", "W/m²", "MJ/m²", "Bức xạ sóng ngắn", scale=.0036),
    "wind_speed": Variable("wind_speed_10m", "m/s", "m/s", "Tốc độ gió ở độ cao 10 m"),
    "wind_direction": Variable("wind_direction_10m", "°", "°", "Hướng gió ở độ cao 10 m"),
    "relative_humidity_2m": Variable("relative_humidity_2m", "%", "%", "Độ ẩm tương đối ở độ cao 2 m"),
    "pressure_msl": Variable("pressure_msl", "hPa", "hPa", "Áp suất mực nước biển"),
    "cloud_cover": Variable("cloud_cover", "%", "%", "Độ che phủ mây"),
    "cloud_cover_low": Variable("cloud_cover_low", "%", "%", "Mây tầng thấp"),
    "cloud_cover_mid": Variable("cloud_cover_mid", "%", "%", "Mây tầng trung"),
    "cloud_cover_high": Variable("cloud_cover_high", "%", "%", "Mây tầng cao"),
    "showers": Variable("showers", "mm", "mm", "Mưa rào"),
    "snow_depth": Variable("snow_depth", "m", "m", "Độ sâu tuyết"),
    "visibility": Variable("visibility", "m", "m", "Tầm nhìn"),
    "wind_speed_80m": Variable("wind_speed_80m", "m/s", "m/s", "Tốc độ gió ở độ cao 80 m"),
    "wind_direction_80m": Variable("wind_direction_80m", "°", "°", "Hướng gió ở độ cao 80 m"),
    "wind_gusts_10m": Variable("wind_gusts_10m", "m/s", "m/s", "Gió giật ở độ cao 10 m"),
}
