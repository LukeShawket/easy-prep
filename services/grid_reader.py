import re

import duckdb
import numpy as np
import pandas as pd
from duckdb import DuckDBPyConnection

from models.catalog import quote_name
from models.grid import GridContent, GridPage
from services.sql_errors import short_error


class FilterError(ValueError):
    """The text in the filter bar is not a usable SQL condition."""


class GridReader:
    """Reads the rows of a GridContent, with its filter and sorting, from all its rows."""

    _FRAME = "_grid_frame"
    _POSITION = "_grid_position"

    @classmethod
    def read_page(
        cls, db: DuckDBPyConnection, content: GridContent, table_ref: str | None, size: int
    ) -> GridPage:
        if content.frame is not None:
            return cls._page_of_frame(db, content, size)

        condition = cls._condition(content.where)
        columns = cls._columns(db, table_ref)
        has_ids = content.is_editable and cls._has_row_ids(db, table_ref, columns)
        total = cls._run_filter(
            db, f"SELECT COUNT(*) FROM {table_ref}{condition}", content.where
        ).fetchall()[0][0]
        page, page_count = cls._clamp_page(content.page, total, size)

        rows = db.execute(
            f"SELECT {'rowid, ' if has_ids else ''}* FROM {table_ref}{condition}"
            f"{cls._order(content, columns, has_ids)} LIMIT {size} OFFSET {page * size}"
        ).df()
        row_ids = []
        if has_ids:
            row_ids = rows.iloc[:, 0].tolist()
            rows = rows.iloc[:, 1:]
        return GridPage(
            rows=rows.astype(object),
            row_ids=row_ids,
            first_row=page * size,
            total_rows=total,
            page=page,
            page_count=page_count,
            can_edit=has_ids,
        )

    @classmethod
    def read_all(
        cls,
        db: DuckDBPyConnection,
        content: GridContent,
        table_ref: str | None,
        limit: int | None = None,
    ) -> pd.DataFrame:
        """Every row that matches the filter, or the first ones up to a limit."""
        if content.frame is not None:
            if not content.where.strip() and content.order_by is None:
                return content.frame if limit is None else content.frame.head(limit)
            positions = cls._frame_positions(db, content)[:limit]
            return content.frame.iloc[positions].reset_index(drop=True)

        columns = cls._columns(db, table_ref)
        has_ids = content.is_editable and cls._has_row_ids(db, table_ref, columns)
        order = cls._order(content, columns, has_ids)
        sql = f"SELECT * FROM {table_ref}{cls._condition(content.where)}{order}"
        if limit is not None:
            sql += f" LIMIT {limit}"
        return cls._run_filter(db, sql, content.where).df()

    # --- Tables and views ---

    @staticmethod
    def _columns(db, table_ref) -> list[str]:
        return [column[0] for column in db.execute(f"SELECT * FROM {table_ref} LIMIT 0").description]

    @staticmethod
    def _has_row_ids(db, table_ref, columns) -> bool:
        """Whether rows can be told apart, which editing needs. Views have no row ids."""
        if any(column.lower() == "rowid" for column in columns):
            return False  # hides DuckDB's own rowid
        try:
            db.execute(f"SELECT rowid FROM {table_ref} LIMIT 0")
        except duckdb.BinderException:
            return False
        return True

    @staticmethod
    def _order(content: GridContent, columns: list[str], has_ids: bool) -> str:
        if content.order_by is None or content.order_by >= len(columns):
            return ""  # tables keep the order their rows were added in
        direction = "DESC" if content.descending else "ASC"
        # Ties need a fixed order too, or a row could appear on two pages
        ties = ", rowid" if has_ids else ""
        return f" ORDER BY {quote_name(columns[content.order_by])} {direction} NULLS LAST{ties}"

    # --- Filter ---

    @staticmethod
    def _condition(where: str) -> str:
        """WHERE clause for the text of the filter bar, "" if there is none."""
        text = re.sub(r"^\s*where\b", "", where, flags=re.IGNORECASE).strip().rstrip(";").strip()
        if not text:
            return ""
        # On a line of its own, a comment in the filter can't hide the bracket
        clause = f" WHERE (\n{text}\n)"
        try:
            statements = duckdb.extract_statements(f"SELECT * FROM filtered{clause}")
        except duckdb.Error as e:
            raise FilterError(short_error(e)) from e
        if len(statements) != 1:
            raise FilterError("Write a single condition, without semicolons.")
        return clause

    @staticmethod
    def _run_filter(db, sql: str, where: str):
        try:
            return db.execute(sql)
        except duckdb.Error as e:
            if where.strip():
                raise FilterError(short_error(e)) from e
            raise

    @staticmethod
    def _clamp_page(page: int, total: int, size: int) -> tuple[int, int]:
        page_count = max(1, -(-total // size))
        return max(0, min(page, page_count - 1)), page_count

    # --- Results held in memory ---

    @classmethod
    def _page_of_frame(cls, db, content: GridContent, size: int) -> GridPage:
        positions = cls._frame_positions(db, content)
        page, page_count = cls._clamp_page(content.page, len(positions), size)
        shown = positions[page * size : (page + 1) * size]
        return GridPage(
            rows=content.frame.iloc[shown].astype(object),
            row_ids=shown.tolist(),
            first_row=page * size,
            total_rows=len(positions),
            page=page,
            page_count=page_count,
            can_edit=False,
        )

    @classmethod
    def _frame_positions(cls, db, content: GridContent) -> np.ndarray:
        """Positions of the rows to show, filtered and in order."""
        frame = content.frame
        positions = np.arange(len(frame))
        condition = cls._condition(content.where)
        if condition:
            source = frame.reset_index(drop=True)
            source.columns = [str(column) for column in source.columns]
            source.insert(len(source.columns), cls._POSITION, positions)
            sql = f"SELECT {cls._POSITION} FROM {cls._FRAME}{condition} ORDER BY 1"
            try:
                db.register(cls._FRAME, source)
                positions = cls._run_filter(db, sql, content.where).fetchnumpy()[cls._POSITION]
            finally:
                db.unregister(cls._FRAME)

        if content.order_by is not None and content.order_by < len(frame.columns):
            values = frame.iloc[positions, content.order_by].reset_index(drop=True)
            options = {"ascending": not content.descending, "kind": "stable"}
            try:
                order = values.sort_values(**options).index
            except TypeError:  # a mix of types, such as numbers and text
                order = values.astype(str).sort_values(**options).index
            positions = positions[order]
        return np.asarray(positions)
