"""Collection snapshots and Open-Meteo location merges alongside the legacy cache.

Import writes use the SAME transaction/connection as climate_points. Readers never
instantiate providers or copy observations from the legacy cache.
"""
from collections import Counter, defaultdict
from contextvars import ContextVar
from datetime import datetime, time, timedelta, UTC
from hashlib import sha256
import json
from pathlib import Path
from backend.app.storage import postgres

from typing import TYPE_CHECKING
import os

from backend.app.storage.climate_repository import ClimateRepository
from backend.app.domain.time_utils import to_utc_naive, hourly_timestamps
from backend.app.domain.wind import WIND_COMPONENTS, DERIVED_WIND_UNITS
from backend.app.domain.cancellation import JobCancelled
from backend.app.domain.schemas import Location

if TYPE_CHECKING:
    from backend.app.storage.job_repository import JobRepository

current_collection = ContextVar('immutable_collection', default=None)
PARSER_VERSION = 'collection-snapshot-v1'
ACTIVE_STATUSES = {'queued', 'running', 'cancelling'}
CLEANUP_STATUSES = {'failed', 'cancelled', 'interrupted'}
GENERIC_PLACES = {'Tọa độ nhập tay', 'Vùng tọa độ', '', None}
COLLECTION_TABLES = ('collection_observations', 'collection_variables', 'collection_grids',
                     'collection_artifacts', 'collection_quality_issues')


def _jobs_schema(connection, db_path, jobs_path, *, read_only=False):
    return "weatherhub"


def _has_table(connection, schema, table):
    return connection.execute(
        f"SELECT 1 FROM {schema}.sqlite_master WHERE type='table' AND name=?", (table,),
    ).fetchone() is not None


def _has_job_collection_id(connection, schema):
    return any(row[1] == 'collection_id' for row in connection.execute(f'PRAGMA {schema}.table_info(download_jobs)'))


def _can_cleanup(collection_status, job_status):
    statuses = {collection_status, job_status}
    return not statuses & ACTIVE_STATUSES and bool(statuses & CLEANUP_STATUSES)


def stamp(value):
    return to_utc_naive(value).isoformat(timespec='microseconds')


def _coalesce_intervals(intervals: list[list[str]]) -> list[list[str]]:
    result = []
    for start, end in sorted(intervals):
        if result and datetime.fromisoformat(start) <= datetime.fromisoformat(result[-1][1]) + timedelta(hours=1):
            result[-1][1] = max(result[-1][1], end)
        else:
            result.append([start, end])
    return result


def _entry_intervals(metadata: dict) -> list[list[str]]:
    return _coalesce_intervals(metadata.get('collected_intervals') or
                              [[metadata['requested_start_utc'], metadata['requested_end_utc']]])


def _collection_name(metadata):
    import re
    place = str(metadata.get('place_name') or '').strip()
    cleaned = re.sub(r'\s*\(-?\d+(?:\.\d+)?\s*,\s*-?\d+(?:\.\d+)?\)\s*$', '', place).strip() or place
    start, end = (datetime.fromisoformat(metadata[key]) for key in ('requested_start', 'requested_end'))
    date_label = f"{start:%d/%m/%Y}" if start.date() == end.date() else f"{start:%d/%m/%Y} – {end:%d/%m/%Y}"
    return f"{cleaned} · {date_label}" if cleaned else date_label


def _location_key(location):
    return (round(location['latitude'], 4), round(location['longitude'], 4)) if location else None


def capture(connection, records):
    """Called before the mutable cache upsert, in its transaction. First value wins."""
    context = current_collection.get()
    if context is None:
        return
    from backend.app.domain.cancellation import check_cancelled
    check_cancelled()
    collection_id, dataset = context
    for record in records:
        # Normalize binary float noise only in the new snapshot, preserving legacy cache keys.
        record = (*record[:2], round(record[2],10), round(record[3],10), *record[4:])
        if record[0] != dataset:
            raise ValueError('Collection import dataset mismatch.')
        state = connection.execute('SELECT status FROM collections WHERE id=?', (collection_id,)).fetchone()
        if state is None or state[0] != 'running':
            raise ValueError('Collection snapshot is not open for import.')
        previous = connection.execute('''SELECT unit,value FROM collection_observations WHERE
            collection_id=? AND dataset=? AND variable=? AND grid_latitude=? AND grid_longitude=? AND time_utc=?''',
            (collection_id,*record[:5])).fetchone()
        if previous is not None:
            from backend.app.domain.quality import current_quality
            quality = current_quality.get()
            if quality:
                quality.issue('duplicate' if tuple(previous)==tuple(record[5:]) else 'duplicate_conflict',
                              'Repeated observation across imported chunks; first collection value retained.',
                              variable=record[1],latitude=record[2],longitude=record[3],
                              time_utc=datetime.fromisoformat(record[4]))
        connection.execute('INSERT OR IGNORE INTO collection_observations VALUES (?,?,?,?,?,?,?,?)',
                           (collection_id, *record))


