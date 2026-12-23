from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict
from pathlib import Path
from threading import Lock

import duckdb
from duckdb import DuckDBPyConnection

from models.catalog import quote_name
from models.db_connection import MYSQL, POSTGRES, SQLITE, DbConnection, RemoteTable
from services.json_store import JsonStore
from services.password_store import PasswordStore
from services.sql_errors import short_error


class ConnectionFailed(Exception):
    """A database outside the app can't be used. The message never has a password in it."""


class DbConnector:
    """Remembers databases outside the app, and reads from them through DuckDB.

    They are only ever attached as READ_ONLY. Everything that talks to a server can take
    long, so it belongs in a background thread.
    """

    TIMEOUT = 10  # seconds that a server has to answer
    _ALIAS = "_easy_prep_live"
    _SECRET = "_easy_prep_live_login"
    _SYSTEM_SCHEMAS = ("information_schema", "pg_catalog", "mysql", "performance_schema", "sys")
    # Asked from the server itself, since DuckDB doesn't tell views from tables there
    _POSTGRES_TABLES = (
        "SELECT n.nspname::text AS s, c.relname::text AS t, c.relkind IN ('v', 'm') AS v "
        "FROM pg_catalog.pg_class c JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace "
        "WHERE c.relkind IN ('r', 'p', 'v', 'm', 'f') AND NOT c.relispartition "
        "AND n.nspname !~ '^pg_' AND has_schema_privilege(n.oid, 'USAGE')"
    )
    _MYSQL_TABLES = (
        "SELECT table_schema AS s, table_name AS t, table_type LIKE '%VIEW' AS v "
        "FROM information_schema.tables"
    )

    def __init__(self, path: Path | None = None, passwords: PasswordStore | None = None):
        self.path = path or Path.home() / ".easyprep" / "connections.json"
        self.passwords = passwords or PasswordStore()
        self._open: dict[str, tuple[DuckDBPyConnection, list[RemoteTable]]] = {}
        self._lock = Lock()  # for connecting: the window may have been closed and opened again
        saved = JsonStore.read(self.path).get("connections")
        found = map(DbConnection.from_saved, saved if isinstance(saved, list) else [])
        self.connections = [connection for connection in found if connection is not None]

    # --- The list of connections ---

    def save(self, connection: DbConnection, password: str | None = None) -> bool:
        """Add a connection, or change the one with its id. None leaves the password as it is.

        Returns False if the password can only be kept until the app closes.
        """
        self.disconnect(connection)
        ids = [other.id for other in self.connections]
        if connection.id in ids:
            self.connections[ids.index(connection.id)] = connection
        else:
            self.connections.append(connection)
        self._write()
        return password is None or self.passwords.save(connection.id, password)

    def remove(self, connection: DbConnection):
        self.disconnect(connection)
        self.connections = [other for other in self.connections if other.id != connection.id]
        self._write()
        self.passwords.delete(connection.id)

    def _write(self):
        if not JsonStore.write(self.path, {"connections": [asdict(c) for c in self.connections]}):
            raise ConnectionFailed(f"{self.path} could not be written")

    # --- Connecting ---

    def test(self, connection: DbConnection, password: str | None = None) -> int:
        """Try a connection without keeping it open. Returns how many tables it has."""
        if password is None:
            password = self.passwords.get(connection.id)
        with duckdb.connect() as db, self._attached(db, connection, password):
            return len(self._list_tables(db, connection))

    def connect(self, connection: DbConnection) -> list[RemoteTable]:
        """Connect, and list every table and view that isn't the server's own."""
        with self._lock:
            self.disconnect(connection)
            db = duckdb.connect()
            try:
                self._attach(db, connection, self.passwords.get(connection.id))
                tables = self._list_tables(db, connection)
            except BaseException:
                db.close()
                raise
            self._open[connection.id] = db, tables
            return tables

    def disconnect(self, connection: DbConnection):
        db, _ = self._open.pop(connection.id, (None, None))
        if db is not None:
            db.close()

    def tables(self, connection: DbConnection) -> list[RemoteTable] | None:
        """What connect() found, None if it isn't connected."""
        return self._open[connection.id][1] if connection.id in self._open else None

    def close(self):
        for db, _ in self._open.values():
            db.close()
        self._open.clear()

    # --- Reading ---

    @contextmanager
    def attached_to(self, db: DuckDBPyConnection, connection: DbConnection) -> Iterator[str]:
        """Attach the database to one of the app's own for a moment. Gives its name in there."""
        with self._attached(db, connection, self.passwords.get(connection.id)):
            yield self._ALIAS

    @contextmanager
    def _attached(self, db: DuckDBPyConnection, connection: DbConnection, password: str):
        self._attach(db, connection, password)
        try:
            yield
        finally:
            db.execute(f"DETACH DATABASE IF EXISTS {quote_name(self._ALIAS)}")

    @classmethod
    def _attach(cls, db: DuckDBPyConnection, connection: DbConnection, password: str):
        """Attach a database, always as READ_ONLY."""
        kind = connection.kind
        cls._load_extension(db, kind)
        target = f"AS {quote_name(cls._ALIAS)} (TYPE {kind}, READ_ONLY"
        try:
            if kind == SQLITE:
                if not Path(connection.path).is_file():
                    raise ConnectionFailed(f"There is no file {connection.path}")
                db.execute(f"ATTACH {cls._text(connection.path)} {target})")
                return
            # A secret keeps the password out of the statement, and so out of error messages
            login = {
                "HOST": cls._text(connection.host),
                "PORT": int(connection.port),
                "USER": cls._text(connection.user),
                "PASSWORD": cls._text(password),
                "DATABASE": cls._text(connection.database),
            }
            options = ", ".join(f"{key} {value}" for key, value in login.items())
            secret = quote_name(cls._SECRET)
            db.execute(f"CREATE OR REPLACE TEMPORARY SECRET {secret} (TYPE {kind}, {options})")
            try:
                timeout = f"connect_timeout={cls.TIMEOUT}"
                db.execute(f"ATTACH '{timeout}' {target}, SECRET {secret})")
            finally:
                db.execute(f"DROP TEMPORARY SECRET IF EXISTS {secret}")
        except duckdb.Error as e:
            raise ConnectionFailed(cls.explain(e, password)) from None

    @staticmethod
    def _load_extension(db: DuckDBPyConnection, kind: str):
        try:
            db.execute(f"LOAD {kind}")
            return
        except duckdb.Error:
            pass  # not on this computer yet
        try:
            db.execute(f"INSTALL {kind}")
            db.execute(f"LOAD {kind}")
        except duckdb.Error as e:
            raise ConnectionFailed(
                f"DuckDB needs its {kind} extension for this, and could not download it. That is "
                f"only needed once. Check your internet connection. ({str(e).splitlines()[0]})"
            ) from None

    @classmethod
    def _list_tables(cls, db: DuckDBPyConnection, connection: DbConnection) -> list[RemoteTable]:
        if connection.kind == SQLITE:
            sql = (
                "SELECT table_schema, table_name, table_type = 'VIEW' "
                f"FROM information_schema.tables WHERE table_catalog = '{cls._ALIAS}'"
            )
        else:
            ask, query = {
                POSTGRES: ("postgres_query", cls._POSTGRES_TABLES),
                MYSQL: ("mysql_query", cls._MYSQL_TABLES),
            }[connection.kind]
            sql = f"SELECT s, t, v FROM {ask}('{cls._ALIAS}', {cls._text(query)})"
        try:
            rows = db.execute(sql).fetchall()
        except duckdb.Error as e:
            raise ConnectionFailed(cls.explain(e)) from None
        return [
            RemoteTable(schema, name, bool(is_view))
            for schema, name, is_view in rows
            if schema.lower() not in cls._SYSTEM_SCHEMAS
        ]

    @staticmethod
    def explain(error: Exception, password: str = "") -> str:
        """What went wrong, without what DuckDB says about its own parameters."""
        text = short_error(error)
        for start in ("Unable to connect to Postgres at ", "Failed to connect to MySQL database with "):
            if start in text:
                text = text.split(start, 1)[1].split('": ' if '": ' in text else ": ", 1)[-1]
        return text.replace(password, "***") if len(password) > 3 else text

    @staticmethod
    def _text(value: str) -> str:
        """SQL literal."""
        return "'" + value.replace("'", "''") + "'"
