from datetime import datetime, timezone
from types import SimpleNamespace
import pytest

from backend.app.domain.schemas import (
    AggregationRequest,
    ClimatePoint,
    Location,
    TimeSeriesRequest,
    TimeSeriesResponse,
)
from backend.app.domain.wind import WIND_COMPONENTS, derive_wind
from backend.app.providers.errors import ClimateDataError
from backend.app.services.climate_service import ClimateService
from backend.app.services.collection_service import CollectionService


class FakeProvider:
    def __init__(self, unit: str, values: list[tuple[datetime, float]]):
        self.unit = unit
        self.values = values
        self.calls: list[dict] = []

    def get_timeseries(self, *, variable, latitude, longitude, start, end):
        self.calls.append(
            {"variable": variable, "latitude": latitude, "longitude": longitude, "start": start, "end": end}
        )
        return TimeSeriesResponse(
            variable=variable,
            unit=self.unit,
            location=Location(latitude=latitude, longitude=longitude),
            data=[ClimatePoint(time=t, value=v) for t, v in self.values],
        )


def test_climate_service_converts_kelvin_to_celsius_and_vietnam_time():
    provider = FakeProvider(
        unit="K",
        values=[
            (datetime(2026, 5, 1, 0, 0), 300.15),
            (datetime(2026, 5, 1, 1, 0), 301.15),
        ],
    )
    service = ClimateService(provider=provider, max_query_days=30)
    req = TimeSeriesRequest(
        variable="2m_temperature",
        location=Location(latitude=10.8, longitude=106.7),
        start=datetime(2026, 5, 1, 0, 0, tzinfo=timezone.utc),
        end=datetime(2026, 5, 1, 2, 0, tzinfo=timezone.utc),
    )

    resp = service.get_timeseries(req)
    assert resp.unit == "°C"
    assert [p.value for p in resp.data] == [27.0, 28.0]
    assert resp.data[0].time.utcoffset().total_seconds() == 7 * 3600


def test_climate_service_rejects_query_exceeding_max_days():
    provider = FakeProvider(unit="mm", values=[])
    service = ClimateService(provider=provider, max_query_days=7)
    req = TimeSeriesRequest(
        variable="total_precipitation",
        location=Location(latitude=10.8, longitude=106.7),
        start=datetime(2026, 5, 1, 0, 0, tzinfo=timezone.utc),
        end=datetime(2026, 5, 10, 0, 0, tzinfo=timezone.utc),
    )

    with pytest.raises(ClimateDataError, match="limited to 7 days"):
        service.get_timeseries(req)
    assert provider.calls == []


def test_climate_service_shifts_accumulated_variable_window_for_aggregate():
    provider = FakeProvider(
        unit="mm",
        values=[
            (datetime(2026, 5, 1, 1, 0), 1.5),
            (datetime(2026, 5, 1, 2, 0), 2.5),
        ],
    )
    service = ClimateService(provider=provider, max_query_days=30)
    req = AggregationRequest(
        variable="total_precipitation",
        location=Location(latitude=10.8, longitude=106.7),
        start=datetime(2026, 5, 1, 0, 0, tzinfo=timezone.utc),
        end=datetime(2026, 5, 1, 2, 0, tzinfo=timezone.utc),
        frequency="daily",
        aggregation="auto",
    )

    agg = service.get_aggregate(req)
    assert len(provider.calls) == 1
    assert provider.calls[0]["start"] == datetime(2026, 5, 1, 1, 0)
    assert provider.calls[0]["end"] == datetime(2026, 5, 1, 3, 0)
    assert agg.aggregation == "sum"
    assert len(agg.data) == 1
    assert agg.data[0].value == pytest.approx(4.0)


def test_derive_wind_speed_direction_and_validation():
    loc = Location(latitude=10.8, longitude=106.7)
    t1 = datetime(2026, 5, 1, 0, 0)
    t2 = datetime(2026, 5, 1, 1, 0)
    u = TimeSeriesResponse(
        variable=WIND_COMPONENTS[0],
        unit="m/s",
        location=loc,
        data=[ClimatePoint(time=t1, value=3.0), ClimatePoint(time=t2, value=0.0)],
    )
    v = TimeSeriesResponse(
        variable=WIND_COMPONENTS[1],
        unit="m/s",
        location=loc,
        data=[ClimatePoint(time=t1, value=4.0), ClimatePoint(time=t2, value=0.0)],
    )

    speed = derive_wind("wind_speed", u, v)
    assert speed.unit == "m/s"
    assert [p.value for p in speed.data] == [5.0, 0.0]

    direction = derive_wind("wind_direction", u, v)
    assert direction.unit == "°"
    assert len(direction.data) == 1  # Calm wind point (0, 0) is omitted

    bad_unit = u.model_copy(update={"unit": "km/h"})
    with pytest.raises(ValueError, match="matching locations and units"):
        derive_wind("wind_speed", bad_unit, v)


def _make_collection_service(entry: dict | None):
    service = object.__new__(CollectionService)
    service.settings = SimpleNamespace(job_metadata_db_path=":memory:")
    service.repository = SimpleNamespace(get=lambda cid: entry if cid == "col-1" else None, _db_path=":memory:")
    return service


def test_collection_service_rejects_missing_and_out_of_bounds_queries():
    missing_service = _make_collection_service(None)
    with pytest.raises(LookupError, match="Collection not found"):
        missing_service.get("col-404")

    entry = {
        "status": "completed",
        "summary": {"quality": {"complete": True}},
        "variables": [{"variable": "2m_temperature"}],
        "grids": [{"latitude": 10.75, "longitude": 106.75}],
        "metadata": {
            "primary_variable": "2m_temperature",
            "requested_start": "2026-05-01T00:00:00+00:00",
            "requested_end": "2026-05-02T00:00:00+00:00",
            "requested_start_utc": "2026-05-01T00:00:00Z",
            "requested_end_utc": "2026-05-02T00:00:00Z",
            "dataset": "era5",
            "source": "era5",
            "place_name": "HCMC",
            "location": {"latitude": 10.75, "longitude": 106.75},
        },
    }
    service = _make_collection_service(entry)

    with pytest.raises(ValueError, match="not part of this collection"):
        service.query("col-1", variable="total_precipitation")

    with pytest.raises(ValueError, match="actual grid"):
        service.query("col-1", latitude=21.0, longitude=105.8)

    with pytest.raises(ValueError, match="within the original collection request"):
        service.query("col-1", start="2026-04-30T00:00:00+00:00", end="2026-05-02T00:00:00+00:00")
