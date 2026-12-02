"""Copy local SQLite storage to PostgreSQL without modifying the source.

Stop the API/workers first. Run from the repository root:
    python -m scripts.migrate_sqlite_to_postgres --data-dir data

DATABASE_URL is read from the environment or .env. The entire import is one
transaction. Identical rows are skipped; conflicting rows abort, never overwrite.
Artifact copying and collection path mapping are optional and explicitly enabled.
"""
from __future__ import annotations

import argparse
from contextlib import closing
from pathlib import Path, PurePosixPath, PureWindowsPath
import filecmp
import shutil
import sqlite3

from psycopg import sql

from backend.app.storage import postgres


# Parents precede children with foreign keys. Only application tables are imported.
SYSTEM_TABLES = (
    "users", "auth_sessions", "admin_handoffs", "admin_audit_logs",
    "system_settings", "era_knowledge_cards", "system_notifications",
    "notification_reads", "era_usage_logs", "collection_live_schedules",
    "shared_location_grids", "shared_hourly_observations",
)


def sources(data_dir: Path):
    """Support both current system/users layout and the older cache layout."""
    result = []
    groups = (("auth.sqlite3",), ("shared_open_meteo_cache.sqlite3", "shared_open_meteo.sqlite3"))
    for filenames in groups:
        candidates = [data_dir / folder / filename for folder in ("system", "cache") for filename in filenames]
        existing = [path for path in candidates if path.is_file()]
        if len(existing) > 1:
            raise ValueError(f"Ambiguous source database: {', '.join(filenames)}")
        result.extend((path, 0) for path in existing)
    for path in sorted((data_dir / "cache").glob("*.sqlite3")):
        if path.name not in {name for group in groups for name in group}:
            result.append((path, 0))
    for path in sorted((data_dir / "users").glob("*/cache/*.sqlite3")):
        tenant = int(path.parent.parent.name)
        if tenant <= 0:
            raise ValueError(f"Invalid user directory: {path.parent.parent}")
        result.append((path, tenant))
    if not result:
        raise ValueError("No source SQLite databases found.")
    return result


def _relative_path(value, original_root):
    """Map an absolute recorded path without interpreting Windows paths on Linux."""
    windows = bool(PureWindowsPath(original_root).drive)
    cls = PureWindowsPath if windows else PurePosixPath
    root, path = cls(original_root), cls(value)
    if not root.is_absolute() or not path.is_absolute() or '..' in root.parts or '..' in path.parts:
        raise ValueError(f"Invalid artifact path or original root: {value}")
    try:
        relative = path.relative_to(root)
    except ValueError:
        raise ValueError(f"Artifact path outside original root: {value}") from None
    if not relative.parts or any(part in ('.', '..') or ':' in part or chr(92) in part for part in relative.parts):
        raise ValueError(f"Invalid artifact path: {value}")
    return Path(*relative.parts)


def _safe_path(root, relative, *, create_parents=False):
    if relative.is_absolute() or not relative.parts or any(
        part in ('.', '..') or ':' in part or chr(92) in part for part in relative.parts
    ):
        raise ValueError(f"Invalid relative artifact path: {relative}")
    # Reject symlinks at every level, including the root and its ancestors.
    root = root.absolute()
    for path in reversed((root, *root.parents)):
        if path.is_symlink():
            raise ValueError(f"Symlink in artifact path: {path}")
    path = root
    for part in relative.parts:
        path = path / part
        if path.is_symlink():
            raise ValueError(f"Symlink in artifact path: {path}")
        if create_parents and path != root / relative:
            path.mkdir(exist_ok=True)
    return path


def _artifact_copy(source_root, destination_root, relative, dry_run):
    source = _safe_path(source_root, relative)
    target = _safe_path(destination_root, relative)
    if not source.is_file():
        raise ValueError(f"Missing artifact file: {source}")
    if target.exists():
        if not target.is_file() or not filecmp.cmp(source, target, shallow=False):
            raise ValueError(f"Conflicting artifact file: {target}")
        return
    if not dry_run:
        destination_root.mkdir(parents=True, exist_ok=True)
        target = _safe_path(destination_root, relative, create_parents=True)
        # Exclusive creation prevents overwriting an existing file.
        with source.open('rb') as reader, target.open('xb') as writer:
            shutil.copyfileobj(reader, writer)


