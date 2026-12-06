"""Offline tests must never inherit the application's database or credentials."""
import os

# Override before importing any application module (Settings also reads .env).
os.environ['WEATHERHUB_ORIGINAL_DATABASE_URL'] = os.environ.get('DATABASE_URL', '')
os.environ['DATABASE_URL'] = 'postgresql://invalid:invalid@127.0.0.1:1/weatherhub_offline_test'
os.environ['AUTH_ENABLED'] = 'true'
os.environ.pop('ADMIN_PASSWORD', None)

import pytest


@pytest.fixture(autouse=True)
def forbid_database_connections(monkeypatch, request):
    if request.node.get_closest_marker('postgres'):
        return
    from backend.app.storage import postgres

    def forbidden(*args, **kwargs):
        raise AssertionError('Offline test attempted a database connection. Use the postgres marker and isolated test DB.')

    monkeypatch.setattr(postgres, 'pool', forbidden)
