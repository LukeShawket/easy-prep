import os
import re
import tempfile
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

import duckdb
from duckdb import DuckDBPyConnection, StatementType

from models.catalog import Relation, quote_name
from models.db_connection import DbConnection, RemoteTable
from models.db_engine import ATTACH, DUCKDB, MYSQL, POSTGRES, SQLITE
from services.database_files import DatabaseFiles
from services.server_driver import BATCH_ROWS, NewColumn, ServerDriver, on_server, open_driver
from services.server_errors import ConnectionFailed, PermissionDenied, as_server_error

SYSTEM_SCHEMAS = ("information_schema", "pg_catalog", "mysql", "performance_schema", "sys")
Check = Callable[[], None]  # called between steps, and raises to stop


def no_check():
    pass


class LiveServer:
    """A database outside the app that is connected.

    Some of its tables can be `live`: they stay on the server, and are shown and queried
    there. SQL knows the server as `alias`, as in alias.schema.table. It is only attached to
    a database of the app while that needs it, so a server that is slow or gone can never get
    in the way of the user's own tables.

    Everything here can take long, so it belongs in a background thread.
    """

    MAX_LIVE = 10

    def __init__(self, connection: DbConnection, alias: str, password: str):
        self.connection = connection
        self.alias = alias
        self._password = password
        self.db: DuckDBPyConnection = duckdb.connect()  # reads the live tables
        self.tables: list[RemoteTable] = []
        self.schemas: list[str] = []  # that a new table can go into
        self.can_write = True  # False if the account surely can't change anything
        self.live: dict[RemoteTable, list[tuple[str, str]]] = {}  # with (column, type)
        try:
            with self._explained():
                self._open()
                self._read_tables()
        except BaseException:
            self.close()
            raise

    @property
    def name(self) -> str:
        return self.connection.name

    @property
    def room(self) -> int:
        """How many more tables can be live."""
        return self.MAX_LIVE - len(self.live)

    def relation(self, table: RemoteTable) -> Relation:
        return Relation(self.alias, table.schema, table.name)

    def table_of(self, relation: Relation) -> RemoteTable | None:
        return next((table for table in self.live if self.relation(table) == relation), None)

    def is_named_in(self, sql: str) -> bool:
        return re.search(rf"(?i)\b{re.escape(self.alias)}\b", sql) is not None

    def find(self, schema: str, name: str) -> RemoteTable:
        for table in self.tables:
            if table[:2] == (schema, name):
                return table
        raise ConnectionFailed(f'There is no table {schema}.{name} on "{self.name}" any more.')

    @contextmanager
    def _explained(self) -> Iterator[None]:
        """Turns whatever goes wrong on the server into an error for the user."""
        try:
            yield
        except (InterruptedError, ConnectionFailed, duckdb.InterruptException):
            raise
        except Exception as e:  # every driver has errors of its own
            error = as_server_error(e, self.name, self._password)
            if isinstance(error, PermissionDenied) and not self.can_write:
                error = PermissionDenied(
                    f'Your account can only read from "{self.name}", so this can\'t be done there.'
                )
            raise error from None

    # --- Live tables ---

    def add_live(self, keys: list[tuple[str, str]]) -> list[RemoteTable]:
        """Make tables live. Raises ConnectionFailed if there would be too many of them."""
        tables = [self.find(*key) for key in keys]
        new = [table for table in tables if table not in self.live]
        if len(new) > self.room:
            raise ConnectionFailed(
                f'At most {self.MAX_LIVE} tables of "{self.name}" can be live at a time. '
                "Remove some from the list first."
            )
        for table in new:
            with self._explained():
                self.live[table] = self._columns(table)
        return tables

    def remove_live(self, table: RemoteTable):
        self.live.pop(table, None)

    def reload(self):
        """Look at the server again, after its tables may have changed."""
        with self._explained():
            self._forget_catalog()
            self._read_tables()
            known = {table[:2]: table for table in self.tables}
            live = [known[table[:2]] for table in self.live if table[:2] in known]
            self.live = {table: self._columns(table) for table in live}

    # --- What differs between the ways to reach a server ---

    def _open(self):
        raise NotImplementedError

    def _read_tables(self):
        raise NotImplementedError

    def _forget_catalog(self):
        """Drop what is remembered about the server's tables."""

    def _columns(self, table: RemoteTable) -> list[tuple[str, str]]:
        raise NotImplementedError

    def prepare(self, table: RemoteTable, check: Check = no_check):
        """Get the rows that a live table has now, if `db` can't read them by itself."""

    @contextmanager
    def attached_to(
        self, db: DuckDBPyConnection, sql: str = "", check: Check = no_check
    ) -> Iterator[None]:
        """Make the server's tables available in a database of the app, for some SQL."""
        raise NotImplementedError
        yield

    def run_there(self, db: DuckDBPyConnection, statement, check: Check) -> tuple[bool, int | None]:
        """Run a statement on the server, if that is where it belongs and DuckDB can't do it.

        Returns whether it did, and how many rows that changed.
        """
        return False, None

    def copy_to(
        self, db: DuckDBPyConnection, table: RemoteTable, target: Relation, check: Check
    ):
        """Copy a table of the server into a database of the app that it is attached to."""
        raise NotImplementedError

    def save(
        self, db: DuckDBPyConnection, source: str, schema: str, name: str, check: Check = no_check
    ):
        """Make a new table on the server, with the rows of a table or view of `db`."""
        raise NotImplementedError

    def interrupt(self):
        try:
            self.db.interrupt()
        except duckdb.ConnectionException:
            pass  # it was closed meanwhile

    def close(self):
        self.db.close()