def _artifact_row(table, columns, row, tenant, options, dry_run):
    if not options:
        return row
    original_root, container_root, source_root, destination_root = options
    row = list(row)
    if table == 'collection_artifacts':
        index = columns.index('path')
        relative = _relative_path(row[index], original_root)
        _artifact_copy(source_root, destination_root, relative, dry_run)
        row[index] = str(PurePosixPath(container_root).joinpath(*relative.parts))
    elif table == 'download_jobs' and 'file_path' in columns:
        value = row[columns.index('file_path')]
        if value:
            job_path = PurePosixPath(value)
            if job_path.is_absolute() or '..' in job_path.parts or chr(92) in value or ':' in value:
                raise ValueError(f"Invalid relative artifact path: {value}")
            relative = Path(*job_path.parts)
            if tenant:
                relative = Path('users') / str(tenant) / relative
            _artifact_copy(source_root, destination_root, relative, dry_run)
    return row


def _copy_table(source, destination, table, tenant, artifact_options=None, dry_run=False):
    target = sql.Identifier("weatherhub", table)
    columns = [row[1] for row in source.execute(f'PRAGMA table_info("{table}")')]
    target_columns = {row[0] for row in destination.execute(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_schema='weatherhub' AND table_name=%s", (table,),
    )}
    unknown = set(columns) - target_columns
    if unknown or "user_id" in columns and table in postgres.TENANT_TABLES:
        raise ValueError(f"Unexpected source columns in {table}: {sorted(unknown)}")
    tenant_table = table in postgres.TENANT_TABLES
    names = columns + (["user_id"] if tenant_table else [])
    fields = sql.SQL(',').join(map(sql.Identifier, names))
    destination.execute(sql.SQL("CREATE TEMP TABLE migration_rows (LIKE {} INCLUDING DEFAULTS) ON COMMIT DROP").format(target))
    insert_stage = sql.SQL("INSERT INTO migration_rows ({}) VALUES ({})").format(
        fields, sql.SQL(',').join(sql.Placeholder() for _ in names),
    )
    count = 0
    with closing(source.execute(f'SELECT * FROM "{table}"')) as reader:
        with destination.cursor() as writer:
            while batch := reader.fetchmany(1000):
                rows = [_artifact_row(table, columns, row, tenant, artifact_options, dry_run) for row in batch]
                writer.executemany(insert_stage, [(*row, tenant) if tenant_table else tuple(row) for row in rows])
                count += len(batch)
    keys = [row[0] for row in destination.execute(
        "SELECT a.attname FROM pg_index i "
        "JOIN pg_attribute a ON a.attrelid=i.indrelid AND a.attnum=ANY(i.indkey) "
        "WHERE i.indrelid=%s::regclass AND i.indisprimary", (f"weatherhub.{table}",),
    )]
    if not keys:
        raise ValueError(f"Missing destination primary key: {table}")
    join = sql.SQL(' AND ').join(sql.SQL('d.{0}=s.{0}').format(sql.Identifier(key)) for key in keys)
    differences = sql.SQL(' OR ').join(
        sql.SQL('d.{0} IS DISTINCT FROM s.{0}').format(sql.Identifier(name)) for name in names
    )
    if destination.execute(sql.SQL(
        "SELECT 1 FROM {} d JOIN migration_rows s ON {} WHERE {} LIMIT 1"
    ).format(target, join, differences)).fetchone():
        raise ValueError(f"Conflicting existing rows in {table} (user {tenant}); import rolled back.")
    destination.execute(sql.SQL(
        "INSERT INTO {} ({}) SELECT {} FROM migration_rows WHERE TRUE ON CONFLICT DO NOTHING"
    ).format(target, fields, fields))
    # A different unique constraint (for example username) must not silently
    # discard a source row whose primary key is absent from the destination.
    if destination.execute(sql.SQL(
        "SELECT 1 FROM migration_rows s WHERE NOT EXISTS "
        "(SELECT 1 FROM {} d WHERE {} AND NOT ({})) LIMIT 1"
    ).format(target, join, differences)).fetchone():
        raise ValueError(f"Unique-key conflict in {table}; import rolled back.")
    destination.execute("DROP TABLE migration_rows")
    return count


