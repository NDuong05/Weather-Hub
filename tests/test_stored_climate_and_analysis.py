from datetime import datetime, timezone
from types import SimpleNamespace
import pytest

from backend.app.domain.schemas import (
    AggregatedPoint,
    AggregationResponse,
    ClimatePoint,
    Location,
    TimeSeriesRequest,
    TimeSeriesResponse,
)
from backend.app.domain.wind import WIND_COMPONENTS
from backend.app.providers.errors import UnsupportedVariableError
from backend.app.services.climate_analysis_service import (
    ClimateAnalysisError,
    ClimateAnalysisService,
)
from backend.app.services.stored_climate_service import StoredClimateService


class FakeClimateService:
    def __init__(self, series_by_key: dict, aggregate_response: AggregationResponse | None = None):
        self.series_by_key = series_by_key
        self.aggregate_response = aggregate_response
        self.aggregate_calls = []

    def get_timeseries(self, request: TimeSeriesRequest) -> TimeSeriesResponse:
        key = (request.variable, request.start, request.end)
        if key in self.series_by_key:
            return self.series_by_key[key]
        return self.series_by_key[request.variable]

    def get_aggregate(self, request):
        self.aggregate_calls.append(request)
        return self.aggregate_response


class FakeStoredRepository:
    def __init__(self, data_by_var: dict[str, tuple[Location | None, list[ClimatePoint]]]):
        self.data_by_var = data_by_var

    def read_available(self, *, dataset, variable, location, unit, start, end):
        return self.data_by_var.get(variable, (None, []))


def _settings():
    return SimpleNamespace(
        era5_max_query_days=30,
        era5_dataset="reanalysis-era5-single-levels",
        era5_land_dataset="reanalysis-era5-land",
        open_meteo_dataset="open_meteo_gfs",
    )


def test_climate_analysis_statistics_trend_anomaly_and_compare():
    loc = Location(latitude=10.8, longitude=106.7)
    req_a = TimeSeriesRequest(
        variable="2m_temperature",
        location=loc,
        start=datetime(2026, 5, 1, 0, 0, tzinfo=timezone.utc),
        end=datetime(2026, 5, 1, 2, 0, tzinfo=timezone.utc),
    )
    req_b = TimeSeriesRequest(
        variable="2m_temperature",
        location=loc,
        start=datetime(2026, 4, 1, 0, 0, tzinfo=timezone.utc),
        end=datetime(2026, 4, 1, 2, 0, tzinfo=timezone.utc),
    )
    series_a = TimeSeriesResponse(
        variable="2m_temperature",
        unit="°C",
        location=loc,
        data=[
            ClimatePoint(time=datetime(2026, 5, 1, 0, 0, tzinfo=timezone.utc), value=20.0),
            ClimatePoint(time=datetime(2026, 5, 1, 1, 0, tzinfo=timezone.utc), value=22.0),
            ClimatePoint(time=datetime(2026, 5, 1, 2, 0, tzinfo=timezone.utc), value=24.0),
        ],
    )
    series_b = TimeSeriesResponse(
        variable="2m_temperature",
        unit="°C",
        location=loc,
        data=[
            ClimatePoint(time=datetime(2026, 4, 1, 0, 0, tzinfo=timezone.utc), value=18.0),
            ClimatePoint(time=datetime(2026, 4, 1, 1, 0, tzinfo=timezone.utc), value=20.0),
        ],
    )
    wind_dir_series = TimeSeriesResponse(
        variable="wind_direction",
        unit="°",
        location=loc,
        data=[
            ClimatePoint(time=datetime(2026, 5, 1, 0, 0, tzinfo=timezone.utc), value=350.0),
            ClimatePoint(time=datetime(2026, 5, 1, 1, 0, tzinfo=timezone.utc), value=10.0),
        ],
    )

    svc = ClimateAnalysisService(
        FakeClimateService(
            {
                ("2m_temperature", req_a.start, req_a.end): series_a,
                ("2m_temperature", req_b.start, req_b.end): series_b,
                "wind_direction": wind_dir_series,
            }
        )
    )

    stats = svc.statistics(req_a)
    assert stats.mean == 22.0
    assert stats.min == 20.0
    assert stats.max == 24.0
    assert stats.count == 3

    trend = svc.trend(req_a)
    assert trend.slope > 0
    assert trend.direction == "increasing"

    anomaly = svc.anomaly(req_a, req_b)
    assert anomaly.baseline_mean == 19.0
    assert [p.anomaly for p in anomaly.data] == [1.0, 3.0, 5.0]

    compared = svc.compare(req_a, req_b)
    assert compared.period_a.mean == 22.0
    assert compared.period_b.mean == 19.0
    assert compared.difference == 3.0

    # Circular statistics for wind_direction omit min/max; linear trend is rejected
    wind_req = req_a.model_copy(update={"variable": "wind_direction"})
    wind_stats = svc.statistics(wind_req)
    assert wind_stats.min is None and wind_stats.max is None
    assert wind_stats.mean == pytest.approx(0.0, abs=1e-4) or wind_stats.mean == pytest.approx(360.0, abs=1e-4)
    with pytest.raises(ClimateAnalysisError):
        svc.trend(wind_req)


