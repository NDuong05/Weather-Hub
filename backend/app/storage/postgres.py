"""PostgreSQL sessions for the repository SQL shared with the SQLite backend."""
from contextlib import contextmanager
from pathlib import Path
import re
from threading import Lock

from psycopg_pool import ConnectionPool

from backend.app.core.config import get_settings


TENANT_TABLES = frozenset("""
    collections collection_variables collection_observations collection_artifacts
    collection_quality_issues collection_grids climate_points climate_locations
    climate_areas download_jobs download_quality_issues synchronization_states
""".split())
_pools = {}
_lock = Lock()


def configured():
    database_url = get_settings().database_url
    if database_url is None or not database_url.get_secret_value().strip():
        raise ValueError("DATABASE_URL is required and must use PostgreSQL")
    if not database_url.get_secret_value().startswith(("postgresql://", "postgres://")):
        raise ValueError("DATABASE_URL must use PostgreSQL")
    return True


def storage_exists(path):
    return configured()


def tenant_for_path(path):
    directory = Path(path).parent
    if directory.name == "cache" and directory.parent.parent.name == "users":
        return int(directory.parent.name)
    return 0


def pool():
    configured()
    url = get_settings().database_url.get_secret_value()
    if not url.startswith(("postgresql://", "postgres://")):
        raise ValueError("DATABASE_URL must use PostgreSQL")
    with _lock:
        if url not in _pools:
            result = ConnectionPool(url, min_size=0, max_size=10, timeout=10, open=True)
            try:
                with result.connection() as conn:
                    conn.execute("SELECT pg_advisory_xact_lock(765304012)")
                    if not conn.execute("SELECT to_regclass('weatherhub.users')").fetchone()[0]:
                        if not conn.execute("SELECT 1 FROM pg_roles WHERE rolname='weatherhub_runtime'").fetchone():
                            conn.execute("CREATE ROLE weatherhub_runtime NOLOGIN NOSUPERUSER NOBYPASSRLS")
                        conn.execute("GRANT weatherhub_runtime TO CURRENT_USER")
                        conn.execute(Path(__file__).with_name("postgres_schema.sql").read_text(encoding="utf-8"))
                    conn.execute(Path(__file__).with_name("google_auth_schema.sql").read_text(encoding="utf-8"))
                    conn.execute(Path(__file__).with_name("notifications_schema.sql").read_text(encoding="utf-8"))
                    conn.execute(Path(__file__).with_name("user_features_schema.sql").read_text(encoding="utf-8"))
            except Exception:
                result.close()
                raise
            _pools[url] = result
        return _pools[url]


def rows(cursor):
    fields = {col.name: i for i, col in enumerate(cursor.description or ())}

    class Record(tuple):
        def keys(self):
            return fields.keys()

        def __getitem__(self, key):
            return super().__getitem__(fields[key] if isinstance(key, str) else key)

    return Record


class RepositorySession:
    def __init__(self, connection, tenant):
        self.connection = connection
        self.tenant = tenant

    def _statement(self, query):
        query = query.strip().replace("main.download_jobs", "weatherhub.download_jobs")
        if query == "BEGIN IMMEDIATE":
            return "SELECT pg_advisory_xact_lock(72115, %s)", (self.tenant,)
        if "sqlite_master" in query:
            query = query.replace("weatherhub.sqlite_master", "sqlite_master").replace("main.sqlite_master", "sqlite_master").replace(
                "sqlite_master", "(SELECT tablename AS name, 'table' AS type FROM pg_tables WHERE schemaname='weatherhub') AS catalog")
        if query.startswith("PRAGMA ") and "table_info(" in query:
            name = query.split("(")[1].split(")")[0]
            return ("SELECT ordinal_position, column_name AS name FROM information_schema.columns "
                    "WHERE table_schema='weatherhub' AND table_name=%s ORDER BY ordinal_position", (name,))
        query = query.replace("INSERT OR IGNORE INTO", "INSERT INTO", 1) + (
            " ON CONFLICT DO NOTHING" if query.startswith("INSERT OR IGNORE INTO") else "")
        if query.startswith("INSERT OR REPLACE INTO collection_quality_issues"):
            query = query.replace("INSERT OR REPLACE", "INSERT") + (
                " ON CONFLICT(collection_id,ordinal) DO UPDATE SET payload=excluded.payload")
        table = re.match(r"INSERT INTO\s+(\w+)", query, re.I)
        if table and table[1] in TENANT_TABLES:
            query = re.sub(r"ON CONFLICT\s*\(", "ON CONFLICT(user_id,", query, flags=re.I)
        query = re.sub(r"json_extract\(metadata,\s*'\$\.(\w+)'\)", r"(metadata::jsonb->>'\1')", query)
        query = query.replace("json_group_array(variable)", "COALESCE(json_agg(variable)::text,'[]')")
        query = query.replace("error IS NOT :pending", "error IS DISTINCT FROM :pending")
        query = query.replace("rowid DESC", "id DESC")
        query = re.sub(r"\bLIMIT\s+\?", "LIMIT NULLIF(?, -1)", query, flags=re.I)
        query = query.replace(
            "COALESCE(excluded.last_synced_date, last_synced_date)",
            "COALESCE(excluded.last_synced_date, synchronization_states.last_synced_date)",
        )
        query = re.sub(r"(?<!:):(day|week|now|pending|user_id|limit|read_at|notification_id)\b", r"%(\1)s", query)
        return query.replace("?", "%s"), None

    def execute(self, query, args=()):
        query = query.replace(
            "? IS NULL OR password_hash = ?", "CAST(? AS TEXT) IS NULL OR password_hash = ?",
        )
        statement, override = self._statement(query.replace("? IS NULL", "CAST(? AS BIGINT) IS NULL"))
        if isinstance(args, tuple):
            args = tuple(int(v) if isinstance(v, bool) else v for v in args)
        return self.connection.execute(statement, override if override is not None else args or None)

    def executemany(self, query, records):
        statement, _ = self._statement(query)
        cur = self.connection.cursor()
        cur.executemany(statement, records)
        return cur


@contextmanager
def session(path, *, read_only=False):
    tenant = tenant_for_path(path)
    with pool().connection() as conn:
        if read_only:
            conn.execute("SET TRANSACTION READ ONLY")
        conn.execute("SET LOCAL ROLE weatherhub_runtime")
        conn.execute("SET LOCAL search_path TO weatherhub, public, pg_catalog")
        conn.execute("SELECT set_config('weatherhub.user_id', %s, true)", (str(tenant),))
        previous = conn.row_factory
        conn.row_factory = rows
        try:
            yield RepositorySession(conn, tenant)
        finally:
            conn.row_factory = previous
