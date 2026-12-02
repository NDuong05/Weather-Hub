"""Opt-in real PostgreSQL tests. TEST_POSTGRES_URL must name a disposable DB.

Run: TEST_POSTGRES_URL=postgresql://... python -m pytest tests/test_postgres_storage.py
The weatherhub schema is dropped before and after this module.
"""
import os
from datetime import UTC, date, datetime

import pytest

from backend.app.storage import postgres


@pytest.mark.parametrize('url', [None, '', 'sqlite:///local.db'])
def test_postgres_configuration_required(monkeypatch, url, tmp_path):
    from types import SimpleNamespace
    from pydantic import SecretStr

    monkeypatch.setattr(postgres, 'get_settings', lambda: SimpleNamespace(
        database_url=SecretStr(url) if url is not None else None,
    ))
    with pytest.raises(ValueError, match='DATABASE_URL'):
        postgres.storage_exists(tmp_path / 'existing.sqlite3')
    with pytest.raises(ValueError, match='DATABASE_URL'):
        postgres.pool()


def test_tenant_path_mapping():
    from pathlib import Path

    assert postgres.tenant_for_path(Path('data/users/42/cache/climate.sqlite3')) == 42
    assert postgres.tenant_for_path(Path('data/cache/climate.sqlite3')) == 0


def test_sql_translation():
    session = postgres.RepositorySession(None, 12)
    query, _ = session._statement("SELECT 1 FROM main.sqlite_master WHERE name=?")
    assert 'main.' not in query
    assert 'pg_tables' in query
    query, _ = session._statement('SELECT * FROM collections LIMIT ?')
    assert 'LIMIT NULLIF(%s, -1)' in query
    query, args = session._statement('BEGIN IMMEDIATE')
    assert args == (12,)
    assert 'pg_advisory_xact_lock' in query
    query, _ = session._statement(
        'INSERT INTO climate_points VALUES (?,?,?,?,?,?,?) ON CONFLICT(dataset,variable) DO NOTHING'
    )
    assert 'ON CONFLICT(user_id,dataset,variable)' in query


def test_notification_admin_list_uses_postgres_rows_and_unlimited_query():
    from types import SimpleNamespace
    from backend.app.storage.auth_repository import AuthRepository

    fields = ['id', 'pinned', 'is_active', 'read_count']
    record = postgres.rows(SimpleNamespace(description=[SimpleNamespace(name=name) for name in fields]))

    class Connection:
        def execute(self, query, params):
            statement, _ = postgres.RepositorySession(None, 0)._statement(query)
            assert 'LIMIT' not in statement
            assert params['limit'] == -1
            return [record((1, 1, 0, 2))]

    assert AuthRepository._list_notifications(
        Connection(), user_id=None, include_inactive=True, limit=-1,
    ) == [{'id': 1, 'pinned': True, 'is_active': False, 'read_count': 2}]


@pytest.fixture(scope='module')
def pg_database():
    url = os.environ.get('TEST_POSTGRES_URL')
    if not url:
        pytest.skip('TEST_POSTGRES_URL not set; requires a disposable PostgreSQL database')
    import psycopg
    from backend.app.core.config import get_settings

    previous = os.environ.get('DATABASE_URL')
    os.environ['DATABASE_URL'] = url
    get_settings.cache_clear()
    with psycopg.connect(url) as conn:
        conn.execute('DROP SCHEMA IF EXISTS weatherhub CASCADE')
    postgres.pool()
    try:
        yield
    finally:
        for pool in postgres._pools.values():
            pool.close()
        postgres._pools.clear()
        with psycopg.connect(url) as conn:
            conn.execute('DROP SCHEMA IF EXISTS weatherhub CASCADE')
        if previous is None:
            os.environ.pop('DATABASE_URL', None)
        else:
            os.environ['DATABASE_URL'] = previous
        get_settings.cache_clear()


def test_postgres_notification_admin_list(pg_database, tmp_path):
    from backend.app.storage.auth_repository import AuthRepository

    repository = AuthRepository(tmp_path / 'system' / 'auth.sqlite3')
    first = repository.create_notification(title='First', message='Content', now=100)
    second = repository.create_notification(title='Second', message='Content', pinned=True, now=200)
    repository.update_notification(first['id'], is_active=False)
    assert repository.list_notifications(include_inactive=True, limit=-1) == [
        {**second, 'read_count': 0}, {**first, 'is_active': False, 'read_count': 0},
    ]
    assert repository.list_notifications(limit=1) == [second]


