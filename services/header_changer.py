from duckdb import DuckDBPyConnection

from models.catalog import quote_name
from models.header_choice import DEMOTE, PROMOTE, names_as_row, new_names
from services.excel_reader import ColumnKinds


class HeaderChanger:
    """SQL that turns the first row of a table into its column names, or the other way around."""

    @staticmethod
    def first_rows(db: DuckDBPyConnection, ref: str, count: int) -> list[list[str | None]]:
        """The first rows, as text."""
        rows = db.execute(
            f"SELECT CAST(COLUMNS(*) AS VARCHAR) FROM {ref} ORDER BY rowid LIMIT {count}"
        )
        return [list(row) for row in rows.fetchall()]

    @classmethod
    def select(cls, db: DuckDBPyConnection, ref: str, choice: str) -> str:
        """The SELECT that gives the changed table. Raises ValueError if that makes no sense."""
        described = db.execute(f"DESCRIBE {ref}").fetchall()
        columns = [(row[0], row[1]) for row in described]
        return (cls._promote if choice == PROMOTE else cls._demote)(db, ref, columns)

    @classmethod
    def _promote(cls, db, ref: str, columns: list[tuple[str, str]]) -> str:
        rows = cls.first_rows(db, ref, 1)
        if not rows:
            raise ValueError("the table has no rows")
        first = db.execute(f"SELECT min(rowid) FROM {ref}").fetchall()[0][0]
        rest = f"(SELECT * FROM {ref} WHERE rowid <> {first})"
        names = new_names([name for name, _ in columns], rows[0], PROMOTE)
        parts = []
        for (old, kind), new in zip(columns, names):
            if kind == "VARCHAR":  # perhaps only because of the name among the values
                kind = cls._type_of(db, rest, quote_name(old))
            parts.append(f"CAST({quote_name(old)} AS {kind}) AS {quote_name(new)}")
        return f"SELECT {', '.join(parts)} FROM {ref} WHERE rowid <> {first} ORDER BY rowid"

    @staticmethod
    def _type_of(db, source: str, column: str) -> str:
        has_values, dates, moments = db.execute(
            f"SELECT count({column}) > 0,"
            f" bool_and(regexp_full_match({column}, '\\d{{4}}-\\d\\d-\\d\\d')"
            f"  AND TRY_CAST({column} AS DATE) IS NOT NULL),"
            f" bool_and(regexp_full_match({column}, '\\d{{4}}-\\d\\d-\\d\\d[ T]\\d\\d:\\d\\d(:\\d\\d(\\.\\d+)?)?')"
            f"  AND TRY_CAST({column} AS TIMESTAMP) IS NOT NULL)"
            f" FROM {source} WHERE {column} IS NOT NULL"
        ).fetchall()[0]
        if not has_values:
            return "VARCHAR"
        if dates or moments:
            return "DATE" if dates else "TIMESTAMP"
        return ColumnKinds.type_of_texts(db, source, column)

    @staticmethod
    def _demote(db, ref: str, columns: list[tuple[str, str]]) -> str:
        names = [name for name, _ in columns]
        values = names_as_row(names)
        if not any(values):
            raise ValueError("the column names were made up, so they are not a row of data")
        above, below = [], []
        for value, (old, kind), new in zip(values, columns, new_names(names, [], DEMOTE)):
            text = "NULL" if value is None else "'" + value.replace("'", "''") + "'"
            fits = value is None or db.execute(
                f"SELECT TRY_CAST(? AS {kind}) IS NOT NULL", [value]
            ).fetchall()[0][0]
            kind = kind if fits else "VARCHAR"
            above.append(f"CAST({text} AS {kind}) AS {quote_name(new)}")
            below.append(f"CAST({quote_name(old)} AS {kind})")
        # An order of its own, so that the new row surely comes first
        place = quote_name("\x1fplace")
        return (
            f"SELECT * EXCLUDE ({place}) FROM (SELECT {', '.join(above)}, -1 AS {place} "
            f"UNION ALL SELECT {', '.join(below)}, rowid FROM {ref}) ORDER BY {place}"
        )
