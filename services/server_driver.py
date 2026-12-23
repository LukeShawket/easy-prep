"""Databases that DuckDB can't read by itself, through a Python or ODBC driver."""

import re
from collections.abc import Callable, Iterator
from decimal import Decimal
from typing import Any, NamedTuple

import pyarrow as pa

from models.db_connection import DbConnection, RemoteTable
from models.db_engine import INFORMIX, MSSQL, ODBC_DRIVER, ORACLE, SNOWFLAKE, URI
from services.driver_info import DriverInfo
from services.server_errors import ConnectionFailed

BATCH_ROWS = 5_000
TIMEOUT = 10  # seconds that a server has to answer


class NewColumn(NamedTuple):
    """A column of a table to make on a server."""

    name: str
    type: str  # of DuckDB, such as DECIMAL(10,2)
    length: int = 0  # of the longest text in it


class ServerDriver:
    """One open connection, for one thread at a time."""

    def tables(self) -> list[RemoteTable]:
        raise NotImplementedError

    def schemas(self) -> list[str]:
        raise NotImplementedError

    def read(self, schema: str, table: str) -> Iterator[pa.Table]:
        """Every row, in batches. The first one always comes, even if it has no rows."""
        raise NotImplementedError

    def execute(self, sql: str) -> int | None:
        """Run a statement in the server's own SQL. Returns how many rows it changed."""
        raise NotImplementedError

    def quote(self, name: str) -> str:
        raise NotImplementedError

    def create(self, schema: str, table: str, columns: list[NewColumn], rows: Iterator[list]):
        """Make a table and fill it. If that fails, there is no table."""
        raise NotImplementedError

    def close(self):
        raise NotImplementedError


def to_arrow(names: list[str], types: list[pa.DataType], rows: list) -> pa.Table:
    """Rows as a driver gives them, as a table with fixed types."""
    columns = list(zip(*rows)) if rows else [()] * len(names)
    arrays = []
    for name, kind, values in zip(names, types, columns):
        try:
            arrays.append(pa.array([_fit(value, kind) for value in values], kind))
        except (pa.ArrowException, OverflowError, TypeError, ValueError) as e:
            raise ConnectionFailed(f'The column "{name}" has a value that can\'t be read: {e}') from None
    return pa.Table.from_arrays(arrays, names=names)


def _fit(value: Any, kind: pa.DataType):
    if value is None:
        return None
    if pa.types.is_string(kind):
        return value if isinstance(value, str) else str(value)
    if pa.types.is_floating(kind):
        return float(value)
    if pa.types.is_integer(kind):
        return int(value)
    if pa.types.is_boolean(kind):
        return bool(value)
    if pa.types.is_decimal(kind) and not isinstance(value, Decimal):
        return Decimal(str(value))
    return bytes(value) if pa.types.is_binary(kind) else value


def decimal_type(precision: int | None, scale: int | None) -> pa.DataType:
    """Without a fixed size, such as Oracle's NUMBER, only a float holds every value."""
    if precision and scale is not None and 0 <= scale <= precision <= 38:
        return pa.decimal128(precision, scale)
    return pa.float64()