def test_climate_analysis_heatmap_delegates_accumulated_variables():
    loc = Location(latitude=10.8, longitude=106.7)
    agg = AggregationResponse(
        variable="total_precipitation",
        unit="mm",
        location=loc,
        frequency="monthly",
        aggregation="sum",
        data=[
            AggregatedPoint(
                time=datetime(2026, 5, 1, 0, 0, tzinfo=timezone.utc),
                period_end=datetime(2026, 5, 31, 23, 0, tzinfo=timezone.utc),
                value=12.5,
                min=0.0,
                max=5.0,
                count=24,
                expected_count=24,
                coverage=1.0,
                partial_period=False,
                complete=True,
            )
        ],
    )
    fake = FakeClimateService({}, aggregate_response=agg)
    svc = ClimateAnalysisService(fake)
    req = TimeSeriesRequest(
        variable="total_precipitation",
        location=loc,
        start=datetime(2026, 5, 1, 0, 0, tzinfo=timezone.utc),
        end=datetime(2026, 5, 2, 0, 0, tzinfo=timezone.utc),
    )

    heatmap = svc.heatmap(req)
    assert len(fake.aggregate_calls) == 1
    assert heatmap.aggregation == "sum"
    assert len(heatmap.data) == 1
    assert heatmap.data[0].year == 2026 and heatmap.data[0].month == 5 and heatmap.data[0].value == 12.5


def test_stored_climate_service_complete_partial_missing_and_validation():
    loc = Location(latitude=10.75, longitude=106.75)
    t0 = datetime(2026, 5, 1, 0, 0)
    t1 = datetime(2026, 5, 1, 1, 0)
    t2 = datetime(2026, 5, 1, 2, 0)
    req = TimeSeriesRequest(
        variable="2m_temperature",
        location=loc,
        start=datetime(2026, 5, 1, 0, 0, tzinfo=timezone.utc),
        end=datetime(2026, 5, 1, 2, 0, tzinfo=timezone.utc),
    )

    # Complete series with Kelvin -> Celsius conversion
    repo_full = FakeStoredRepository(
        {"2m_temperature": (loc, [ClimatePoint(time=t0, value=300.15), ClimatePoint(time=t1, value=301.15), ClimatePoint(time=t2, value=302.15)])}
    )
    svc_full = StoredClimateService(repo_full, _settings())
    res_full = svc_full.timeseries("era5", req)
    assert res_full.status == "complete"
    assert res_full.complete is True
    assert res_full.unit == "°C"
    assert [p.value for p in res_full.data] == [27.0, 28.0, 29.0]

    # Partial series reports missing range and refuses linear trend over gaps
    repo_partial = FakeStoredRepository(
        {"2m_temperature": (loc, [ClimatePoint(time=t0, value=300.15), ClimatePoint(time=t2, value=302.15)])}
    )
    svc_partial = StoredClimateService(repo_partial, _settings())
    res_partial = svc_partial.timeseries("era5", req)
    assert res_partial.status == "partial"
    assert res_partial.complete is False
    assert len(res_partial.missing_ranges) == 1
    assert res_partial.missing_ranges[0].count == 1

    trend_payload = svc_partial.query("trend", "era5", req)
    assert trend_payload["slope"] is None
    assert "complete coverage" in trend_payload["message"]

    # Missing series returns empty statistics cleanly
    svc_missing = StoredClimateService(FakeStoredRepository({}), _settings())
    stats_payload = svc_missing.query("statistics", "era5", req)
    assert stats_payload["status"] == "missing"
    assert stats_payload["mean"] is None

    # Unsupported variable and unknown operation
    with pytest.raises(UnsupportedVariableError):
        svc_full.timeseries("era5", req.model_copy(update={"variable": "not_a_real_var"}))
    with pytest.raises(ValueError, match="Unsupported stored-data operation"):
        svc_full.query("bogus_op", "era5", req)


def test_stored_climate_service_derived_wind_and_grid_mismatch():
    grid_a = Location(latitude=10.75, longitude=106.75)
    grid_b = Location(latitude=11.0, longitude=106.75)
    t0 = datetime(2026, 5, 1, 0, 0)
    req = TimeSeriesRequest(
        variable="wind_speed",
        location=grid_a,
        start=datetime(2026, 5, 1, 0, 0, tzinfo=timezone.utc),
        end=datetime(2026, 5, 1, 0, 0, tzinfo=timezone.utc),
    )

    repo_ok = FakeStoredRepository(
        {
            WIND_COMPONENTS[0]: (grid_a, [ClimatePoint(time=t0, value=3.0)]),
            WIND_COMPONENTS[1]: (grid_a, [ClimatePoint(time=t0, value=4.0)]),
        }
    )
    res = StoredClimateService(repo_ok, _settings()).timeseries("era5", req)
    assert res.status == "complete"
    assert res.unit == "m/s"
    assert [p.value for p in res.data] == [5.0]

    repo_mismatch = FakeStoredRepository(
        {
            WIND_COMPONENTS[0]: (grid_a, [ClimatePoint(time=t0, value=3.0)]),
            WIND_COMPONENTS[1]: (grid_b, [ClimatePoint(time=t0, value=4.0)]),
        }
    )
    with pytest.raises(ValueError, match="different grid points"):
        StoredClimateService(repo_mismatch, _settings()).timeseries("era5", req)
