import tempfile
from collections.abc import Callable
from pathlib import Path

import duckdb
import pandas as pd
import pyarrow as pa
from duckdb import DuckDBPyConnection

from models.catalog import MAIN_SCHEMA, quote_name
from services.csv_files import CsvFiles
from services.excel_reader import ColumnKinds, ExcelBook
from services.parser import Parser


class TableImporter:
    """Copies data files into tables of a database.

    DuckDB reads the files itself, so their rows never fill the app's memory.
    Excel sheets pass through it in blocks of rows, and text in another encoding whole.
    A CSV file that DuckDB can't read well is first copied in a tidier form.
    """

    _READERS = {
        ".parquet": "read_parquet(?)",
        ".pq": "read_parquet(?)",
        ".json": "read_json_auto(?)",
    }
    _CSV_READER = "read_csv_auto(?)"
    # Looks at every row to choose the column types, not only at the first ones
    _WHOLE_CSV_READER = "read_csv_auto(?, sample_size = -1)"
    _TIDY_CSV_READER = (
        "read_csv(?, delim = ',', quote = '\"', escape = '\"', skip = 0, sample_size = -1,"
        " header = {header})"
    )
    # Ways to split the lines of a text file into columns, best first. Without skip = 0,
    # DuckDB drops the lines above the first ones that look like a table.
    _TEXT_READERS = ("read_csv_auto(?, skip = 0)", "read_csv_auto(?, skip = 0, delim = ' ')")
    _LINES_READER = (
        "read_csv(?, columns = {'text': 'VARCHAR'}, delim = '\x01', quote = '', escape = '',"
        " header = false, auto_detect = false)"
    )
    _FRAME = "_tmp_import"
    _EXCEL_ROWS = "_easy_prep_excel_rows"  # holds a sheet as text until its types are known
    _BLOCK_ROWS = 10_000

    @classmethod
    def create_table(cls, db: DuckDBPyConnection, table_name: str, meta: dict) -> str:
        """Make a table of one entry that Parser.scan_files() found.

        Returns what the user should know about the rows, or "".
        """
        path, ext = meta["path"], meta["ext"]
        if ext == ".csv":
            is_stopped = meta.get("is_stopped") or (lambda: False)
            return cls._create_from_csv(db, table_name, Path(path), is_stopped)
        if ext in cls._READERS:
            cls._create_from_file(db, table_name, cls._READERS[ext], path)
        elif ext == ".txt":
            cls._create_from_text(db, table_name, path)
        else:
            cls._create_from_sheet(
                db, table_name, meta.get("copy") or path, meta["sheet_name"], meta.get("is_stopped")
            )
        return ""

    @classmethod
    def _create_from_file(cls, db, table_name: str, reader: str, path: str):
        db.execute(f"CREATE TABLE {cls._ref(table_name)} AS SELECT * FROM {reader}", [path])

    @staticmethod
    def _ref(table_name: str) -> str:
        """Files always go into the main schema, also after the user's SQL chose another one."""
        return quote_name(MAIN_SCHEMA, table_name)

    # --- CSV ---

    @classmethod
    def _create_from_csv(
        cls, db, table_name: str, path: Path, is_stopped: Callable[[], bool]
    ) -> str:
        """Let DuckDB read the file, and look closer only if it fails or would lose something."""
        error = None
        try:
            looks_right, note = cls._inspect_csv(db, path)
            if looks_right:
                cls._create_from_file(db, table_name, cls._CSV_READER, str(path))
                return note
        except duckdb.Error as e:
            if is_stopped():
                raise
            error = e

        with tempfile.TemporaryDirectory(prefix="easy_prep_") as folder:
            encoding = CsvFiles.encoding(path)
            if encoding != CsvFiles.UTF8:
                copy = Path(folder) / "utf8.csv"
                CsvFiles.write_utf8(path, copy, encoding, is_stopped)
                note = cls._create_from_csv(db, table_name, copy, is_stopped)
                return ". ".join(filter(None, (encoding.note, note)))

            layout = CsvFiles.uneven_layout(path)
            if error is not None:
                try:  # a value further down may only not fit the type of the first ones
                    cls._create_from_file(db, table_name, cls._WHOLE_CSV_READER, str(path))
                    return ""
                except duckdb.Error:
                    if layout is None or is_stopped():
                        raise error
            elif layout is None:
                cls._create_from_file(db, table_name, cls._CSV_READER, str(path))
                return ""
            copy = Path(folder) / "tidy.csv"
            tidy = CsvFiles.write_even(path, copy, layout, is_stopped)
            reader = cls._TIDY_CSV_READER.format(header=str(tidy.has_header).lower())
            cls._create_from_file(db, table_name, reader, str(copy))
            return tidy.note

    @staticmethod
    def _inspect_csv(db, path: Path) -> tuple[bool, str]:
        """Whether DuckDB finds the table in a file, and a note on what it leaves out.

        Rows of different lengths make it take them for one column, or skip the header.
        """
        delimiter, skipped, has_header, columns = db.execute(
            "SELECT Delimiter, SkipRows, HasHeader, len(Columns) FROM sniff_csv(?)", [str(path)]
        ).fetchall()[0]
        if columns == 1:
            return False, ""
        above = CsvFiles.first_rows(path, skipped, delimiter)
        above = [filled for row in above if (filled := [cell for cell in row if cell.strip()])]
        if not has_header and any(len(row) > 1 for row in above):
            return False, ""
        return True, f"{len(above)} line(s) above the table were left out" if above else ""

    # --- Text ---

    @classmethod
    def _create_from_text(cls, db, table_name: str, path: str):
        """Split the text into columns if every line has the same ones, or else keep its lines."""
        for reader in cls._TEXT_READERS:
            try:
                columns = db.execute(f"SELECT * FROM {reader} LIMIT 0", [path]).description
                if len(columns) > 1:
                    cls._create_from_file(db, table_name, reader, path)
                    return
            except duckdb.Error:
                continue  # not a table with that separator
        try:
            cls._create_from_file(db, table_name, cls._LINES_READER, path)
        except duckdb.Error:  # not UTF-8
            cls._create_from_frame(db, table_name, Parser.read_lines(path))

    @classmethod
    def _create_from_frame(cls, db, table_name: str, frame: pd.DataFrame):
        if frame.columns.empty:
            raise ValueError("there is no data in it")
        db.register(cls._FRAME, frame)
        try:
            db.execute(f"CREATE TABLE {cls._ref(table_name)} AS SELECT * FROM {cls._FRAME}")
        finally:
            db.unregister(cls._FRAME)

    # --- Excel ---

    @classmethod
    def _create_from_sheet(
        cls, db, table_name: str, path: str, sheet_name: str, is_stopped: Callable[[], bool] | None
    ):
        """Copy a sheet in blocks, so that only one block of rows is in memory at a time."""
        staging = cls._ref(cls._EXCEL_ROWS)
        with ExcelBook(path) as book:
            sheet = book.sheet(sheet_name)
            if sheet.is_empty:
                raise ValueError("there is no data in it")
            kinds: list[ColumnKinds] = []
            db.execute(f"CREATE OR REPLACE TABLE {staging} (c0 VARCHAR)")
            try:
                block = []
                for row in sheet:
                    block.append(row)
                    if len(block) == cls._BLOCK_ROWS:
                        if is_stopped is not None and is_stopped():
                            raise InterruptedError("the app is closing")
                        cls._add_block(db, staging, block, sheet.width, kinds)
                        block = []
                cls._add_block(db, staging, block, sheet.width, kinds)
                columns = ", ".join(
                    f"CAST(c{i} AS {kind.sql_type(db, staging, f'c{i}')}) AS {quote_name(name)}"
                    for i, (kind, name) in enumerate(zip(kinds, sheet.names()))
                )
                db.execute(
                    f"CREATE TABLE {cls._ref(table_name)} AS SELECT {columns} FROM {staging}"
                )
            finally:
                db.execute(f"DROP TABLE IF EXISTS {staging}")

    @classmethod
    def _add_block(cls, db, staging: str, block: list[list], width: int, kinds: list[ColumnKinds]):
        while len(kinds) < width:  # these rows are wider than the ones before
            if kinds:
                db.execute(f"ALTER TABLE {staging} ADD COLUMN c{len(kinds)} VARCHAR")
            kinds.append(ColumnKinds())
        if not block:
            return
        columns = {
            f"c{i}": pa.array(
                [kind.text(row[i]) if i < len(row) else None for row in block], pa.string()
            )
            for i, kind in enumerate(kinds)
        }
        db.register(cls._FRAME, pa.table(columns))
        try:
            db.execute(f"INSERT INTO {staging} SELECT * FROM {cls._FRAME}")
        finally:
            db.unregister(cls._FRAME)
