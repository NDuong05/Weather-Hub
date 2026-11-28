from datetime import date, time

import pytest
from streamlit.testing.v1 import AppTest

from frontend.api_client import DashboardApiClient
from frontend import dashboard


def test_collection_payload_is_a_point_for_land_and_an_area_for_era5():
    params = {"variable": "temperature", "latitude": 10.8231, "longitude": 106.6297,
              "start": "2025-01-01T00:00:00+07:00", "end": "2025-01-01T23:00:00+07:00"}
    land = dashboard._collection_payload(params, "land")
    era5 = dashboard._collection_payload(params, "era5")
    assert "area" not in land and land["location"] == {"latitude": 10.8231, "longitude": 106.6297}
    assert "location" not in era5 and "area" in era5
    assert land["source"] == "land" and era5["source"] == "era5"
    assert land["start_date"] == "2024-12-31"  # Cover the preceding UTC date.


def test_frontend_cached_results_include_source_and_query_mode(monkeypatch):
    calls = []

    class Client:
        def __init__(self, **kwargs):
            self.kwargs = kwargs

        def get_timeseries(self, params):
            calls.append(self.kwargs)
            return {"source": self.kwargs["source"], "stored_only": self.kwargs["stored_only"]}

    monkeypatch.setattr(dashboard, "DashboardApiClient", Client)
    dashboard._cached_get.clear()
    try:
        for source, stored_only in [("land", True), ("era5", True), ("land", True), ("land", False)]:
            r = dashboard._cached_get("http://example.test", 3, "timeseries", (("variable", "temperature"),),
                                      source=source, stored_only=stored_only)
            assert r == {"source": source, "stored_only": stored_only}
        assert len(calls) == 3
    finally:
        dashboard._cached_get.clear()


def test_build_client_uses_database_only_by_default(monkeypatch):
    monkeypatch.setattr(dashboard.st, "session_state", {"stored_source": "era5"})
    client = dashboard.build_client()
    assert isinstance(client, DashboardApiClient) and client.stored_only and client.source == "era5"


@pytest.mark.parametrize('prefix', ['stored', 'chart'])
def test_disjoint_collection_filters_default_to_latest_interval(prefix):
    app = AppTest.from_string(f"""
from frontend.library import render_filters

entry = {{
    'metadata': {{
        'primary_variable': '2m_temperature',
        'requested_start': '2025-10-01T00:00:00+07:00',
        'requested_end': '2026-11-26T23:00:00+07:00',
        'collected_intervals': [
            ['2025-09-30T17:00:00', '2025-10-02T16:00:00'],
            ['2026-11-24T22:00:00', '2026-11-26T16:00:00'],
        ],
    }},
    'variables': [{{'variable': '2m_temperature'}}],
    'grids': [{{'latitude': 21.0, 'longitude': 105.75}}],
}}
render_filters(entry, 'merged', charts={prefix == 'chart'})
""").run()

    assert not app.exception
    start = app.date_input(key=f'{prefix}_range_start_merged')
    assert start.value == date(2026, 11, 25)
    assert start.min == date(2025, 10, 1)
    assert app.date_input(key=f'{prefix}_range_end_merged').value == date(2026, 11, 26)
    assert app.time_input(key=f'{prefix}_hour_start_merged').value == time(5)
    assert app.time_input(key=f'{prefix}_hour_end_merged').value == time(23)