def _is_in_transaction(db: DuckDBPyConnection) -> bool:
    try:
        first, second = (db.execute("SELECT txid_current()").fetchall() for _ in range(2))
    except duckdb.Error:  # one that failed
        return True
    return first == second  # otherwise every statement has one of its own


@contextmanager
def _lent(db: DuckDBPyConnection, alias: str, attach: Callable[[], None]) -> Iterator[None]:
    """Attach something for a while, and detach it whatever the SQL in between did."""
    if _is_in_transaction(db):  # it is the user's to end
        raise ConnectionFailed(
            "A transaction is still open in your database. Run COMMIT or ROLLBACK first, "
            "then use the server."
        )
    home = db.execute("SELECT current_database(), current_schema()").fetchall()[0]
    attach()
    try:
        yield
    finally:
        detach = f"DETACH DATABASE IF EXISTS {quote_name(alias)}"
        try:
            if db.execute("SELECT current_database()").fetchall()[0][0] == alias:
                db.execute(f"USE {quote_name(*home)}")
            db.execute(detach)
        except duckdb.Error:  # the script left a transaction open, or it failed in one
            db.execute("ROLLBACK")
            db.execute(f"USE {quote_name(*home)}")
            db.execute(detach)
            raise ConnectionFailed(
                "The script began a transaction and didn't end it, so its changes were taken "
                "back. A script that uses a server has to COMMIT by itself."
            ) from None


