import json
from copy import deepcopy

import pytest
from streamlit.testing.v1 import AppTest

from frontend import library
from frontend.api_client import DashboardApiError


VARIABLES = ['2m_temperature', '2m_dewpoint_temperature']
PARAMS = dict(variable=VARIABLES[0], latitude=21., longitude=105., frequency='hourly',
              aggregation='auto', start='2026-01-01T10:00:00+07:00', end='2026-01-03T18:00:00+07:00')
ENTRY = dict(id='fixture', metadata=dict(source='mock', primary_variable=VARIABLES[0],
             place_name='Fixture', requested_start=PARAMS['start'], requested_end=PARAMS['end']),
             summary={}, variables=[dict(variable=v) for v in VARIABLES],
             grids=[dict(latitude=21., longitude=105.)])


def payload(variable):
    return dict(variable=variable, unit='°C', collection_id='fixture', place_name='Fixture',
                source='mock', dataset='mock', requested_start=PARAMS['start'], requested_end=PARAMS['end'],
                grid_location=ENTRY['grids'][0], complete=True, available_count=1, expected_count=1,
                missing_ranges=[], data=[dict(time=PARAMS['start'], value=25.)])


def test_saved_view_accepts_old_links_and_validates_variable_list():
    old = ['fixture', 'Chuỗi thời gian', PARAMS, 'timeseries']
    assert library.decode_saved_view(json.dumps(old)) == tuple(old)
    assert library.saved_variables(old) == VARIABLES[:1]
    assert library.decode_saved_view(json.dumps(old + [VARIABLES])) == tuple(old)
    for invalid in [[], 'temperature', [None], [VARIABLES[1]], VARIABLES * 60]:
        with pytest.raises(ValueError):
            library.decode_saved_view(json.dumps(old + [invalid]))


@pytest.mark.parametrize('charts', [False, True])
def test_secondary_query_errors_are_recorded(monkeypatch, charts):
    def read(api, method, cid, operation, params):
        if params['variable'] == VARIABLES[1]:
            raise DashboardApiError('Temporary failure', status_code=503)
        return payload(params['variable'])
    monkeypatch.setattr(library, 'cached_read', read)
    result = library.read_selected_payloads(None, 'fixture', 'Chuỗi thời gian', PARAMS,
                                            'timeseries', ENTRY, VARIABLES, charts=charts)
    prefix = 'chart' if charts else 'multi'
    assert len(result[prefix+'_payloads']) == 1
    assert result[prefix+'_payload_errors'] == [(VARIABLES[1], 'Temporary failure')]
    assert result[prefix+'_payloads'][0] is not result


@pytest.fixture
def saved_app(monkeypatch):
    calls = []
    def read(api, method, *args, **kwargs):
        if method == 'get_collection':
            return deepcopy(ENTRY)
        assert method == 'query_collection'
        calls.append(deepcopy(args[-1]))
        return payload(args[-1]['variable'])
    monkeypatch.setattr(library, 'cached_read', read)
    monkeypatch.setattr(library, 'render_collection_quality', lambda *a, **kw: None)
    def script(charts):
        from frontend.library import render_saved
        render_saved(lambda source: None, charts=charts)
    def make(charts=False):
        prefix = 'chart' if charts else 'stored'
        app = AppTest.from_function(script, args=(charts,), default_timeout=15)
        app.session_state[prefix+'_details_visible'] = True
        app.query_params[prefix+'_applied'] = json.dumps(
            ['fixture', 'Chuỗi thời gian', PARAMS, 'timeseries', VARIABLES])
        return app
    return make, calls


@pytest.mark.parametrize('charts', [False, True])
def test_reload_restores_all_selected_variables(saved_app, charts):
    make, calls = saved_app
    app = make(charts).run()
    assert not app.exception
    prefix = 'chart' if charts else 'stored'
    assert app.multiselect(key=prefix+'_variables_fixture').value == VARIABLES
    result = app.session_state[prefix+'_result'][2]
    assert [p['variable'] for p in result[('chart' if charts else 'multi')+'_payloads']] == VARIABLES
    assert [params['variable'] for params in calls] == VARIABLES
    if not charts:
        assert len(app.dataframe[0].value.columns) == 3


