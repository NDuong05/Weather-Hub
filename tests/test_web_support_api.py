"""HTTP contracts tested with dependencies overridden, without DB or internet."""
import io
import json
from unittest.mock import Mock
from urllib.error import URLError

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.api import web_support
from backend.app.api.auth_dependencies import require_current_user
from backend.app.api.collections import service


@pytest.fixture
def client():
    app = FastAPI()
    app.include_router(web_support.router)
    app.dependency_overrides[require_current_user] = lambda: {'id': 123}
    app.dependency_overrides[service] = lambda: Mock()
    with TestClient(app, raise_server_exceptions=False) as value:
        yield value


def mock_geocoding(monkeypatch, payload):
    response = io.BytesIO(json.dumps(payload).encode())
    fetch = Mock(return_value=response)
    monkeypatch.setattr(web_support.urllib.request, 'urlopen', fetch)
    return fetch


def test_vietnamese_search_encodes_query_and_formats_coordinates(client, monkeypatch):
    fetch = mock_geocoding(monkeypatch, {'results': [
        {'name': 'Đà Nẵng', 'admin1': 'Đà Nẵng', 'country': 'Việt Nam',
         'latitude': 16.06778, 'longitude': 108.22083},
    ]})
    response = client.get('/api/v1/places', params={'query': '  đà nẵng  '})
    assert response.status_code == 200
    place = response.json()['places'][0]
    assert place['label'] == 'Đà Nẵng, Việt Nam (16.0678, 108.2208)'
    assert place['latitude'] == 16.06778
    assert 'name=%C4%91%C3%A0+n%E1%BA%B5ng' in fetch.call_args.args[0]
    assert fetch.call_args.kwargs['timeout'] == 8


@pytest.mark.parametrize('query', ['x', '  ', 'x' * 101])
def test_invalid_search_never_calls_upstream(client, monkeypatch, query):
    fetch = mock_geocoding(monkeypatch, {})
    assert client.get('/api/v1/places', params={'query': query}).status_code == 422
    fetch.assert_not_called()


def test_search_network_error_becomes_502(client, monkeypatch):
    monkeypatch.setattr(web_support.urllib.request, 'urlopen', Mock(side_effect=URLError('offline')))
    assert client.get('/api/v1/places?query=Hanoi').status_code == 502


@pytest.mark.parametrize('payload', [[], {'error': True}, {'results': 'invalid'}])
def test_malformed_upstream_does_not_crash(client, monkeypatch, payload):
    mock_geocoding(monkeypatch, payload)
    assert client.get('/api/v1/places?query=Hanoi').status_code == 502


def test_bad_coordinates_are_skipped(client, monkeypatch):
    mock_geocoding(monkeypatch, {'results': [None, {}, {'latitude': 'bad', 'longitude': 1},
                                              {'latitude': 91, 'longitude': 1},
                                              {'latitude': 10 ** 400, 'longitude': 1}]})
    assert client.get('/api/v1/places?query=Hanoi').json() == {'places': []}


def test_excel_accepts_more_than_six_variables_and_deduplicates(client, monkeypatch):
    fake = Mock()
    fake.query.return_value = {'data': []}
    client.app.dependency_overrides[service] = lambda: fake
    build = Mock(return_value=b'PK-test-workbook')
    monkeypatch.setattr(web_support, 'build_collection_excel', build)
    variables = [f'variable_{i}' for i in range(8)]
    response = client.get('/api/v1/collections/example/export.xlsx',
                          params=[('variables', v) for v in variables + variables[:1]])
    assert response.status_code == 200
    assert 'spreadsheetml' in response.headers['content-type']
    assert fake.query.call_count == 8
    assert [call.args[2] for call in fake.query.call_args_list] == variables


@pytest.mark.parametrize('failure,status', [(LookupError('missing'), 404), (ValueError('invalid'), 422)])
def test_excel_domain_errors_have_http_status(client, failure, status):
    fake = Mock()
    fake.query.side_effect = failure
    client.app.dependency_overrides[service] = lambda: fake
    assert client.get('/api/v1/collections/example/export.xlsx').status_code == status