class AttachedServer(LiveServer):
    """A server or file that DuckDB reads and writes by itself."""

    TIMEOUT = 10  # seconds that a server has to answer
    _SECRET = "_easy_prep_live_login"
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
    # Schemas, whether tables can be made there, and whether rows of any table can be changed
    _POSTGRES_RIGHTS = (
        "SELECT n.nspname::text AS s, "
        "has_schema_privilege(n.oid, 'CREATE') AND NOT pg_is_in_recovery() AS c, "
        "NOT pg_is_in_recovery() AND EXISTS (SELECT 1 FROM pg_catalog.pg_class t "
        "WHERE t.relnamespace = n.oid AND t.relkind IN ('r', 'p', 'v', 'f') "
        "AND has_table_privilege(t.oid, 'INSERT, UPDATE, DELETE')) AS w "
        "FROM pg_catalog.pg_namespace n "
        "WHERE n.nspname !~ '^pg_' AND has_schema_privilege(n.oid, 'USAGE')"
    )
    _MYSQL_RIGHTS = (
        "SELECT privilege_type AS p FROM information_schema.user_privileges "
        "UNION SELECT privilege_type FROM information_schema.schema_privileges "
        "UNION SELECT privilege_type FROM information_schema.table_privileges "
        "UNION SELECT privilege_type FROM information_schema.column_privileges"
    )
    _MYSQL_SCHEMAS = "SELECT schema_name AS s FROM information_schema.schemata"
    _CHANGES = {"INSERT", "UPDATE", "DELETE", "CREATE", "ALTER", "DROP"}

    @property
    def _is_file(self) -> bool:
        return self.connection.kind in (SQLITE, DUCKDB)

    def _open(self):
        self._attach(self.db)
        self.can_write = self._read_rights()
        if not self.can_write:  # then nothing even tries
            self._forget_catalog()

    def _attach(self, db: DuckDBPyConnection):
        kind = self.connection.kind
        if kind != DUCKDB:
            self.load_extension(db, kind)
        access = "" if self.can_write else ", READ_ONLY"
        target = f"AS {quote_name(self.alias)} (TYPE {kind}{access}"
        if self._is_file:
            path = Path(self.connection.path)
            if not path.is_file():
                raise ConnectionFailed(f"There is no file {path}")
            db.execute(f"ATTACH {_text(str(path))} {target})")
            return
        # A secret keeps the password out of the statement, and so out of error messages
        c = self.connection
        login = {
            "HOST": _text(c.host), "PORT": int(c.port), "USER": _text(c.user),
            "PASSWORD": _text(self._password), "DATABASE": _text(c.database),
        }  # fmt: skip
        options = ", ".join(f"{key} {value}" for key, value in login.items())
        secret = quote_name(self._SECRET)
        db.execute(f"CREATE OR REPLACE TEMPORARY SECRET {secret} (TYPE {kind}, {options})")
        try:
            db.execute(f"ATTACH 'connect_timeout={self.TIMEOUT}' {target}, SECRET {secret})")
        finally:
            db.execute(f"DROP TEMPORARY SECRET IF EXISTS {secret}")

    @staticmethod
    def load_extension(db: DuckDBPyConnection, kind: str):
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

    def _forget_catalog(self):
        self.db.execute(f"DETACH DATABASE IF EXISTS {quote_name(self.alias)}")
        self._attach(self.db)

    def _ask(self, query: str) -> list[tuple]:
        """Rows of a query in the server's own SQL."""
        kind = self.connection.kind
        return self.db.execute(
            f"SELECT * FROM {kind}_query({_text(self.alias)}, {_text(query)})"
        ).fetchall()

    def _read_rights(self) -> bool:
        """Whether the account may change anything. If in doubt, the server will say so."""
        if self._is_file:
            path = self.connection.path
            return os.access(path, os.W_OK) and os.access(Path(path).resolve().parent, os.W_OK)
        try:
            if self.connection.kind == POSTGRES:
                rights = self._ask(self._POSTGRES_RIGHTS)
                self.schemas = [s for s, can_create, _ in rights if can_create and _is_users(s)]
                return any(can_create or can_change for _, can_create, can_change in rights)
            self.schemas = [s for (s,) in self._ask(self._MYSQL_SCHEMAS) if _is_users(s)]
            if self._CHANGES & {right.upper() for (right,) in self._ask(self._MYSQL_RIGHTS)}:
                return True
            # What a role allows isn't listed above
            return bool(self._ask("SELECT role_name FROM information_schema.applicable_roles"))
        except duckdb.Error:
            return True

    def _read_tables(self):
        kind = self.connection.kind
        if self._is_file:
            rows = self.db.execute(
                "SELECT table_schema, table_name, table_type = 'VIEW' "
                "FROM information_schema.tables WHERE table_catalog = ?",
                [self.alias],
            ).fetchall()
            self.schemas = [
                s
                for (s,) in self.db.execute(
                    "SELECT schema_name FROM duckdb_schemas() WHERE database_name = ?", [self.alias]
                ).fetchall()
                if _is_users(s)
            ]
        else:
            rows = self._ask(self._MYSQL_TABLES if kind == MYSQL else self._POSTGRES_TABLES)
        self.tables = [RemoteTable(s, name, bool(v)) for s, name, v in rows if _is_users(s)]
        if not self.can_write:
            self.schemas = []

    def _columns(self, table: RemoteTable) -> list[tuple[str, str]]:
        rows = self.db.execute(f"DESCRIBE {self.relation(table).sql_ref}").fetchall()
        return [(row[0], row[1]) for row in rows]

    @contextmanager
    def attached_to(self, db, sql="", check=no_check):
        with self._explained():
            is_moved = self.connection.kind == DUCKDB  # its file can only be open once
            if is_moved:
                self.db.execute(f"DETACH DATABASE IF EXISTS {quote_name(self.alias)}")
            try:
                with _lent(db, self.alias, lambda: self._attach(db)):
                    yield
            finally:
                if is_moved:
                    self._attach(self.db)

    def copy_to(self, db, table, target, check):
        check()
        with self._explained():
            source = self.relation(table).sql_ref
            db.execute(f"CREATE TABLE {target.sql_ref} AS SELECT * FROM {source}")

    def save(self, db, source, schema, name, check=no_check):
        with self.attached_to(db):
            check()
            target = Relation(self.alias, schema, name)
            columns = db.execute(f"DESCRIBE SELECT * FROM {source}").fetchall()
            select = ", ".join(self._fitting(column[0], column[1]) for column in columns)
            db.execute(f"CREATE TABLE {target.sql_ref} AS SELECT {select} FROM {source}")

    def _fitting(self, column: str, kind: str) -> str:
        """A column in a type that the server has too."""
        name, wanted = quote_name(column), None
        if self.connection.kind in (POSTGRES, MYSQL):
            if kind in ("HUGEINT", "UHUGEINT", "UBIGINT"):  # such as the sum of a column
                wanted = "DECIMAL(38,0)"
            elif kind.endswith("]") or kind.startswith(("STRUCT", "MAP", "UNION")):
                wanted = "VARCHAR"
        return f"CAST({name} AS {wanted}) AS {name}" if wanted else name