class SqlAlchemyDriver(ServerDriver):
    # Schemas that belong to the server itself
    _SYSTEM = {
        "information_schema", "pg_catalog", "sys", "system", "guest", "mysql",
        "performance_schema", "xdb", "ctxsys", "mdsys", "outln", "dbsnmp", "audsys", "wmsys",
        "gsmadmin_internal", "ordsys", "orddata", "olapsys", "lbacsys", "dvsys", "ojvmsys",
    }  # fmt: skip

    def __init__(self, connection: DbConnection, password: str):
        import sqlalchemy as sa

        self._sa = sa
        try:
            url = self._url(connection, password)
            extra = self._timeout(url)
            # A connection that the server dropped meanwhile is opened again
            self.engine = sa.create_engine(url, connect_args=extra, pool_pre_ping=True)
        except ModuleNotFoundError as e:
            raise ConnectionFailed(
                f"This needs the Python package {e.name}, which isn't installed. "
                f"To add it, run: {DriverInfo.install_command([e.name])}"
            ) from None
        except sa.exc.NoSuchModuleError as e:
            raise ConnectionFailed(
                f"SQLAlchemy has no driver for this URL. Install the package that adds it. ({e})"
            ) from None
        except sa.exc.ArgumentError:
            raise ConnectionFailed(
                "This isn't a SQLAlchemy URL. They look like dialect+driver://user@host/database."
            ) from None
        try:
            self.engine.connect().close()
        except BaseException:
            self.engine.dispose()
            raise

    def _url(self, c: DbConnection, password: str):
        make = self._sa.URL.create
        options = c.option_values
        login = {"username": c.user or None, "password": password or None}
        if c.kind == URI:
            url = self._sa.make_url(c.url)
            return url.set(password=password) if password else url
        if c.kind == SNOWFLAKE:
            return make("snowflake", **login, host=c.host, database=c.database, query=options)
        place = {"host": c.host, "port": c.port or None}
        if c.kind == ORACLE:
            return make("oracle+oracledb", **login, **place, query={"service_name": c.database})
        if c.kind == MSSQL:
            driver = DriverInfo.has_module("pyodbc") and DriverInfo.sql_server_driver()
            if not driver:
                return make("mssql+pymssql", **login, **place, database=c.database)
            options = {"driver": driver, **options}
            if not c.user:
                options.setdefault("Trusted_Connection", "yes")
            return make("mssql+pyodbc", **login, **place, database=c.database, query=options)
        raise ValueError(c.kind)

    @staticmethod
    def _timeout(url) -> dict[str, Any]:
        """Every driver has a name of its own for the time that a server has to answer."""
        names = {
            "mssql+pyodbc": "timeout",
            "mssql+pymssql": "login_timeout",
            "oracle+oracledb": "tcp_connect_timeout",
            "snowflake": "login_timeout",
        }
        name = names.get(url.drivername)
        return {name: TIMEOUT} if name else {}

    # --- Reading ---

    def schemas(self) -> list[str]:
        names = self._sa.inspect(self.engine).get_schema_names()
        return [n for n in names if n and n.lower() not in self._SYSTEM and "$" not in n]

    def tables(self) -> list[RemoteTable]:
        inspector, found = self._sa.inspect(self.engine), []
        for schema in self.schemas():
            views = set(inspector.get_view_names(schema=schema))
            tables = set(inspector.get_table_names(schema=schema)) - views
            found += [RemoteTable(schema, name) for name in tables]
            found += [RemoteTable(schema, name, True) for name in views]
        return found

    def read(self, schema: str, table: str) -> Iterator[pa.Table]:
        sa = self._sa
        columns = sa.inspect(self.engine).get_columns(table, schema=schema)
        names = [str(column["name"]) for column in columns]
        types = [self._arrow_type(column["type"]) for column in columns]
        yield to_arrow(names, types, [])
        source = sa.table(table, *(sa.column(c["name"], c["type"]) for c in columns), schema=schema)
        with self.engine.connect() as db:
            options = {"stream_results": True}
            result = db.execute(sa.select(source), execution_options=options)
            while rows := result.fetchmany(BATCH_ROWS):
                yield to_arrow(names, types, rows)

    def _arrow_type(self, kind) -> pa.DataType:
        t = self._sa.types
        if isinstance(kind, t.Boolean):
            return pa.bool_()
        if isinstance(kind, t.Float):
            return pa.float64()
        if isinstance(kind, t.Numeric):  # Oracle's NUMBER is one, and an Integer too
            if kind.scale == 0 and (kind.precision or 38) <= 18:
                return pa.int64()
            return decimal_type(kind.precision, kind.scale)
        if isinstance(kind, t.Integer):
            return pa.int64()
        if isinstance(kind, t.DateTime):
            return pa.timestamp("us", "UTC" if kind.timezone else None)
        for sql, arrow in (
            (t.Date, pa.date32()), (t.Time, pa.time64("us")), (t._Binary, pa.binary())
        ):  # fmt: skip
            if isinstance(kind, sql):
                return arrow
        return pa.string()

    # --- Writing ---

    def quote(self, name: str) -> str:
        return self.engine.dialect.identifier_preparer.quote(name)

    def execute(self, sql: str) -> int | None:
        with self.engine.begin() as db:
            count = db.exec_driver_sql(sql).rowcount
        return count if count >= 0 else None

    def create(self, schema: str, table: str, columns: list[NewColumn], rows: Iterator[list]):
        sa = self._sa
        target = sa.Table(
            table,
            sa.MetaData(),
            *(
                sa.Column(c.name, self._sql_type(c), key=f"c{number}", autoincrement=False)
                for number, c in enumerate(columns)
            ),
            schema=schema,
        )
        keys = [f"c{number}" for number in range(len(columns))]
        is_made = False
        try:
            with self.engine.begin() as db:
                db.execute(sa.schema.CreateTable(target))
                is_made = True
                for batch in rows:
                    db.execute(target.insert(), [dict(zip(keys, row)) for row in batch])
        except BaseException:
            if is_made and sa.inspect(self.engine).has_table(table, schema=schema):
                with self.engine.begin() as db:  # some servers keep a new table even then
                    db.execute(sa.schema.DropTable(target))
            raise

    def _sql_type(self, column: NewColumn):
        sa = self._sa
        name = column.type
        if found := re.fullmatch(r"DECIMAL\((\d+),(\d+)\)", name):
            return sa.Numeric(int(found[1]), int(found[2]))
        if name == "VARCHAR":
            return sa.Unicode(max(column.length, 50)) if column.length <= 2000 else sa.UnicodeText()
        if name == "TIMESTAMP":
            from sqlalchemy.dialects import mssql, mysql, oracle

            return (
                sa.DateTime()
                .with_variant(mssql.DATETIME2(), "mssql")
                .with_variant(oracle.TIMESTAMP(), "oracle")
                .with_variant(mysql.DATETIME(fsp=6), "mysql", "mariadb")
            )
        return {
            "BOOLEAN": sa.Boolean,
            "INTEGER": sa.Integer,
            "BIGINT": sa.BigInteger,
            "DOUBLE": lambda: sa.Float(53),
            "DATE": sa.Date,
            "TIME": sa.Time,
            "BLOB": sa.LargeBinary,
        }[name]()

    def close(self):
        self.engine.dispose()


