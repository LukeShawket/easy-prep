import pandas as pd
from duckdb import DuckDBPyConnection

from models.catalog import quote_name

TRUE_WORDS = {"true", "t", "yes", "y", "1"}
FALSE_WORDS = {"false", "f", "no", "n", "0"}


class CellEditor:
    """Changes single cells. Values are text as typed, and None is an empty cell."""

    # --- Tables ---

    @staticmethod
    def read_table_cell(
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
    def write_table_cell(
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

    # --- Results held in memory ---

    @staticmethod
    def parse(frame: pd.DataFrame, column: int, text: str | None):
        """Turn typed text into a value for a column. Raises ValueError if it can't be."""
        if text is None:
            return None
        dtype = frame.dtypes.iloc[column]
        if pd.api.types.is_bool_dtype(dtype):
            word = text.strip().lower()
            if word not in TRUE_WORDS | FALSE_WORDS:
                raise ValueError(f'"{text}" is neither true nor false')
            return word in TRUE_WORDS
        if pd.api.types.is_integer_dtype(dtype):
            return int(text)
        if pd.api.types.is_float_dtype(dtype):
            return float(text)
        if pd.api.types.is_datetime64_any_dtype(dtype):
            return pd.Timestamp(text)
        return text

    @staticmethod
    def write_frame_cell(frame: pd.DataFrame, row: int, column: int, value, dtype=None):
        """Set a value in place. The column takes any type if its own can't hold it.

        With a dtype, the column goes back to that type, for undoing such a change.
        """
        try:
            frame.iat[row, column] = value
        except (TypeError, ValueError):
            frame.isetitem(column, frame.iloc[:, column].astype(object))
            frame.iat[row, column] = value
        if dtype is not None and frame.dtypes.iloc[column] != dtype:
            frame.isetitem(column, frame.iloc[:, column].astype(dtype))
