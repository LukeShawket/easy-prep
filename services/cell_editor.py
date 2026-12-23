from duckdb import DuckDBPyConnection

from models.catalog import quote_name


class CellEditor:
    """Changes single cells of a table. Values are text as typed, and None is an empty cell."""

    @staticmethod
    def read_cell(
        db: DuckDBPyConnection, table_ref: str, row_id: int, column: str
    ) -> str | None:
        rows = db.execute(
            f"SELECT CAST({quote_name(column)} AS VARCHAR) FROM {table_ref} WHERE rowid = ?",
            [row_id],
        ).fetchall()
        if not rows:
            raise LookupError("That row is no longer in the table.")
        return rows[0][0]

    @staticmethod
    def write_cell(
        db: DuckDBPyConnection,
        table_ref: str,
        row_id: int,
        column: str,
        old_text: str | None,
        new_text: str | None,
    ) -> int:
        """Change a cell that holds old_text. Returns the row's id, which may be new."""
        name = quote_name(column)
        changed = db.execute(
            f"UPDATE {table_ref} SET {name} = ? "
            f"WHERE rowid = ? AND CAST({name} AS VARCHAR) IS NOT DISTINCT FROM ?",
            [new_text, row_id, old_text],
        ).fetchall()[0][0]
        if not changed:
            raise LookupError("That cell was changed by something else in the meantime.")

        # DuckDB updates keys and lists by adding the row again at the end
        still_there, last_id = db.execute(
            f"SELECT COUNT(*) FILTER (rowid = ?), MAX(rowid) FROM {table_ref}", [row_id]
        ).fetchall()[0]
        return row_id if still_there else last_id
