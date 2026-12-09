"""Offline authentication, authorization and request-context regressions."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from backend.app.api import auth, auth_dependencies, collections
from backend.app.core.config import get_settings
from backend.app.core.user_context import current_user_id
from backend.app.services.auth_service import AuthService, InvalidSessionError
from backend.app.services.dependencies import get_auth_service


@pytest.fixture
def auth_client(monkeypatch):
    service = Mock()
    def authenticate(token):
        if token == 'bad':
            raise InvalidSessionError()
        return {'id': {'alice': 101, 'bob': 202}[token], 'is_admin': False}
    service.authenticate.side_effect = authenticate
    monkeypatch.setattr(auth_dependencies, 'get_auth_service', lambda: service)
    app = FastAPI()
    app.dependency_overrides[get_settings] = lambda: SimpleNamespace(auth_enabled=True)
    app.dependency_overrides[get_auth_service] = lambda: service
    app.include_router(auth.router)
    @app.get('/api/v1/jobs/{job_id}', dependencies=[Depends(auth_dependencies.require_current_user)])
    def job(job_id: str):
        return {'tenant': current_user_id.get()}
    @app.get('/ordinary', dependencies=[Depends(auth_dependencies.require_current_user)])
    def ordinary():
        return {'tenant': current_user_id.get()}
    with TestClient(app) as client:
        yield client, service


def test_missing_and_invalid_bearer_rejected(auth_client):
    client, service = auth_client
    for headers in ({}, {'Authorization': 'Bearer bad'}):
        response = client.get('/ordinary', headers=headers)
        assert response.status_code == 401
        assert response.headers['www-authenticate'] == 'Bearer'
    service.repository.record_activity.assert_not_called()


def test_request_identity_and_passive_activity_are_isolated(auth_client):
    client, service = auth_client
    for token, tenant in [('alice', 101), ('bob', 202), ('alice', 101)]:
        response = client.get('/api/v1/jobs/same-id', headers={'Authorization': f'Bearer {token}'})
        assert response.json() == {'tenant': tenant}
    service.repository.record_activity.assert_not_called()
    response = client.get('/ordinary', headers={'Authorization': 'Bearer bob'})
    assert response.json() == {'tenant': 202}
    assert service.repository.record_activity.call_args.args[0] == 202
    assert current_user_id.get() is None


def test_non_admin_cannot_access_admin_endpoint(auth_client):
    client, service = auth_client
    assert client.get('/api/v1/auth/users', headers={'Authorization': 'Bearer alice'}).status_code == 403
    service.repository.list_users.assert_not_called()


def test_logout_revokes_hashed_token_only():
    repo = Mock()
    service = AuthService(repo)
    service.logout('synthetic-token')
    assert repo.revoke_session.call_args.args[0] == service._token_hash('synthetic-token')
    assert repo.revoke_session.call_args.args[0] != 'synthetic-token'


def test_authenticate_passes_hash_and_rejects_missing_session():
    repo = Mock()
    repo.get_user_for_session.return_value = None
    service = AuthService(repo)
    with pytest.raises(InvalidSessionError):
        service.authenticate('synthetic-token')
    assert repo.get_user_for_session.call_args.args[0] == service._token_hash('synthetic-token')


@pytest.mark.parametrize('body', [
    {'enabled': 'true'}, {'enabled': 1}, {'enabled': True, 'interval_hours': '3'},
    {'enabled': True, 'interval_hours': 2}, {'enabled': True, 'interval_hours': True},
])
def test_live_schedule_rejects_coercion_and_unsupported_interval(body):
    from pydantic import ValidationError
    with pytest.raises(ValidationError):
        collections.LiveScheduleUpdate(**body)


def test_legacy_agent_routes_removed_and_local_era_registered():
    from backend.app.main import create_app
    app = create_app()
    paths = app.openapi()['paths']
    assert not any(path.startswith('/api/v1/agent') for path in paths)
    assert '/api/v1/era/chat' in paths
    assert '/api/v1/era/status' in paths