def migrate(data_dir: Path, *, dry_run=False, original_data_root=None,
            container_data_root=None, artifact_destination=None):
    options = (original_data_root, container_data_root, artifact_destination)
    if any(value is not None for value in options) and not all(value is not None for value in options):
        raise ValueError("All artifact mapping options are required together.")
    artifact_options = None
    if all(value is not None for value in options):
        root = PurePosixPath(container_data_root)
        if not root.is_absolute() or '..' in root.parts or chr(92) in str(root):
            raise ValueError("Container data root must be an absolute POSIX path without traversal.")
        source_root = data_dir.resolve()
        destination_root = Path(artifact_destination).resolve()
        if source_root == destination_root or source_root in destination_root.parents or destination_root in source_root.parents:
            raise ValueError("Source and artifact destination must be separate directories.")
        artifact_options = (original_data_root, root, data_dir, Path(artifact_destination))
    paths = sources(data_dir.resolve())
    if not postgres.configured():
        raise ValueError("Set DATABASE_URL before migrating.")
    counts = {}
    with postgres.pool().connection() as destination:
        # Block application writes while checking conflicts and advancing sequences.
        tables = (*SYSTEM_TABLES, *sorted(postgres.TENANT_TABLES))
        destination.execute(sql.SQL("LOCK TABLE {} IN EXCLUSIVE MODE").format(
            sql.SQL(',').join(sql.Identifier('weatherhub', name) for name in tables),
        ))
        for path, tenant in paths:
            with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as source:
                source.execute("BEGIN")
                if source.execute("PRAGMA quick_check").fetchone()[0] != 'ok':
                    raise ValueError(f"SQLite integrity check failed: {path}")
                present = {row[0] for row in source.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                unknown = present - set(tables) - {'sqlite_sequence'}
                if unknown:
                    raise ValueError(f"Unknown source tables in {path}: {sorted(unknown)}")
                for table in tables:
                    if table in present:
                        counts[f'{path.relative_to(data_dir.resolve())}:{table}'] = _copy_table(
                            source, destination, table, tenant, artifact_options, dry_run,
                        )
        # Imported explicit IDs must not collide with subsequent generated IDs.
        # Sequence changes are not transactional in PostgreSQL; do not touch
        # them during validation-only runs.
        identity_tables = () if dry_run else (
            'users', 'admin_audit_logs', 'system_notifications', 'era_usage_logs', 'download_quality_issues',
        )
        for table in identity_tables:
            sequence = destination.execute(
                "SELECT pg_get_serial_sequence(%s, 'id')", (f'weatherhub.{table}',),
            ).fetchone()[0]
            schema, name = sequence.split('.', 1)
            destination.execute(sql.SQL(
                "SELECT setval(%s::regclass, GREATEST("
                "COALESCE((SELECT MAX(id) FROM {}), 1), (SELECT last_value FROM {})), true)"
            ).format(sql.Identifier('weatherhub', table), sql.Identifier(schema, name)), (sequence,))
        if dry_run:
            destination.rollback()
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-dir', type=Path, default=Path('data'))
    parser.add_argument('--dry-run', action='store_true', help='Validate rows then roll back (schema may be initialized).')
    parser.add_argument('--original-data-root', help='Original absolute data root recorded in artifact paths (Windows or POSIX).')
    parser.add_argument('--container-data-root', help='Absolute data root recorded for the container, e.g. /app/data.')
    parser.add_argument('--artifact-destination', type=Path, help='Writable destination data directory; use /app/data in Docker.')
    args = parser.parse_args()
    counts = migrate(args.data_dir, dry_run=args.dry_run, original_data_root=args.original_data_root,
                     container_data_root=args.container_data_root, artifact_destination=args.artifact_destination)
    for name, count in counts.items():
        print(f'{name}: {count} source rows checked')
    print('Validation complete; rolled back.' if args.dry_run else 'Migration committed; source files unchanged.')


if __name__ == '__main__':
    main()