class CollectionRepository(ClimateRepository):
    def __init__(self, db_path, *, read_only=False):
        super().__init__(db_path, read_only=read_only)
        if read_only or postgres.configured():
            return
        with self._connect() as c:
            c.executescript('''
                CREATE TABLE IF NOT EXISTS collections (
                    id TEXT PRIMARY KEY, job_id TEXT UNIQUE NOT NULL, metadata TEXT NOT NULL,
                    status TEXT NOT NULL, created_at TEXT NOT NULL, finished_at TEXT,
                    summary TEXT NOT NULL DEFAULT '{}', error TEXT);
                CREATE TABLE IF NOT EXISTS collection_variables (
                    collection_id TEXT NOT NULL, variable TEXT NOT NULL, role TEXT NOT NULL,
                    PRIMARY KEY(collection_id,variable));
                CREATE TABLE IF NOT EXISTS collection_observations (
                    collection_id TEXT NOT NULL, dataset TEXT NOT NULL, variable TEXT NOT NULL,
                    grid_latitude REAL NOT NULL, grid_longitude REAL NOT NULL, time_utc TEXT NOT NULL,
                    unit TEXT NOT NULL, value REAL NOT NULL,
                    PRIMARY KEY(collection_id,dataset,variable,grid_latitude,grid_longitude,time_utc));
                CREATE TABLE IF NOT EXISTS collection_artifacts (
                    collection_id TEXT NOT NULL, path TEXT NOT NULL, sha256 TEXT NOT NULL,
                    bytes INTEGER NOT NULL, imported_at TEXT NOT NULL, parser_version TEXT NOT NULL,
                    PRIMARY KEY(collection_id,path));
                CREATE TABLE IF NOT EXISTS collection_quality_issues (
                    collection_id TEXT NOT NULL, ordinal INTEGER NOT NULL, payload TEXT NOT NULL,
                    PRIMARY KEY(collection_id,ordinal));
                CREATE TABLE IF NOT EXISTS collection_grids (
                    collection_id TEXT NOT NULL, latitude REAL NOT NULL, longitude REAL NOT NULL,
                    PRIMARY KEY(collection_id,latitude,longitude));
            ''')
            columns={r[1] for r in c.execute('PRAGMA table_info(collections)')}
            for name,kind in [('worker_pid','INTEGER'),('worker_identity','TEXT')]:
                if name not in columns:
                    c.execute(f'ALTER TABLE collections ADD COLUMN {name} {kind}')

    def create(self, job, request, canonical, *, staging_target_id=None):
        a = request.requested_start or datetime.combine(request.start_date, time.min, UTC)
        b = request.requested_end or datetime.combine(request.end_date, time(hour=23), UTC)
        metadata = dict(request.model_dump(mode='json'), dataset=job.dataset, source=job.source,
                        primary_variable=canonical, requested_start=a.isoformat(), requested_end=b.isoformat(),
                        requested_start_utc=stamp(a), requested_end_utc=stamp(b),
                        place_name=request.place_name or ('Tọa độ nhập tay' if request.location else 'Vùng tọa độ'),
                        retrieval_variables=job.retrieval_variables, parser_version=PARSER_VERSION)
        metadata['name'] = _collection_name(metadata)
        if staging_target_id is not None:
            metadata['staging_target_id'] = staging_target_id
        components = WIND_COMPONENTS if canonical in DERIVED_WIND_UNITS else [canonical]
        from backend.app.services.worker_identity import process_identity
        with self._connect() as c:
            c.execute('INSERT OR IGNORE INTO collections(id,job_id,metadata,status,created_at,worker_pid,worker_identity) VALUES (?,?,?,?,?,?,?)',
                      (job.job_id,job.job_id,json.dumps(metadata,ensure_ascii=False),'queued',job.created_at.isoformat(),os.getpid(),process_identity(os.getpid())))
            c.executemany('INSERT OR IGNORE INTO collection_variables VALUES (?,?,?)',
                          [(job.job_id,v,'requested' if v in components else 'additional') for v in job.retrieval_variables])

    def get(self, collection_id):
        if not postgres.storage_exists(self._db_path):
            return None
        with self._connect() as c:
            if not c.execute("SELECT 1 FROM sqlite_master WHERE name='collections'").fetchone():
                return None
            row = c.execute('SELECT * FROM collections WHERE id=?',(collection_id,)).fetchone()
            if row is None:
                return None
            result = dict(row)
            result['metadata'] = json.loads(result['metadata'])
            result['summary'] = json.loads(result['summary'])
            result['variables'] = [dict(r) for r in c.execute('SELECT variable,role FROM collection_variables WHERE collection_id=? ORDER BY role DESC,variable',(collection_id,))]
            result['grids'] = [dict(r) for r in c.execute('SELECT latitude,longitude FROM collection_grids WHERE collection_id=? ORDER BY latitude,longitude',(collection_id,))]
            result['artifacts'] = [dict(r) for r in c.execute('SELECT path,sha256,bytes,imported_at,parser_version FROM collection_artifacts WHERE collection_id=?',(collection_id,))]
            return result

    def resolve_open_meteo_grid(self, dataset: str, variable: str, location: Location):
        with self._connect() as c:
            return self._resolve_grid(c, dataset, variable, location)

    @staticmethod
    def _finished_open_meteo(c, dataset=None):
        sql = """SELECT * FROM collections WHERE status IN ('complete','partial')
                 AND json_extract(metadata, '$.source')='open_meteo'"""
        if dataset is not None:
            sql += " AND json_extract(metadata, '$.dataset')=?"
        return c.execute(sql + ' ORDER BY created_at,id', () if dataset is None else (dataset,))

    @staticmethod
    def _grids(c, collection_id):
        return tuple(sorted({(round(lat, 10), round(lon, 10)) for lat, lon in c.execute(
            'SELECT latitude,longitude FROM collection_grids WHERE collection_id=?', (collection_id,),
        )}))

    def find_open_meteo_target(self, dataset: str, location: Location | None, *,
                               exclude_id: str | None = None,
                               grid: tuple[float, float] | None = None) -> str | None:
        location_key = _location_key(location.model_dump() if location else None)
        with self._connect() as c:
            for row in self._finished_open_meteo(c, dataset):
                if row['id'] == exclude_id:
                    continue
                if grid is not None:
                    if tuple(round(value, 10) for value in grid) in self._grids(c, row['id']):
                        return row['id']
                elif location_key is not None and _location_key(json.loads(row['metadata']).get('location')) == location_key:
                    return row['id']
        return None

    def merge_into_existing(self, source_collection_id: str, target_collection_id: str | None = None, *,
                            jobs: 'JobRepository | None' = None, prefer_source: bool = True) -> str | None:
        with self._connect() as c:
            jobs_schema = _jobs_schema(c, self._db_path, jobs._db_path) if jobs else None
            c.execute('BEGIN IMMEDIATE')
            return self._merge_into_existing(c, source_collection_id, target_collection_id, jobs_schema,
                                             prefer_source=prefer_source)

    def _merge_into_existing(self, c, source_id, target_id, jobs_schema, *, prefer_source=True):
        source = c.execute('SELECT * FROM collections WHERE id=?', (source_id,)).fetchone()
        if source is None or source['status'] not in {'complete', 'partial'}:
            return None
        source_meta = json.loads(source['metadata'])
        if source_meta.get('source') != 'open_meteo':
            return None
        grids = self._grids(c, source_id)
        location = _location_key(source_meta.get('location'))
        matches = []
        for row in self._finished_open_meteo(c, source_meta['dataset']):
            if row['id'] == source_id or self._grids(c, row['id']) != grids:
                continue
            if grids or (location is not None and _location_key(json.loads(row['metadata']).get('location')) == location):
                matches.append(row)
        target = next((row for row in matches if row['id'] == target_id), matches[0] if matches else None)
        if target is None:
            if source_meta.pop('staging_target_id', None) is not None:
                c.execute('UPDATE collections SET metadata=? WHERE id=?',
                          (json.dumps(source_meta, ensure_ascii=False), source_id))
            return None

        target_id = target['id']
        target_meta = json.loads(target['metadata'])
        if jobs_schema:
            # Keep the original request details for the surviving job and any legacy staging job.
            for row, meta in ((source, source_meta), (target, target_meta)):
                c.execute(f'''UPDATE {jobs_schema}.download_jobs SET place_name=COALESCE(place_name,?),
                    requested_start=COALESCE(requested_start,?), requested_end=COALESCE(requested_end,?)
                    WHERE job_id=?''', (meta.get('place_name'), meta['requested_start'],
                                        meta['requested_end'], row['job_id']))
            c.execute(f'''UPDATE {jobs_schema}.download_jobs SET collection_id=?, merged=1
                WHERE job_id=? OR collection_id=?''', (target_id, source['job_id'], source_id))

        conflict = 'DO UPDATE SET unit=excluded.unit, value=excluded.value' if prefer_source else 'DO NOTHING'
        c.execute(f'''INSERT INTO collection_observations
            SELECT ?,dataset,variable,grid_latitude,grid_longitude,time_utc,unit,value
            FROM collection_observations WHERE collection_id=?
            ON CONFLICT(collection_id,dataset,variable,grid_latitude,grid_longitude,time_utc) {conflict}''',
                  (target_id, source_id))
        for table, columns in (
            ('collection_variables', 'variable,role'), ('collection_grids', 'latitude,longitude'),
            ('collection_artifacts', 'path,sha256,bytes,imported_at,parser_version'),
        ):
            c.execute(f'INSERT OR IGNORE INTO {table} SELECT ?,{columns} FROM {table} WHERE collection_id=?',
                      (target_id, source_id))

        target_meta['collected_intervals'] = _coalesce_intervals(
            _entry_intervals(target_meta) + _entry_intervals(source_meta))
        for side, choose in (('start', min), ('end', max)):
            field = f'requested_{side}'
            bounds = choose((target_meta, source_meta), key=lambda m: m[field + '_utc'])
            for key in (field, field + '_utc', side + '_date'):
                target_meta[key] = bounds[key]
        if source_meta.get('place_name') not in GENERIC_PLACES and (
                prefer_source or target_meta.get('place_name') in GENERIC_PLACES):
            for key in ('place_name', 'location', 'selected_place'):
                target_meta[key] = source_meta.get(key)
        target_meta['retrieval_variables'] = sorted(set(target_meta.get('retrieval_variables', [])) |
                                                    set(source_meta.get('retrieval_variables', [])))
        target_meta.pop('staging_target_id', None)
        target_meta['name'] = _collection_name(target_meta)

        source_summary, target_summary = (json.loads(row['summary']) for row in (source, target))
        summary = self._summarize(c, target_id, target_meta, None)
        summary['grid_coordinates_verified'] = all(
            item.get('grid_coordinates_verified', True) for item in (source_summary, target_summary))
        summary['quality'] = self._merge_quality(c, source_id, target_id, source_summary, target_summary, summary)
        c.execute('UPDATE collections SET metadata=?,created_at=? WHERE id=?',
                  (json.dumps(target_meta, ensure_ascii=False), max(source['created_at'], target['created_at']), target_id))
        self._finish(c, target_id, summary)
        for table in COLLECTION_TABLES:
            c.execute(f'DELETE FROM {table} WHERE collection_id=?', (source_id,))
        c.execute('DELETE FROM collections WHERE id=?', (source_id,))
        return target_id

    @staticmethod
    def _merge_quality(c, source_id, target_id, source_summary, target_summary, summary):
        reports = [item.get('quality') or {} for item in (source_summary, target_summary)]
        issues = c.execute('''SELECT payload, SUM(CASE WHEN collection_id=? THEN 1 ELSE 0 END), SUM(CASE WHEN collection_id=? THEN 1 ELSE 0 END)
            FROM collection_quality_issues WHERE collection_id IN (?,?) GROUP BY payload ORDER BY payload''',
            (source_id, target_id, source_id, target_id))
        retained = []
        counts = Counter()
        stored_source, stored_target = Counter(), Counter()
        for payload, source_count, target_count in issues:
            code = json.loads(payload)['code']
            stored_source[code] += source_count
            stored_target[code] += target_count
            counts[code] += 1
            if code == 'incomplete_requested_coverage' and not summary['missing_count']:
                continue
            if len(retained) < 5000:
                retained.append((target_id, len(retained), payload))
        c.execute('DELETE FROM collection_quality_issues WHERE collection_id=?', (target_id,))
        c.executemany('INSERT INTO collection_quality_issues VALUES (?,?,?)', retained)
        for report, stored in zip(reports, (stored_source, stored_target)):
            counts.update(Counter(report.get('issue_counts', {})) - stored)
        if not summary['missing_count']:
            counts.pop('incomplete_requested_coverage', None)
        if not any(reports) and not counts:
            return None
        quality = {field: sum(report.get(field, 0) for report in reports) for field in (
            'rows_read', 'valid_values', 'missing_values', 'invalid_values',
            'invalid_time_rows', 'duplicate_values', 'missing_hours',
        )}
        complete = not counts and not summary['missing_count']
        return dict(quality, imported_values=summary['imported_values'], issue_count=sum(counts.values()),
                    issue_counts=dict(counts), status='passed' if complete else 'warnings', complete=complete)

    def cleanup_candidates(self, jobs_path, *, limit=None):
        """Find eligible snapshots and legacy jobs, including entries outside history limits."""
        if not postgres.storage_exists(self._db_path):
            return []
        with self._connect() as c:
            schema = _jobs_schema(c, self._db_path, jobs_path, read_only=self._read_only)
            jobs = 'SELECT NULL AS job_id, NULL AS status, NULL AS collection_id WHERE 0'
            if schema and _has_table(c, schema, 'download_jobs'):
                target = 'collection_id' if _has_job_collection_id(c, schema) else 'NULL AS collection_id'
                jobs = f'SELECT job_id, status, {target} FROM {schema}.download_jobs'
            collections = 'SELECT id, job_id, status FROM collections' if (
                _has_table(c, 'main', 'collections')
            ) else 'SELECT NULL AS id, NULL AS job_id, NULL AS status WHERE 0'
            failed = tuple(sorted(CLEANUP_STATUSES))
            active = tuple(sorted(ACTIVE_STATUSES))
            return c.execute(f"""
                WITH snapshots AS ({collections}), jobs AS ({jobs})
                SELECT s.id AS collection_id, s.job_id AS job_id
                FROM snapshots s LEFT JOIN jobs j ON j.job_id=s.job_id
                WHERE s.status NOT IN (?, ?, ?) AND COALESCE(j.status, '') NOT IN (?, ?, ?)
                    AND (s.status IN (?, ?, ?) OR j.status IN (?, ?, ?))
                UNION ALL
                SELECT NULL, j.job_id
                FROM jobs j LEFT JOIN snapshots s ON s.id=COALESCE(j.collection_id,j.job_id) OR s.job_id=j.job_id
                WHERE s.job_id IS NULL AND j.status IN (?, ?, ?)
                LIMIT ?
            """, (*active, *active, *failed, *failed, *failed, -1 if limit is None else limit)).fetchall()

    def delete(self, collection_id, jobs_path, *, cleanup_failed=False, orphan_job_id=None):
        """Remove one finished snapshot and its associated jobs in one SQLite transaction.

        Source files and the shared compatibility cache may serve other collections.
        They are deliberately outside this operation.
        """
        with self._connect() as c:
            jobs_schema = _jobs_schema(c, self._db_path, jobs_path)
            c.execute('BEGIN IMMEDIATE')
            if cleanup_failed and collection_id is None:
                job_id = orphan_job_id
                if c.execute('SELECT 1 FROM collections WHERE job_id=?', (job_id,)).fetchone():
                    raise ValueError('Tác vụ đã có bộ dữ liệu.')
                collection_status = None
            else:
                entry = c.execute('SELECT job_id,status FROM collections WHERE id=?', (collection_id,)).fetchone()
                if entry is None:
                    raise LookupError('Bộ dữ liệu không còn tồn tại.')
                if entry['status'] in ACTIVE_STATUSES:
                    raise ValueError('Không thể xóa bộ dữ liệu đang chờ hoặc đang thu thập.')
                job_id, collection_status = entry
            has_jobs = jobs_schema and _has_table(c, jobs_schema, 'download_jobs')
            associated_jobs = []
            if has_jobs:
                where, params = 'job_id=?', (job_id,)
                if collection_id is not None and _has_job_collection_id(c, jobs_schema):
                    where += ' OR collection_id=?'
                    params += (collection_id,)
                associated_jobs = c.execute(
                    f'SELECT job_id,status FROM {jobs_schema}.download_jobs WHERE {where}', params,
                ).fetchall()
            pending_update = collection_id is not None and c.execute('''SELECT 1 FROM collections
                WHERE status IN ('queued','running','cancelling') AND json_extract(metadata,'$.staging_target_id')=?''',
                (collection_id,)).fetchone()
            if pending_update or any(job['status'] in ACTIVE_STATUSES for job in associated_jobs):
                raise ValueError('Không thể xóa khi tác vụ vẫn đang chờ hoặc đang chạy.')
            job_status = next((job['status'] for job in associated_jobs if job['job_id'] == job_id), None)
            if cleanup_failed and not _can_cleanup(collection_status, job_status):
                raise ValueError('Tác vụ không còn thuộc nhóm cần dọn.')
            if has_jobs:
                job_ids = [(job['job_id'],) for job in associated_jobs] or [(job_id,)]
                if _has_table(c, jobs_schema, 'download_quality_issues'):
                    c.executemany(f'DELETE FROM {jobs_schema}.download_quality_issues WHERE job_id=?', job_ids)
                c.executemany(f'DELETE FROM {jobs_schema}.download_jobs WHERE job_id=?', job_ids)
            deleted = {}
            if collection_id is not None:
                for table in COLLECTION_TABLES:
                    deleted[table] = c.execute(f'DELETE FROM {table} WHERE collection_id=?', (collection_id,)).rowcount
                c.execute('DELETE FROM collections WHERE id=?', (collection_id,))
        return dict(collection_id=collection_id, job_id=job_id, deleted=deleted,
                    source_files_preserved=True)

    def list(self, search='', limit=100, offset=0, *, pinned_ids=None):
        if not postgres.storage_exists(self._db_path):
            return []
        with self._connect() as c:
            if not c.execute("SELECT 1 FROM sqlite_master WHERE name='collections'").fetchone():
                return []
            # One connection and batched related rows, rather than reopening SQLite per card.
            rows = c.execute('SELECT * FROM collections ORDER BY created_at DESC,id').fetchall()
            ids = {r['id'] for r in rows}
            rows = [r for r in rows if not (r['status'] in ACTIVE_STATUSES and
                    json.loads(r['metadata']).get('staging_target_id') in ids)]
            rows = [r for r in rows if search.casefold() in (r['metadata']+' '+r['created_at']).casefold()]
            if pinned_ids:
                pin_order = {collection_id: index for index, collection_id in enumerate(dict.fromkeys(pinned_ids))}
                rows.sort(key=lambda row: (0, pin_order[row['id']]) if row['id'] in pin_order else (1, 0))
            rows = rows[offset:offset + limit]
            result = []
            for row in rows:
                entry = dict(row)
                entry['metadata'] = json.loads(entry['metadata'])
                entry['summary'] = json.loads(entry['summary'])
                entry.update(variables=[], grids=[], artifacts=[])
                result.append(entry)
            if not result:
                return result
            by_id = {entry['id']: entry for entry in result}
            placeholders = ','.join('?' for _ in result)
            for table, name, fields, order in [
                ('collection_variables', 'variables', 'variable,role', 'role DESC,variable'),
                ('collection_grids', 'grids', 'latitude,longitude', 'latitude,longitude'),
                ('collection_artifacts', 'artifacts', 'path,sha256,bytes,imported_at,parser_version', 'path'),
            ]:
                related = c.execute(f'SELECT collection_id,{fields} FROM {table} WHERE collection_id IN ({placeholders}) ORDER BY {order}', tuple(by_id))
                for row in related:
                    item = dict(row)
                    by_id[item.pop('collection_id')][name].append(item)
            return result

    def running(self, collection_id):
        from backend.app.services.worker_identity import process_identity
        with self._connect() as c:
            c.execute("UPDATE collections SET status='running',worker_pid=?,worker_identity=? WHERE id=? AND status='queued'",
                      (os.getpid(),process_identity(os.getpid()),collection_id))

    def set_cancel_state(self, collection_id, state):
        with self._connect() as c:
            c.execute('UPDATE collections SET status=? WHERE id=?', (state,collection_id))

    def abandoned(self):
        from backend.app.services.worker_identity import process_identity
        with self._connect() as c:
            rows=c.execute("SELECT id,worker_pid,worker_identity FROM collections WHERE status IN ('queued','running','cancelling')").fetchall()
        return [r['id'] for r in rows if r['worker_pid'] and r['worker_identity'] and
                (identity := process_identity(r['worker_pid'])) is not None and identity != r['worker_identity']]

    def interrupted(self, collection_id):
        with self._connect() as c:
            c.execute("UPDATE collections SET status='interrupted' WHERE id=?",(collection_id,))

    def artifact(self, collection_id, path):
        path = Path(path)
        if not path.is_file():
            return
        digest = sha256()
        with path.open('rb') as f:
            for chunk in iter(lambda:f.read(1024*1024),b''):
                digest.update(chunk)
        with self._connect() as c:
            c.execute('INSERT OR IGNORE INTO collection_artifacts VALUES (?,?,?,?,?,?)',
                      (collection_id,str(path.resolve()),digest.hexdigest(),path.stat().st_size,datetime.now(UTC).isoformat(),PARSER_VERSION))

    def finish(self, collection_id, issues, quality, error=None, *, publish=True, completion=None):
        entry = self.get(collection_id)
        if entry is None:
            return None
        with self._connect() as c:
            if completion:
                # Publish the observations, surviving collection ID and completed job together.
                jobs, artifact = completion
                jobs_schema = _jobs_schema(c, self._db_path, jobs._db_path)
                c.execute('BEGIN IMMEDIATE')
                if not jobs._complete(c, jobs_schema, collection_id, artifact):
                    raise JobCancelled('Collection cancelled before publication.')
            summary = self._summarize(c, collection_id, entry['metadata'], quality)
            summary['grid_coordinates_verified'] = not any(i.get('code')=='missing_coordinates' for i in issues)
            if not publish:
                return summary
            self._finish(c, collection_id, summary, error)
            c.executemany('INSERT OR REPLACE INTO collection_quality_issues VALUES (?,?,?)',
                          [(collection_id,i,json.dumps(issue,ensure_ascii=False)) for i,issue in enumerate(issues)])
            if completion:
                self._merge_into_existing(c, collection_id, None, jobs_schema)
        return summary

    @staticmethod
    def _available_hours(c, collection_id, metadata, grid, start, end):
        primary = metadata['primary_variable']
        components = WIND_COMPONENTS if primary in DERIVED_WIND_UNITS else [primary]
        return set.intersection(*[
            {row[0] for row in c.execute('''SELECT time_utc FROM collection_observations
                WHERE collection_id=? AND variable=? AND grid_latitude=? AND grid_longitude=?
                AND time_utc>=? AND time_utc<=?''', (collection_id, variable, *grid, start, end))}
            for variable in components
        ])

    def missing_refresh_hours(self, entry, latest):
        m = entry['metadata']
        start, end = map(datetime.fromisoformat, _entry_intervals(m)[-1])
        candidates = hourly_timestamps(end if entry['status'] == 'complete' else start, latest)
        if entry['status'] == 'complete':
            candidates = [hour for hour in candidates if hour > end]
        if not candidates:
            return []
        with self._connect() as c:
            covered = [
                self._available_hours(c, entry['id'], m, (grid['latitude'], grid['longitude']),
                                      stamp(candidates[0]), stamp(candidates[-1]))
                for grid in entry['grids']
            ]
        available = set.intersection(*covered) if covered else set()
        return [hour for hour in candidates if stamp(hour) not in available]

    def _summarize(self, c, collection_id, metadata, quality):
        span_start_raw = metadata.get('requested_start_utc') or metadata.get('requested_start')
        span_end_raw = metadata.get('requested_end_utc') or metadata.get('requested_end')
        intervals = _entry_intervals(metadata)
        if span_start_raw and span_end_raw:
            span_start = datetime.fromisoformat(span_start_raw)
            span_end = datetime.fromisoformat(span_end_raw)
            span_hours = {stamp(hour) for hour in hourly_timestamps(span_start, span_end)}
            expected_hours = len(span_hours)
            span_range = (stamp(span_start), stamp(span_end))
        else:
            expected_sets = [{stamp(hour) for hour in hourly_timestamps(datetime.fromisoformat(start), datetime.fromisoformat(end))}
                             for start, end in intervals]
            span_hours = set().union(*expected_sets) if expected_sets else set()
            expected_hours = len(span_hours)
            span_range = (intervals[0][0], intervals[-1][1]) if intervals else None
        counts = c.execute('''SELECT variable,COUNT(*) AS count FROM collection_observations
            WHERE collection_id=? GROUP BY variable''', (collection_id,)).fetchall()
        grids = c.execute('SELECT latitude,longitude FROM collection_grids WHERE collection_id=?',
                          (collection_id,)).fetchall()
        if span_range:
            valid = sum(len(span_hours & self._available_hours(c, collection_id, metadata, grid, span_range[0], span_range[1]))
                        for grid in grids)
        else:
            valid = 0
        missing_gaps = []
        if len(intervals) > 1:
            ordered = sorted((datetime.fromisoformat(s), datetime.fromisoformat(e)) for s, e in intervals)
            for (_, prev_end), (next_start, _) in zip(ordered, ordered[1:]):
                gap_start = prev_end + timedelta(hours=1)
                gap_end = next_start - timedelta(hours=1)
                if gap_start <= gap_end:
                    gap_hrs = int((gap_end - gap_start).total_seconds() // 3600) + 1
                    missing_gaps.append({
                        'start': stamp(gap_start),
                        'end': stamp(gap_end),
                        'hours': gap_hrs,
                    })
        expected = expected_hours * (len(grids) if grids else 1)
        return dict(expected_count=expected, available_count=valid, missing_count=max(0, expected - valid),
                    coverage=valid/expected if expected else 0, primary_variable=metadata['primary_variable'],
                    expected_hours_per_grid=expected_hours, grid_count=len(grids),
                    imported_values=sum(row['count'] for row in counts),
                    counts_by_variable={row['variable']: row['count'] for row in counts},
                    missing_gaps=missing_gaps, quality=quality)

    @staticmethod
    def _finish(c, collection_id, summary, error=None):
        valid = summary['available_count']
        state = 'failed' if error or not valid else 'partial' if summary['missing_count'] else 'complete'
        c.execute('UPDATE collections SET status=?,finished_at=?,summary=?,error=? WHERE id=?',
                  (state, datetime.now(UTC).isoformat(), json.dumps(summary), error, collection_id))

    def apply_live_refresh(self, collection_id, latest, observations):
        """Publish observations and their new coverage in the same transaction."""
        with self._connect() as c:
            c.execute('BEGIN IMMEDIATE')
            row = c.execute('SELECT metadata,summary FROM collections WHERE id=?', (collection_id,)).fetchone()
            if row is None:
                raise LookupError('Bộ dữ liệu không còn tồn tại.')
            metadata, previous = json.loads(row['metadata']), json.loads(row['summary'])
            c.executemany('INSERT OR IGNORE INTO collection_observations VALUES (?,?,?,?,?,?,?,?)', observations)
            c.executemany('INSERT OR IGNORE INTO collection_grids VALUES (?,?,?)',
                          {(collection_id, record[3], record[4]) for record in observations})
            if stamp(latest) > metadata['requested_end_utc']:
                if 'collected_intervals' in metadata:
                    intervals = _entry_intervals(metadata)
                    intervals[-1][1] = stamp(latest)
                    metadata['collected_intervals'] = _coalesce_intervals(intervals)
                metadata.update(requested_end=latest.isoformat(), requested_end_utc=stamp(latest),
                                end_date=to_utc_naive(latest).date().isoformat())
                metadata['name'] = _collection_name(metadata)
            summary = self._summarize(c, collection_id, metadata, previous.get('quality'))
            summary['grid_coordinates_verified'] = previous.get('grid_coordinates_verified', True)
            if summary['quality'] is not None:
                summary['quality']['imported_values'] = summary['imported_values']
            c.execute('UPDATE collections SET metadata=? WHERE id=?',
                      (json.dumps(metadata, ensure_ascii=False), collection_id))
            self._finish(c, collection_id, summary)
        added_hours = summary['available_count'] - previous.get('available_count', 0)
        return metadata['requested_end'], added_hours

    def issues(self, collection_id, limit=500, offset=0):
        with self._connect() as c:
            total=c.execute('SELECT COUNT(*) FROM collection_quality_issues WHERE collection_id=?',(collection_id,)).fetchone()[0]
            rows=c.execute('SELECT payload FROM collection_quality_issues WHERE collection_id=? ORDER BY ordinal LIMIT ? OFFSET ?', (collection_id,limit,offset)).fetchall()
        return dict(total=total,issues=[json.loads(r[0]) for r in rows],limit=limit,offset=offset)


def record_artifact(path, db_path):
    context = current_collection.get()
    if context:
        CollectionRepository(db_path).artifact(context[0],path)


def consolidate_open_meteo_collections(collections: CollectionRepository, jobs: 'JobRepository | None' = None,
                                       *, auth_repo=None, user_id: int | None = None) -> int:
    groups = defaultdict(list)
    with collections._connect() as c:
        for row in collections._finished_open_meteo(c):
            metadata = json.loads(row['metadata'])
            grids = collections._grids(c, row['id'])
            location = _location_key(metadata.get('location'))
            if grids or location is not None:
                groups[(metadata['dataset'], grids, None if grids else location)].append(row['id'])
    schedules = {}
    if auth_repo is not None and user_id is not None:
        schedules = {item['collection_id']: item for item in
                     auth_repo.list_live_schedules(int(datetime.now(UTC).timestamp()), user_id=user_id)}

    merged_count = 0
    for ids in groups.values():
        if len(ids) < 2:
            continue
        target_id = min(ids, key=lambda cid: (not schedules.get(cid, {}).get('enabled'), cid not in schedules))
        index = ids.index(target_id)
        # A scheduled survivor can be newer than its duplicates. Fill its older gaps
        # newest first, then apply newer snapshots in order so the latest values win.
        older, newer = ids[:index], ids[index + 1:]
        for duplicate, prefer_source in [(cid, False) for cid in reversed(older)] + [(cid, True) for cid in newer]:
            if collections.merge_into_existing(duplicate, target_id, jobs=jobs, prefer_source=prefer_source):
                merged_count += 1
                if auth_repo is not None and user_id is not None:
                    auth_repo.delete_live_schedule(user_id, duplicate)
        if target_id in schedules:
            target = collections.get(target_id)
            auth_repo.rename_live_schedule(user_id, target_id, target['metadata']['place_name'])
    return merged_count


def recover_abandoned(collections, jobs):
    """Reconcile dead workers at startup without constructing any data provider."""
    abandoned = set(collections.abandoned()) | set(jobs.abandoned_ids())
    for collection_id in abandoned:
        message = 'Collection worker exited before completion; retained observations have not been discarded. Submit a new collection to retry.'
        job = jobs.get(collection_id)
        if job is None:
            continue
        issues=[]
        while True:
            page=jobs.quality_issues(collection_id,len(issues),500)
            issues.extend(page['issues'])
            if len(issues)>=page['total']:
                break
        if job.quality:
            job.quality.complete=False
            job.quality.status='failed'
            jobs.save_quality(collection_id,job.quality)
        if collections.get(collection_id):
            collections.finish(collection_id,issues,job.quality.model_dump(mode='json') if job.quality else None,error=message)
            if job.status == 'cancelling':
                collections.set_cancel_state(collection_id,'cancelled')
            else:
                collections.interrupted(collection_id)
        if job.status == 'cancelling':
            jobs.mark_cancelled(collection_id)
        else:
            jobs.mark_failed(collection_id,message)