class OdbcServerDriver(ServerDriver):
    """Any database with an ODBC driver. It asks the driver for whatever differs between them."""

    # Type of DuckDB -> types of ODBC that can hold it, best first
    _TYPES = {
        "BOOLEAN": (-7, 5, 4), "INTEGER": (4, 3), "BIGINT": (-5, 3), "DOUBLE": (8, 6),
        "DATE": (91, 93), "TIME": (92,), "TIMESTAMP": (93,), "BLOB": (-4, -3),
        "DECIMAL": (3, 2, 8), "VARCHAR": (12, -9), "TEXT": (-1, -10, 12),
    }  # fmt: skip

    def __init__(self, connection: DbConnection, password: str):
        pyodbc = DriverInfo.pyodbc()
        self._pyodbc = pyodbc
        try:
            self.db = pyodbc.connect(self._text(connection, password), timeout=TIMEOUT)
        except pyodbc.Error as e:
            if "IM002" in str(e) or "can't open lib" in str(e).lower():
                known = ", ".join(DriverInfo.odbc_drivers()) or "none"
                raise ConnectionFailed(
                    f"The ODBC driver for this isn't installed. Get it from the maker of the "
                    f"database. Drivers on this computer: {known}."
                ) from None
            raise
        # An ODBC database may have catalogs, schemas, both or neither
        self._places: dict[str, tuple[str, ...]] = {}
        self._mark = (self.db.getinfo(pyodbc.SQL_IDENTIFIER_QUOTE_CHAR) or "").strip()

    @staticmethod
    def _text(c: DbConnection, password: str) -> str:
        def braced(value) -> str:
            return "{" + str(value).replace("}", "}}") + "}"

        parts = [c.url.strip().rstrip(";")] if c.url else []
        if c.kind == INFORMIX:
            options = {key.upper(): value for key, value in c.option_values.items()}
            driver = options.pop("DRIVER", "IBM INFORMIX ODBC DRIVER").strip("{}")
            values = {
                "HOST": c.host, "SERVICE": c.port, "DATABASE": c.database,
                "PROTOCOL": "onsoctcp", **options,
            }  # fmt: skip
            parts = [f"DRIVER={braced(driver)}", *(f"{k}={v}" for k, v in values.items())]
        if c.user:
            parts.append(f"UID={c.user}")
        if password:
            parts.append(f"PWD={braced(password)}")
        return ";".join(parts)

    # --- Reading ---

    def schemas(self) -> list[str]:
        if not self._places:
            self.tables()
        return sorted(self._places)

    def tables(self) -> list[RemoteTable]:
        found = []
        for catalog, schema, name, kind, *_ in self.db.cursor().tables().fetchall():
            kind = (kind or "").upper()
            if kind not in ("TABLE", "BASE TABLE", "VIEW"):
                continue
            place = (schema or "").strip() or (catalog or "").strip()
            if place.lower() in SqlAlchemyDriver._SYSTEM:
                continue
            self._places[place or "main"] = (place,) if place else ()
            found.append(RemoteTable(place or "main", name.strip(), kind == "VIEW"))
        return found

    def _ref(self, schema: str, table: str) -> str:
        return ".".join(self.quote(p) for p in (*self._places.get(schema, (schema,)), table))

    def quote(self, name: str) -> str:
        if not self._mark:
            return name
        closing = "]" if self._mark == "[" else self._mark
        return self._mark + name.replace(closing, closing * 2) + closing

    def read(self, schema: str, table: str) -> Iterator[pa.Table]:
        cursor = self.db.cursor()
        try:
            select = f"SELECT * FROM {self._ref(schema, table)}"
            cursor.execute(f"{select} WHERE 1 = 0")
            names = [column[0] for column in cursor.description]
            types = [self._arrow_type(column) for column in cursor.description]
            yield to_arrow(names, types, [])
            cursor.execute(select)
            while rows := cursor.fetchmany(BATCH_ROWS):
                yield to_arrow(names, types, rows)
        finally:
            cursor.close()
            self.db.rollback()

    @staticmethod
    def _arrow_type(column) -> pa.DataType:
        kind = column[1]
        if kind is Decimal:
            return decimal_type(column[4], column[5])
        return {
            "bool": pa.bool_(), "int": pa.int64(), "float": pa.float64(), "date": pa.date32(),
            "datetime": pa.timestamp("us"), "time": pa.time64("us"), "bytearray": pa.binary(),
            "bytes": pa.binary(),
        }.get(kind.__name__, pa.string())  # fmt: skip

    # --- Writing ---

    def execute(self, sql: str) -> int | None:
        cursor = self.db.cursor()
        try:
            count = cursor.execute(sql).rowcount
            self.db.commit()
        except BaseException:
            self.db.rollback()
            raise
        finally:
            cursor.close()
        return count if count >= 0 else None

    def create(self, schema: str, table: str, columns: list[NewColumn], rows: Iterator[list]):
        ref = self._ref(schema, table)
        fields = ", ".join(f"{self.quote(c.name)} {self._sql_type(c)}" for c in columns)
        marks = ", ".join("?" * len(columns))
        cursor, is_made = self.db.cursor(), False
        try:
            cursor.execute(f"CREATE TABLE {ref} ({fields})")
            is_made = True
            for batch in rows:
                cursor.executemany(f"INSERT INTO {ref} VALUES ({marks})", batch)
            self.db.commit()
        except BaseException:
            self.db.rollback()
            if is_made:  # some servers keep a new table even then
                try:
                    cursor.execute(f"DROP TABLE {ref}")
                    self.db.commit()
                except self._pyodbc.Error:
                    self.db.rollback()
            raise
        finally:
            cursor.close()

    def _sql_type(self, column: NewColumn) -> str:
        """The server's own name for a type, which its driver knows."""
        name, _, size = column.type.partition("(")
        size = f"({size}" if size else ""
        if name == "VARCHAR":
            size = f"({max(column.length, 50)})"
            if column.length > 255:  # the most that every server allows
                name, size = "TEXT", ""
        for number in self._TYPES[name]:
            row = self.db.cursor().getTypeInfo(number).fetchone()
            if row is not None:
                known = row[0]
                if "(" in known:  # such as "char() for bit data"
                    continue
                return known + (size if name in ("VARCHAR", "DECIMAL") else "")
        return f"{name}{size}"

    def close(self):
        self.db.close()


def open_driver(connection: DbConnection, password: str) -> ServerDriver:
    DriverInfo.check(connection)
    is_odbc = connection.engine.access == ODBC_DRIVER
    return (OdbcServerDriver if is_odbc else SqlAlchemyDriver)(connection, password)


_TOKEN = re.compile(
    r"'(?:[^']|'')*'|--[^\n]*|/\*[\s\S]*?\*/|\"(?:[^\"]|\"\")*\"|\w+|\s+|[\s\S]"
)


def on_server(sql: str, alias: str, quote: Callable[[str], str]) -> str:
    """A statement as the server itself reads it: without the app's name for the server, and
    with names in the server's own kind of quotes."""
    tokens = _TOKEN.findall(sql)
    text, index, previous = [], 0, ""
    while index < len(tokens):
        token = tokens[index]
        name = token[1:-1].replace('""', '"') if token.startswith('"') else token
        if name.lower() == alias.lower() and previous != ".":
            after = index + 1
            while after < len(tokens) and tokens[after].isspace():
                after += 1
            if after < len(tokens) and tokens[after] == ".":
                index = after + 1
                continue
        text.append(quote(name) if token.startswith('"') else token)
        if not token.isspace():
            previous = token
        index += 1
    return "".join(text)
