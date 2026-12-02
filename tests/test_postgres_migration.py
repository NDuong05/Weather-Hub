"""Migration integration tests; TEST_MIGRATION_POSTGRES_URL must be disposable.

The weatherhub schema in that database is dropped before and after each test.
"""
from contextlib import closing
import hashlib
import os
import sqlite3

import psycopg
import pytest

from backend.app.core.config import get_settings
from backend.app.storage import postgres
from scripts import migrate_sqlite_to_postgres as migration


def sqlite_db(path, statements):
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as conn:
        with conn:
            for statement, args in statements:
                conn.execute(statement, args)
    return path


def users_db(path, rows):
    return sqlite_db(path, [
        ('CREATE TABLE users (id INTEGER PRIMARY KEY, username TEXT, password_hash TEXT, created_at INTEGER)', ()),
        *[('INSERT INTO users VALUES (?, ?, ?, ?)', row) for row in rows],
    ])


def points_db(path, value=12):
    return sqlite_db(path, [
        ('CREATE TABLE climate_points (dataset TEXT, variable TEXT, grid_latitude REAL, grid_longitude REAL, time_utc TEXT, unit TEXT, value REAL)', ()),
        ('INSERT INTO climate_points VALUES (?, ?, ?, ?, ?, ?, ?)', ('era', 'temp', 1, 2, '2025', 'C', value)),
    ])


@pytest.fixture
def database(monkeypatch):
    url = os.environ.get('TEST_MIGRATION_POSTGRES_URL')
    if not url:
        pytest.skip('TEST_MIGRATION_POSTGRES_URL must point to a disposable database')
    monkeypatch.setenv('DATABASE_URL', url)
    get_settings.cache_clear()
    with psycopg.connect(url) as conn:
        conn.execute('DROP SCHEMA IF EXISTS weatherhub CASCADE')
    try:
        postgres.pool()
        yield url
    finally:
        for pool in postgres._pools.values():
            pool.close()
        postgres._pools.clear()
        with psycopg.connect(url) as conn:
            conn.execute('DROP SCHEMA IF EXISTS weatherhub CASCADE')
        get_settings.cache_clear()


def test_idempotency_source_unchanged_and_tenants(database, tmp_path):
    files = [users_db(tmp_path / 'system/auth.sqlite3', [(21, 'alice', 'hash', 1)]),
             points_db(tmp_path / 'cache/climate.sqlite3'),
             points_db(tmp_path / 'users/21/cache/climate.sqlite3', 25)]
    before = {path: hashlib.sha256(path.read_bytes()).digest() for path in files}
    first = migration.migrate(tmp_path)
    assert migration.migrate(tmp_path) == first
    assert before == {path: hashlib.sha256(path.read_bytes()).digest() for path in files}
    with psycopg.connect(database) as conn:
        assert conn.execute('SELECT id, username FROM weatherhub.users').fetchall() == [(21, 'alice')]
        assert conn.execute('SELECT user_id, value FROM weatherhub.climate_points ORDER BY user_id').fetchall() == [(0, 12), (21, 25)]


@pytest.mark.parametrize('unique_conflict', [False, True])
def test_conflict_rolls_back_prior_imports(database, tmp_path, unique_conflict):
    users_db(tmp_path / 'system/auth.sqlite3', [(1, 'new', 'hash', 1), (2, 'conflict', 'hash', 1)])
    with psycopg.connect(database) as conn:
        conn.execute('INSERT INTO weatherhub.users(id, username, password_hash, created_at) VALUES (%s, %s, %s, %s)',
                     (99 if unique_conflict else 2, 'conflict', 'other', 1))
    with pytest.raises(ValueError, match='conflict|Conflict'):
        migration.migrate(tmp_path)
    with psycopg.connect(database) as conn:
        assert conn.execute('SELECT id FROM weatherhub.users').fetchall() == [(99 if unique_conflict else 2,)]


def test_conflict_in_later_database_rolls_back_earlier_database(database, tmp_path):
    users_db(tmp_path / 'system/auth.sqlite3', [(1, 'new', 'hash', 1)])
    sqlite_db(tmp_path / 'cache/shared_open_meteo.sqlite3', [
        ('CREATE TABLE system_settings (key TEXT PRIMARY KEY, value TEXT, updated_at INTEGER)', ()),
        ('INSERT INTO system_settings VALUES (?, ?, ?)', ('key', 'source', 1)),
    ])
    with psycopg.connect(database) as conn:
        conn.execute("INSERT INTO weatherhub.system_settings VALUES ('key', 'existing', 1)")
    with pytest.raises(ValueError, match='Conflicting'):
        migration.migrate(tmp_path)
    with psycopg.connect(database) as conn:
        assert conn.execute('SELECT count(*) FROM weatherhub.users').fetchone()[0] == 0
        assert conn.execute('SELECT value FROM weatherhub.system_settings').fetchone()[0] == 'existing'


def test_identity_sequences_and_dry_run(database, tmp_path):
    users_db(tmp_path / 'system/auth.sqlite3', [(120, 'alice', 'hash', 1)])
    with psycopg.connect(database) as conn:
        before = conn.execute('SELECT last_value, is_called FROM weatherhub.users_id_seq').fetchone()
    migration.migrate(tmp_path, dry_run=True)
    with psycopg.connect(database) as conn:
        assert conn.execute('SELECT count(*) FROM weatherhub.users').fetchone()[0] == 0
        assert conn.execute('SELECT last_value, is_called FROM weatherhub.users_id_seq').fetchone() == before
    migration.migrate(tmp_path)
    with psycopg.connect(database) as conn:
        generated = conn.execute("INSERT INTO weatherhub.users(username, password_hash, created_at) VALUES ('bob', 'hash', 1) RETURNING id").fetchone()[0]
        assert generated > 120
    migration.migrate(tmp_path)
    with psycopg.connect(database) as conn:
        next_id = conn.execute("INSERT INTO weatherhub.users(username, password_hash, created_at) VALUES ('carol', 'hash', 1) RETURNING id").fetchone()[0]
        assert next_id > generated


