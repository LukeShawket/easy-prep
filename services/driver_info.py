import importlib
import importlib.util
import re
import sys

from models.db_connection import DbConnection
from models.db_engine import ATTACH, ENGINES, MSSQL, ODBC_DRIVER, ORACLE, SNOWFLAKE, URI
from services.server_errors import ConnectionFailed

# Python packages that the app works without: import name -> name for pip
_PACKAGES = {
    MSSQL: {"sqlalchemy": "sqlalchemy", "pymssql": "pymssql"},
    ORACLE: {"sqlalchemy": "sqlalchemy", "oracledb": "oracledb"},
    SNOWFLAKE: {"sqlalchemy": "sqlalchemy", "snowflake.sqlalchemy": "snowflake-sqlalchemy"},
    URI: {"sqlalchemy": "sqlalchemy"},
}


class DriverInfo:
    """Which optional drivers a kind of database needs, and how to get them."""

    @classmethod
    def missing(cls, kind: str) -> list[str]:
        """Packages to install before connections of this kind can work. Empty if none."""
        access = ENGINES[kind].access
        if access == ATTACH:
            return []  # DuckDB gets what it needs by itself
        needed = {"pyodbc": "pyodbc"} if access == ODBC_DRIVER else dict(_PACKAGES[kind])
        if kind == MSSQL and cls.has_module("pyodbc") and cls.sql_server_driver():
            del needed["pymssql"]
        return [package for module, package in needed.items() if not cls.has_module(module)]

    @staticmethod
    def has_module(name: str) -> bool:
        importlib.invalidate_caches()  # it may just have been installed
        try:
            return importlib.util.find_spec(name) is not None
        except ModuleNotFoundError:  # the package around it
            return False

    @staticmethod
    def install_command(packages: list[str]) -> str:
        # The installed app runs on pythonw.exe, which would show nothing of what pip says
        python = re.sub(r"pythonw\.exe$", "python.exe", sys.executable, flags=re.IGNORECASE)
        python = f'"{python}"' if " " in python else python
        return f"{python} -m pip install {' '.join(packages)}"

    @classmethod
    def check(cls, connection: DbConnection):
        """Raise ConnectionFailed, with what to do about it, if a driver is missing."""
        if packages := cls.missing(connection.kind):
            raise ConnectionFailed(
                f"{connection.engine.label} needs a driver that isn't installed. To add it, "
                f"run: {cls.install_command(packages)}"
            )

    @staticmethod
    def pyodbc():
        try:
            return importlib.import_module("pyodbc")
        except ImportError as e:
            raise ConnectionFailed(
                "pyodbc can't be used here. On macOS and Linux it needs unixODBC, which your "
                f"system's package manager has. ({e})"
            ) from None

    @classmethod
    def odbc_drivers(cls) -> list[str]:
        """The ODBC drivers of this computer. They are installed apart from Python."""
        try:
            return list(cls.pyodbc().drivers())
        except Exception:
            return []

    @classmethod
    def sql_server_driver(cls) -> str:
        """The newest of Microsoft's ODBC drivers for SQL Server, "" if there is none."""
        found = [name for name in cls.odbc_drivers() if name.endswith("for SQL Server")]
        return max(found, default="", key=lambda name: [int(w) for w in name.split() if w.isdigit()])
