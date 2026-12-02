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