@pytest.mark.parametrize('folder', ['system', 'cache'])
def test_source_layouts(database, tmp_path, folder):
    users_db(tmp_path / folder / 'auth.sqlite3', [(5, 'alice', 'hash', 1)])
    migration.migrate(tmp_path)
    with psycopg.connect(database) as conn:
        assert conn.execute('SELECT id FROM weatherhub.users').fetchall() == [(5,)]


def test_shared_cache_aliases_are_ambiguous(tmp_path):
    sqlite_db(tmp_path / 'cache/shared_open_meteo.sqlite3', [])
    sqlite_db(tmp_path / 'system/shared_open_meteo_cache.sqlite3', [])
    with pytest.raises(ValueError, match='Ambiguous'):
        migration.sources(tmp_path)


def test_source_layout_validation(tmp_path):
    users_db(tmp_path / 'system/auth.sqlite3', [])
    users_db(tmp_path / 'cache/auth.sqlite3', [])
    with pytest.raises(ValueError, match='Ambiguous'):
        migration.sources(tmp_path)
    (tmp_path / 'cache/auth.sqlite3').unlink()
    points_db(tmp_path / 'users/0/cache/climate.sqlite3')
    with pytest.raises(ValueError, match='Invalid user directory'):
        migration.sources(tmp_path)


def artifacts_db(path, artifact_path):
    return sqlite_db(path, [
        ('CREATE TABLE collection_artifacts (collection_id TEXT, path TEXT, sha256 TEXT, bytes INTEGER, imported_at TEXT, parser_version TEXT)', ()),
        ('INSERT INTO collection_artifacts VALUES (?, ?, ?, ?, ?, ?)', ('c', artifact_path, 'hash', 4, 'now', 'v1')),
    ])


def test_artifact_mapping_copy_and_idempotency(database, tmp_path):
    source, target = tmp_path / 'source', tmp_path / 'target'
    artifacts_db(source / 'users/21/cache/collection.sqlite3', r'C:\old\data\users\21\raw\a.bin')
    artifact = source / 'users/21/raw/a.bin'
    artifact.parent.mkdir(parents=True)
    artifact.write_bytes(b'data')
    options = dict(original_data_root=r'C:\old\data', container_data_root='/app/data', artifact_destination=target)
    migration.migrate(source, dry_run=True, **options)
    assert not target.exists()
    migration.migrate(source, **options)
    migration.migrate(source, **options)
    assert (target / 'users/21/raw/a.bin').read_bytes() == b'data'
    assert artifact.read_bytes() == b'data'
    with psycopg.connect(database) as conn:
        assert conn.execute('SELECT path FROM weatherhub.collection_artifacts').fetchone()[0] == '/app/data/users/21/raw/a.bin'


def test_artifact_conflict_rolls_back(database, tmp_path):
    source, target = tmp_path / 'source', tmp_path / 'target'
    artifacts_db(source / 'cache/collection.sqlite3', r'C:\old\data\raw\a')
    (source / 'raw').mkdir()
    (source / 'raw/a').write_bytes(b'new')
    (target / 'raw').mkdir(parents=True)
    (target / 'raw/a').write_bytes(b'old')
    with pytest.raises(ValueError, match='Conflicting artifact'):
        migration.migrate(source, original_data_root=r'C:\old\data', container_data_root='/app/data', artifact_destination=target)
    assert (target / 'raw/a').read_bytes() == b'old'
    with psycopg.connect(database) as conn:
        assert conn.execute('SELECT count(*) FROM weatherhub.collection_artifacts').fetchone()[0] == 0


@pytest.mark.parametrize('value', [r'C:\other\file', r'C:\old\data\..\file', r'C:\old\database\file'])
def test_artifact_invalid_mapping(value):
    with pytest.raises(ValueError):
        migration._relative_path(value, r'C:\old\data')


def test_artifact_missing_and_symlink(tmp_path):
    source, target = tmp_path / 'source', tmp_path / 'target'
    source.mkdir()
    with pytest.raises(ValueError, match='Missing artifact'):
        migration._artifact_copy(source, target, migration.Path('missing'), False)
    (source / 'file').write_bytes(b'data')
    target.mkdir()
    try:
        (target / 'link').symlink_to(source / 'file')
    except OSError:
        pytest.skip('Symlink creation unavailable')
    with pytest.raises(ValueError, match='Symlink'):
        migration._artifact_copy(source, target, migration.Path('link'), False)


def test_job_relative_path_and_partial_options(tmp_path):
    source, target = tmp_path / 'source', tmp_path / 'target'
    (source / 'users/7/raw').mkdir(parents=True)
    (source / 'users/7/raw/a').write_bytes(b'data')
    options = (r'C:\old\data', '/app/data', source, target)
    assert migration._artifact_row('download_jobs', ['file_path'], ('raw/a',), 7, options, False) == ['raw/a']
    assert (target / 'users/7/raw/a').read_bytes() == b'data'
    with pytest.raises(ValueError, match='required together'):
        migration.migrate(source, original_data_root='C:/old/data')