def test_postgres_tenant_isolation_and_rollback(pg_database, tmp_path):
    from backend.app.domain.schemas import ClimatePoint, Location
    from backend.app.storage.climate_repository import ClimateRepository

    paths = [tmp_path / 'users' / str(i) / 'cache' / 'climate.sqlite3' for i in (101, 102)]
    repositories = [ClimateRepository(path) for path in paths]
    location = Location(latitude=10, longitude=106)
    instant = datetime(2025, 1, 1)
    for repository, value in zip(repositories, (21, 31)):
        repository.save(dataset='test', variable='temperature', requested_location=location,
                        grid_location=location, unit='C', points=[ClimatePoint(time=instant, value=value)])
    for repository, value in zip(repositories, (21, 31)):
        points = repository.get_series(dataset='test', variable='temperature', location=location,
                                       unit='C', start=instant, end=instant)
        assert [point.value for point in points] == [value]
    with pytest.raises(RuntimeError, match='rollback'):
        with postgres.session(paths[0]) as conn:
            conn.execute('DELETE FROM climate_points')
            raise RuntimeError('rollback')
    with postgres.session(paths[0], read_only=True) as conn:
        assert conn.execute('SELECT COUNT(*) FROM climate_points').fetchone()[0] == 1
        assert dict(conn.execute('SELECT user_id FROM climate_points').fetchone()) == {'user_id': 101}


def test_postgres_atomic_merge_and_live_schedule(pg_database, tmp_path):
    from backend.app.domain.schemas import ClimatePoint, DownloadRequest, Location
    from backend.app.storage.auth_repository import AuthRepository
    from backend.app.storage.collection_repository import CollectionRepository, current_collection
    from backend.app.storage.job_repository import JobRepository

    path = tmp_path / 'users' / '103' / 'cache'
    collections = CollectionRepository(path / 'climate.sqlite3')
    jobs = JobRepository(path / 'jobs.sqlite3')
    location = Location(latitude=10, longitude=106)
    request = DownloadRequest(variable='2m_temperature', source='open_meteo', location=location,
                              start_date=date(2025, 1, 1), end_date=date(2025, 1, 1))
    for name, value in [('pg-merge-a', 20), ('pg-merge-b', 30)]:
        job = jobs.create(name, request, dataset='test', retrieval_variables=['2m_temperature'])
        collections.create(job, request, '2m_temperature')
        collections.running(name)
        token = current_collection.set((name, 'test'))
        try:
            collections.save(dataset='test', variable='2m_temperature', requested_location=location,
                             grid_location=location, unit='C',
                             points=[ClimatePoint(time=datetime(2025, 1, 1), value=value)])
        finally:
            current_collection.reset(token)
        collections.finish(name, [], None)
        jobs.mark_failed(name, 'fixture completed')
    assert collections.merge_into_existing('pg-merge-b', 'pg-merge-a', jobs=jobs) == 'pg-merge-a'
    assert collections.get('pg-merge-b') is None
    assert jobs.get('pg-merge-b').collection_id == 'pg-merge-a'
    with postgres.session(path / 'climate.sqlite3') as conn:
        assert conn.execute('SELECT value FROM collection_observations WHERE collection_id=?',
                            ('pg-merge-a',)).fetchone()[0] == 30
    assert collections.cleanup_candidates(path / 'jobs.sqlite3') is not None
    auth = AuthRepository(tmp_path / 'system' / 'auth.sqlite3')
    now = int(datetime.now(UTC).timestamp())
    with auth._connect() as conn:
        user_id = conn.execute('INSERT INTO users(username,password_hash,created_at) VALUES (?,?,?) RETURNING id',
                               ('pg-live-user', 'test-only', now)).fetchone()[0]
    assert auth.create_session('pg-login-token', user_id, now, now + 3600,
                               record_login=True, verified_password_hash='test-only')
    assert not auth.create_session('pg-login-wrong-password', user_id, now, now + 3600,
                                   verified_password_hash='wrong')
    state = auth.update_live_schedule(user_id, 'pg-merge-a', 'Test', True, 1, now)
    assert state['enabled'] is True
    assert auth.get_live_schedule(user_id, 'pg-merge-a', now)['requested_interval_hours'] == 1


def test_postgres_synchronization_and_shared_cache(pg_database, tmp_path):
    from backend.app.domain.schemas import ClimatePoint, DownloadArea, Location, SynchronizationRequest
    from backend.app.storage.shared_open_meteo_cache import SharedOpenMeteoCache
    from backend.app.storage.synchronization_repository import SynchronizationRepository

    day = date(2025, 1, 1)
    repository = SynchronizationRepository(tmp_path / 'users' / '104' / 'cache' / 'jobs.sqlite3')
    request = SynchronizationRequest(variable='2m_temperature', start_date=day,
                                     area=DownloadArea(north=11, south=10, west=105, east=106))
    repository.upsert_queued('pg-sync', request, day, day, day, 'pg-sync-job')
    repository.mark_completed('pg-sync', day)
    state = repository.mark_up_to_date('pg-sync', request, day, None)
    assert state.last_synced_date == day
    cache = SharedOpenMeteoCache(tmp_path / 'system' / 'shared_open_meteo_cache.sqlite3')
    point = Location(latitude=10, longitude=106)
    instant = datetime(2025, 1, 1)
    cache.write_range('pg-cache', point, point, {'temperature': [ClimatePoint(time=instant, value=25)]},
                      {'temperature': 'C'}, historical_cutoff_date=date(2025, 1, 2), now=100)
    assert cache.lookup_grid('pg-cache', point) == point
    series, hours = cache.read_range('pg-cache', point, instant, instant,
                                     required_variables={'temperature'}, now=100000)
    assert hours == {instant}
    assert series['temperature'][0].value == 25
    assert cache.stats()['historical_rows'] == 1
