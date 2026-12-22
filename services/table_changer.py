import tempfile
from dataclasses import dataclass
from pathlib import Path

from duckdb import DuckDBPyConnection

from models.catalog import Relation, quote_name
from services.database_files import DatabaseFiles

_YES = "('true', 't', 'yes', 'y', '1')"
_NO = "('false', 'f', 'no', 'n', '0')"


@dataclass(frozen=True)
class ColumnType:
    """A type that a column can be changed to."""

    id: str
    label: str
    sql: str
    convert: str  # SQL for the new value of {c}, NULL if the value doesn't fit


COLUMN_TYPES = (
    ColumnType("text", "Text", "VARCHAR", "CAST({c} AS VARCHAR)"),
    ColumnType(
        "integer",
        "Whole number",
        "BIGINT",
        # A plain cast would round 3.7 to 4
        "CASE WHEN TRY_CAST({c} AS DOUBLE) = trunc(TRY_CAST({c} AS DOUBLE))"
        " THEN TRY_CAST({c} AS BIGINT) END",
    ),
    ColumnType("decimal", "Decimal number", "DOUBLE", "TRY_CAST({c} AS DOUBLE)"),
    ColumnType("date", "Date", "DATE", "TRY_CAST({c} AS DATE)"),
    ColumnType("datetime", "Date and time", "TIMESTAMP", "TRY_CAST({c} AS TIMESTAMP)"),
    ColumnType(
        "boolean",
        "True or false",
        "BOOLEAN",
        "CASE WHEN regexp_replace(lower(trim(CAST({c} AS VARCHAR))), '\\.0$', '')"
        f" IN {_YES} THEN TRUE"
        " WHEN regexp_replace(lower(trim(CAST({c} AS VARCHAR))), '\\.0$', '')"
        f" IN {_NO} THEN FALSE END",
    ),
)


class TableChanger:
    """SQL for changing the columns and rows of a table."""

    @staticmethod
    def column_type(type_id: str) -> ColumnType:
        return next(column_type for column_type in COLUMN_TYPES if column_type.id == type_id)

    @staticmethod
    def converted(column: str, new_type: ColumnType) -> str:
        return new_type.convert.replace("{c}", quote_name(column))

    @classmethod
    def count_misfits(
        cls, db: DuckDBPyConnection, table_ref: str, column: str, new_type: ColumnType
    ) -> tuple[int, str]:
        """How many values can't become the new type, and one of them."""
        name = quote_name(column)
        count, example = db.execute(
            f"SELECT COUNT(*), CAST(first({name}) AS VARCHAR) FROM {table_ref} "
            f"WHERE {name} IS NOT NULL AND trim(CAST({name} AS VARCHAR)) <> '' "
            f"AND ({cls.converted(column, new_type)}) IS NULL"
        ).fetchall()[0]
        return count, example or ""

    @staticmethod
    def is_plain(db: DuckDBPyConnection, relation: Relation, database: str) -> bool:
        """Whether a table is only columns and rows, so that it can be written anew.

        Keys, indexes, defaults and rules for its values would be lost by that.
        """
        if relation.database != database:
            return False
        where = "WHERE (database_name, schema_name, table_name) = (?, ?, ?)"
        extras = db.execute(
            f"SELECT (SELECT COUNT(*) FROM duckdb_constraints() {where})"
            f" + (SELECT COUNT(*) FROM duckdb_indexes() {where})"
            f" + (SELECT COUNT(*) FROM duckdb_columns() {where}"
            "    AND (column_default IS NOT NULL OR NOT is_nullable))",
            [*relation] * 3,
        ).fetchall()[0][0]
        return not extras

    @staticmethod
    def has_plain_row_ids(db: DuckDBPyConnection, table_ref: str) -> bool:
        """Whether the row ids are 0, 1, 2 ... as they are in a table that was just written."""
        count, last = db.execute(f"SELECT COUNT(*), MAX(rowid) FROM {table_ref}").fetchall()[0]
        return count == 0 or last == count - 1


class TableBackups:
    """Copies of tables as they were, for undo. Kept on disk, in a database of their own."""

    _NAME = "_easy_prep_undo"

    def __init__(self):
        self._folder: Path | None = None
        self._count = 0

    def save(self, db: DuckDBPyConnection, table_ref: str) -> str:
        """Copy a table. Returns a name for the copy, which restore() takes."""
        if self._folder is None:
            self._folder = Path(tempfile.mkdtemp(prefix="easy_prep_undo_"))
        self._count += 1
        name = f"copy_{self._count}"
        self._with_backups(
            db, f"CREATE TABLE {quote_name(self._NAME, name)} AS SELECT * FROM {table_ref}"
        )
        return name

    def restore(self, db: DuckDBPyConnection, table_ref: str, name: str):
        self._with_backups(
            db,
            f"CREATE OR REPLACE TABLE {table_ref} AS "
            f"SELECT * FROM {quote_name(self._NAME, name)}",
        )

    def clear(self):
        if self._folder is not None:
            DatabaseFiles.delete_folder(self._folder)
            self._folder = None

    def _with_backups(self, db: DuckDBPyConnection, sql: str):
        """Attached only for a moment, so the user's SQL never sees this database."""
        path = str(self._folder / "undo.duckdb").replace("'", "''")
        db.execute(f"ATTACH '{path}' AS {quote_name(self._NAME)}")
        try:
            db.execute(sql)
        finally:
            db.execute(f"DETACH {quote_name(self._NAME)}")
