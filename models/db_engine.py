from dataclasses import dataclass, field

POSTGRES = "postgres"
MYSQL = "mysql"
SQLITE = "sqlite"
DUCKDB = "duckdb"
MSSQL = "mssql"
ORACLE = "oracle"
SNOWFLAKE = "snowflake"
INFORMIX = "informix"
ODBC = "odbc"
URI = "uri"

# How a database is reached
ATTACH = "attach"  # by DuckDB itself
SQLALCHEMY = "sqlalchemy"  # through a Python driver
ODBC_DRIVER = "odbc driver"  # through an ODBC driver of the system

SERVER_FIELDS = ("host", "port", "database", "user", "password")


@dataclass(frozen=True)
class Engine:
    """A kind of database that the app can connect to, and what it has to know for that."""

    kind: str
    label: str
    access: str
    fields: tuple[str, ...] = SERVER_FIELDS
    required: tuple[str, ...] = ("host", "database", "user")
    port: int = 0
    usual_schema: str = ""
    labels: dict[str, str] = field(default_factory=dict)  # field -> what it is called here
    hints: dict[str, str] = field(default_factory=dict)  # field -> example
    file_filter: str = ""

    def label_of(self, name: str) -> str:
        usual = {"url": "Address", "path": "File"}
        return self.labels.get(name) or usual.get(name) or name.capitalize()


_ENGINES = (
    Engine(POSTGRES, "PostgreSQL", ATTACH, port=5432, usual_schema="public"),
    Engine(MYSQL, "MySQL / MariaDB", ATTACH, port=3306),
    Engine(
        SQLITE,
        "SQLite",
        ATTACH,
        ("path",),
        ("path",),
        usual_schema="main",
        file_filter="SQLite Databases (*.db *.sqlite *.sqlite3 *.db3);;All Files (*)",
    ),
    Engine(
        DUCKDB,
        "DuckDB",
        ATTACH,
        ("path",),
        ("path",),
        usual_schema="main",
        file_filter="DuckDB Databases (*.duckdb *.db *.ddb);;All Files (*)",
    ),
    Engine(
        MSSQL,
        "SQL Server",
        SQLALCHEMY,
        (*SERVER_FIELDS, "options"),
        ("host", "database"),
        port=1433,
        usual_schema="dbo",
        hints={
            "user": "Empty for Windows sign-in, which needs pyodbc",
            "options": "e.g. TrustServerCertificate=yes",
        },
    ),
    Engine(
        ORACLE,
        "Oracle",
        SQLALCHEMY,
        port=1521,
        labels={"database": "Service"},
        hints={"database": "Service name, e.g. FREEPDB1"},
    ),
    Engine(
        SNOWFLAKE,
        "Snowflake",
        SQLALCHEMY,
        ("host", "database", "user", "password", "options"),
        usual_schema="public",
        labels={"host": "Account"},
        hints={"host": "e.g. myorg-account1", "options": "e.g. warehouse=COMPUTE_WH; role=ANALYST"},
    ),
    Engine(
        INFORMIX,
        "IBM Informix",
        ODBC_DRIVER,
        (*SERVER_FIELDS, "options"),
        ("host", "database", "user", "options"),
        port=9088,
        hints={"options": "server=ol_informix1210; driver=IBM INFORMIX ODBC DRIVER"},
    ),
    Engine(
        ODBC,
        "Other (ODBC)",
        ODBC_DRIVER,
        ("url", "user", "password"),
        ("url",),
        labels={"url": "Connection"},
        hints={"url": "e.g. DSN=Warehouse  or  DRIVER={...};SERVER=...", "user": "Optional"},
    ),
    Engine(
        URI,
        "Other (SQLAlchemy URL)",
        SQLALCHEMY,
        ("url", "password"),
        ("url",),
        labels={"url": "URL"},
        hints={"url": "e.g. trino://me@host:8080/hive"},
    ),
)
ENGINES = {engine.kind: engine for engine in _ENGINES}
