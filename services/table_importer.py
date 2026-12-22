import duckdb
import pandas as pd
from duckdb import DuckDBPyConnection

from models.catalog import quote_name
from services.parser import Parser


class TableImporter:
    """Copies data files into tables of a database.

    DuckDB reads the files itself, so their rows never fill the app's memory.
    Only Excel sheets, and text in another encoding, pass through pandas.
    """

    _READERS = {
        ".csv": "read_csv_auto(?)",
        ".parquet": "read_parquet(?)",
        ".pq": "read_parquet(?)",
        ".json": "read_json_auto(?)",
    }
    # Ways to split the lines of a text file into columns, best first. Without skip = 0,
    # DuckDB drops the lines above the first ones that look like a table.
    _TEXT_READERS = ("read_csv_auto(?, skip = 0)", "read_csv_auto(?, skip = 0, delim = ' ')")
    _LINES_READER = (
        "read_csv(?, columns = {'text': 'VARCHAR'}, delim = '\x01', quote = '', escape = '',"
        " header = false, auto_detect = false)"
    )
    _FRAME = "_tmp_import"

    @classmethod
    def create_table(cls, db: DuckDBPyConnection, table_name: str, meta: dict):
        """Make a table of one entry that Parser.scan_files() found."""
        path, ext = meta["path"], meta["ext"]
        if ext in cls._READERS:
            cls._create_from_file(db, table_name, cls._READERS[ext], path)
        elif ext == ".txt":
            cls._create_from_text(db, table_name, path)
        else:
            cls._create_from_frame(db, table_name, Parser.read_sheet(path, meta["sheet_name"]))

    @staticmethod
    def _create_from_file(db, table_name: str, reader: str, path: str):
        db.execute(f"CREATE TABLE {quote_name(table_name)} AS SELECT * FROM {reader}", [path])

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
            db.execute(f"CREATE TABLE {quote_name(table_name)} AS SELECT * FROM {cls._FRAME}")
        finally:
            db.unregister(cls._FRAME)