def test_partial_table_displays_export_warning(saved_app, monkeypatch):
    make, calls = saved_app
    read = library.cached_read
    def failing_read(api, method, *args, **kwargs):
        if method == 'query_collection' and args[-1]['variable'] == VARIABLES[1]:
            raise DashboardApiError('Temporary failure', status_code=503)
        return read(api, method, *args, **kwargs)
    monkeypatch.setattr(library, 'cached_read', failing_read)
    app = make().run()
    assert not app.exception
    assert any('Bảng và file tải xuống chỉ chứa các biến tải thành công' in w.value for w in app.warning)
    assert len(app.dataframe[0].value.columns) == 2
    assert library.saved_variables(json.loads(app.query_params['stored_applied'])) == VARIABLES


def test_draw_waits_and_stored_view_loads_all_six_variables(saved_app, monkeypatch):
    make, calls = saved_app
    variables = [*VARIABLES, 'total_precipitation', 'wind_speed', 'wind_direction',
                 'surface_solar_radiation_downwards']
    monkeypatch.setitem(ENTRY, 'variables', [dict(variable=v) for v in variables])

    def make_fresh(charts):
        app = make(charts=charts)
        app.query_params.clear()
        prefix = 'chart' if charts else 'stored'
        app.session_state[prefix+'_collection'] = 'fixture'
        return app

    draft = make_fresh(charts=True)
    draft.session_state['chart_filters_fixture'] = True
    draft.session_state['chart_defer_query'] = 'fixture'
    draft.run()
    assert not draft.exception
    assert calls == []
    assert draft.button(key='chart_selected_submit')

    view = make_fresh(charts=False)
    view.session_state['stored_open_requested'] = 'fixture'
    view.run()
    assert not view.exception
    assert {params['variable'] for params in calls} == set(variables)
    assert len(view.session_state['stored_result'][2]['multi_payloads']) == 6
    assert library.saved_variables(json.loads(view.query_params['stored_applied'])) == view.session_state['stored_variables_fixture']


def test_reload_accepts_wind_derived_from_stored_components(saved_app, monkeypatch):
    make, calls = saved_app
    monkeypatch.setitem(ENTRY, 'variables', [dict(variable=v) for v in ['wind_u', 'wind_v']])
    app = make()
    params = dict(PARAMS, variable='wind_speed')
    app.query_params['stored_applied'] = json.dumps(
        ['fixture', 'Chuỗi thời gian', params, 'timeseries', ['wind_speed']])
    app.run()
    assert not app.exception
    assert app.multiselect(key='stored_variables_fixture').value == ['wind_speed']
    assert calls[0]['variable'] == 'wind_speed'


def test_boundary_interval_is_rejected_before_api_query(saved_app):
    make, calls = saved_app
    app = make().run()
    calls.clear()
    from datetime import date, time
    app.date_input(key='stored_range_end_fixture').set_value(date(2026, 1, 1))
    app.time_input(key='stored_hour_start_fixture').set_value(time(0))
    app.time_input(key='stored_hour_end_fixture').set_value(time(1))
    app.button(key='stored_selected_submit').click().run()
    assert not app.exception
    assert not calls
    assert any('01/01/2026 10:00' in warning.value for warning in app.warning)
    assert app.session_state['stored_result'][2]['variable'] == VARIABLES[0]


def test_data_to_chart_link_preserves_variables(monkeypatch):
    monkeypatch.setattr(library.st, 'session_state', {})
    monkeypatch.setattr(library.st, 'query_params', {})
    library.open_chart_from_data('fixture', [payload(v) for v in VARIABLES], 0)
    saved = json.loads(library.st.query_params['chart_applied'])
    assert library.saved_variables(saved) == VARIABLES
