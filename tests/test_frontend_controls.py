from datetime import UTC, date, datetime

from frontend.components.controls import local_date_range
from frontend.dashboard import _download_payload

import pytest
from streamlit.testing.v1 import AppTest


def test_local_date_filter_covers_exactly_one_vietnam_day():
    start, end = local_date_range(date(2025, 2, 1), date(2025, 2, 1))
    assert start == "2025-02-01T00:00:00+07:00"
    assert end == "2025-02-01T23:00:00+07:00"
    assert datetime.fromisoformat(start).astimezone(UTC).isoformat() == "2025-01-31T17:00:00+00:00"


def test_download_job_covers_both_utc_dates_for_one_vietnam_day():
    start, end = local_date_range(date(2025, 2, 1), date(2025, 2, 1))
    payload = _download_payload({
        "variable": "temperature", "latitude": 10.8231, "longitude": 106.6297,
        "start": start, "end": end,
    })
    assert payload["start_date"] == "2025-01-31"
    assert payload["end_date"] == "2025-02-01"


@pytest.mark.parametrize('query,result', [('x', None), ('unknown', []), ('offline', None)])
def test_failed_location_search_clears_previous_selection(monkeypatch, query, result):
    from frontend import workflow

    monkeypatch.setattr(workflow, 'search_places', lambda _: result)
    app = AppTest.from_string('''
import streamlit as st
from frontend.workflow import location_search
location_search("collect")
st.write(st.session_state.get("collect_place"))
''')
    app.session_state['collect_places'] = [{'label': 'Old', 'latitude': 10., 'longitude': 20.}]
    app.session_state['collect_place'] = 'Old'
    app.run()
    app.text_input(key='collect_place_query').set_value(query)
    app.button(key='collect_find_place').click().run()
    assert not app.exception
    assert app.session_state['collect_places'] == []
    assert app.session_state.get('collect_place') is None
    assert not app.selectbox


def test_pinned_live_badge_survives_entering_and_exiting_chart(monkeypatch):
    from frontend import library
    from frontend.api_client import DashboardApiClient

    schedule = {
        'collection_id': 'pin-1', 'enabled': True, 'backed_off': False,
        'requested_interval_hours': 6, 'effective_interval_hours': 6,
        'last_refreshed_at': '2026-12-03T02:00:00+00:00',
    }
    entry = {
        'id': 'pin-1', 'status': 'complete',
        'created_at': '2026-12-02T00:00:00+00:00', 'finished_at': '2026-12-02T01:00:00+00:00',
        'grids': [{'latitude': 10.8, 'longitude': 106.7}],
        'variables': [{'variable': 'temperature', 'unit': '°C', 'role': 'requested'}],
        'artifacts': [],
        'summary': {'available_count': 24, 'expected_count': 24},
        'metadata': {
            'source': 'open_meteo', 'place_name': 'TP. Hồ Chí Minh',
            'primary_variable': 'temperature',
            'start_date': '2026-12-01', 'end_date': '2026-12-01',
            'requested_start': '2026-12-01T00:00:00+07:00',
            'requested_end': '2026-12-01T23:00:00+07:00',
        },
    }

    monkeypatch.setattr(DashboardApiClient, 'list_collection_live', lambda self: [dict(schedule)])
    monkeypatch.setattr(DashboardApiClient, 'get_collection_live', lambda self, cid: dict(schedule))
    monkeypatch.setattr(
        library, 'cached_read',
        lambda api, method, *args, **kwargs: (
            {'collections': [entry]} if method == 'list_collections'
            else entry if method == 'get_collection'
            else {'issues': [], 'total': 0}
        ),
    )

    def script():
        from frontend.api_client import DashboardApiClient
        from frontend.library import render_saved

        render_saved(lambda source: DashboardApiClient(base_url='http://fixture', source=source), charts=True)

    app = AppTest.from_function(script, default_timeout=15)
    app.run()
    assert not app.exception
    assert any('📌 Tự động · 6 giờ' in m.value for m in app.markdown)

    app.button(key='chart_draw_pin-1').click().run()
    assert not app.exception
    assert 'pin-1' in app.session_state['live_schedules_cache']

    app.button(key='chart_back_to_list').click().run()
    assert not app.exception
    assert any('📌 Tự động · 6 giờ' in m.value for m in app.markdown)