class DriverServer(LiveServer):
    """A server that DuckDB can't reach, so a driver does.

    Its live tables are read whole, again and again: whenever one is opened, and for every
    script that uses it. The rows go to a file in between, not into memory. Statements that
    change something on the server are sent there as they are.
    """

    _COPY = "_easy_prep_batch"
    # What a statement changes comes right after these words
    _TARGET = (
        r"(?is)^(?:\s|--[^\n]*\n|/\*.*?\*/)*(?:INSERT\s+(?:OR\s+\w+\s+)?INTO|UPDATE|DELETE\s+FROM"
        r"|MERGE\s+INTO|TRUNCATE(?:\s+TABLE)?|(?:CREATE|ALTER|DROP)\s+(?:OR\s+REPLACE\s+)?"
        r"(?:UNIQUE\s+)?(?:TABLE|VIEW|SCHEMA|INDEX)(?:\s+IF(?:\s+NOT)?\s+EXISTS)?)\s+\"?{alias}\"?\s*\."
    )

    def __init__(self, connection: DbConnection, alias: str, password: str):
        self._folder = Path(tempfile.mkdtemp(prefix="easy_prep_live_"))
        self._path = self._folder / "rows.duckdb"
        self._driver: ServerDriver | None = None
        self._is_interrupted = False
        super().__init__(connection, alias, password)

    def _open(self):
        self._driver = open_driver(self.connection, self._password)
        self._attach(self.db)

    def _attach(self, db: DuckDBPyConnection, options: str = ""):
        db.execute(f"ATTACH {_text(str(self._path))} AS {quote_name(self.alias)} {options}")

    def _read_tables(self):
        self.tables = self._driver.tables()
        self.schemas = self._driver.schemas()

    def _columns(self, table: RemoteTable) -> list[tuple[str, str]]:
        self._fetch(table, no_check, only_columns=True)
        rows = self.db.execute(f"DESCRIBE {self.relation(table).sql_ref}").fetchall()
        return [(row[0], row[1]) for row in rows]

    def _fetch(self, table: RemoteTable, check: Check, only_columns: bool = False):
        self.db.execute(
            f"CREATE SCHEMA IF NOT EXISTS {quote_name(self.alias, table.schema)}"
        )
        self._write(self.db, table, self.relation(table).sql_ref, check, only_columns)

    def _write(self, db, table: RemoteTable, ref: str, check: Check, only_columns: bool = False):
        """Copy the server's rows into a new table, batch by batch."""
        self._is_interrupted = False
        batches = self._driver.read(table.schema, table.name)
        start = "CREATE OR REPLACE TABLE {0} AS"
        try:
            for batch in batches:
                check()
                if self._is_interrupted:
                    raise InterruptedError("stopped")
                db.register(self._COPY, batch)
                try:
                    db.execute(f"{start.format(ref)} SELECT * FROM {self._COPY}")
                finally:
                    db.unregister(self._COPY)
                if only_columns:
                    return
                start = "INSERT INTO {0}"
        finally:
            batches.close()

    def prepare(self, table, check=no_check):
        with self._explained():
            self._fetch(table, check)
            self.live[table] = [
                (row[0], row[1])
                for row in self.db.execute(f"DESCRIBE {self.relation(table).sql_ref}").fetchall()
            ]

    @contextmanager
    def attached_to(self, db, sql="", check=no_check):
        alias = quote_name(self.alias)
        words = {word.lower() for word in re.findall(r"\w+", sql)}
        needed = [t for t in self.live if set(re.findall(r"\w+", t.name.lower())) <= words]
        self._needed = needed
        with self._explained():
            for table in needed:
                self._fetch(table, check)
            self.db.execute(f"DETACH DATABASE IF EXISTS {alias}")  # it can only be open once
            try:
                # What DuckDB would change in there would never reach the server
                with _lent(db, self.alias, lambda: self._attach(db, "(READ_ONLY)")):
                    yield
            finally:
                self._attach(self.db)

    def run_there(self, db, statement, check):
        text = statement.query
        if statement.type == StatementType.SELECT or not re.match(
            self._TARGET.replace("{alias}", re.escape(self.alias)), text
        ):
            return False, None
        with self._explained():
            sql = on_server(text.strip().rstrip(";"), self.alias, self._driver.quote)
            count = self._driver.execute(sql)
            # What comes next in the script has to see it
            alias = quote_name(self.alias)
            db.execute(f"DETACH DATABASE IF EXISTS {alias}")
            self._attach(self.db)
            try:
                known = {table[:2] for table in self._driver.tables()}
                for table in self._needed:
                    if table[:2] in known:
                        self._fetch(table, check)
            finally:
                self.db.execute(f"DETACH DATABASE IF EXISTS {alias}")
                self._attach(db, "(READ_ONLY)")
        return True, count

    def copy_to(self, db, table, target, check):
        with self._explained():
            try:
                self._write(db, table, target.sql_ref, check)
            except BaseException:  # half a table is worse than none
                db.execute(f"DROP TABLE IF EXISTS {target.sql_ref}")
                raise

    _KNOWN = {
        "TINYINT": "INTEGER", "SMALLINT": "INTEGER", "UTINYINT": "INTEGER",
        "USMALLINT": "INTEGER", "INTEGER": "INTEGER", "UINTEGER": "BIGINT", "BIGINT": "BIGINT",
        "HUGEINT": "DECIMAL(38,0)", "UBIGINT": "DECIMAL(38,0)", "FLOAT": "DOUBLE",
        "DOUBLE": "DOUBLE", "BOOLEAN": "BOOLEAN", "DATE": "DATE", "TIME": "TIME", "BLOB": "BLOB",
        "TIMESTAMP": "TIMESTAMP", "TIMESTAMP_S": "TIMESTAMP", "TIMESTAMP_MS": "TIMESTAMP",
        "TIMESTAMP_NS": "TIMESTAMP", "TIMESTAMP WITH TIME ZONE": "TIMESTAMP",
    }  # fmt: skip

    def save(self, db, source, schema, name, check=no_check):
        with self._explained():
            described = db.execute(f"DESCRIBE SELECT * FROM {source}").fetchall()
            types = [
                kind if kind.startswith("DECIMAL(") and kind.endswith(")") else
                self._KNOWN.get(kind, "VARCHAR")
                for _, kind, *_ in described
            ]  # fmt: skip
            casts = [
                f"CAST({quote_name(row[0])} AS {kind})" for row, kind in zip(described, types)
            ]
            lengths = db.execute(
                "SELECT "
                + ", ".join(
                    f"max(length({cast}))" if kind == "VARCHAR" else "0"
                    for cast, kind in zip(casts, types)
                )
                + f" FROM {source}"
            ).fetchall()[0]
            columns = [
                NewColumn(row[0], kind, length or 0)
                for row, kind, length in zip(described, types, lengths)
            ]
            rows = db.execute(f"SELECT {', '.join(casts)} FROM {source}")

            def batches():
                while batch := rows.fetchmany(BATCH_ROWS):
                    check()
                    yield batch

            self._driver.create(schema, name, columns, batches())

    def interrupt(self):
        self._is_interrupted = True
        super().interrupt()

    def close(self):
        try:
            if self._driver is not None:
                self._driver.close()
        except Exception:  # it may be gone already
            pass
        finally:
            super().close()
            DatabaseFiles.delete_folder(self._folder)


def _is_users(schema: str) -> bool:
    return schema.lower() not in SYSTEM_SCHEMAS


def _text(value: str) -> str:
    """SQL literal."""
    return "'" + value.replace("'", "''") + "'"


def open_server(connection: DbConnection, alias: str, password: str) -> LiveServer:
    is_attached = connection.engine.access == ATTACH
    return (AttachedServer if is_attached else DriverServer)(connection, alias, password)
