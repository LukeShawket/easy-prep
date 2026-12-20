import re
import shutil
import tempfile
from pathlib import Path
import duckdb
import pandas as pd
from services.parser import Parser


def _safe_table_name(name: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_]+", "_", name.strip()).strip("_").lower()
    if not cleaned or cleaned[0].isdigit():
        cleaned = f"t_{cleaned}"
    return cleaned


class WorkSpace:
    PREVIEW_ROWS = 100

    def __init__(self):
        self.db: duckdb.DuckDBPyConnection | None = None
        self.db_path: Path | None = None
        self.is_temp: bool = True

        self.entries: dict[str, dict] = {}
        self.file_type = ""
        self.memo_usage = 0.0
        self.sheet_count = 0

        self.current_sheet: pd.DataFrame | None = None
        self.current_sheet_name = ""
        self.current_row_count = 0
        self.current_columns_count = 0
        self.current_columns: list[str] = []

    @property
    def raw_data(self) -> dict:
        return self.entries

    def _reset_connection(self, db_path: Path, is_temp: bool):
        self.cleanup()
        self.db_path = db_path
        self.is_temp = is_temp
        self.db = duckdb.connect(str(db_path))

    def _create_temp_db(self, label: str = "workspace"):
        tmp_dir = Path(tempfile.gettempdir()) / "easy_prep"
        tmp_dir.mkdir(parents=True, exist_ok=True)
        safe = _safe_table_name(label)
        db_path = tmp_dir / f"{safe}.duckdb"
        # Ensure clean slate for a new open
        for p in (db_path, Path(f"{db_path}.wal")):
            if p.exists():
                try:
                    p.unlink()
                except OSError:
                    pass
        self._reset_connection(db_path, is_temp=True)

    def load_from_source(self, source_path: str, entries: dict[str, dict], parser: Parser):
        """Create a fresh temp DuckDB database for a file or folder and preview sheet #1."""
        target = Path(source_path)
        self._create_temp_db(target.stem or target.name)
        self.entries = {}
        self.file_type = parser.flag
        self.memo_usage = parser.total_size_mb

        self.append_entries(entries)

        if self.entries:
            first_name = next(iter(self.entries))
            self.update_current_data(first_name, preview_only=True)

    def open_existing_database(self, db_path: str):
        """Open a saved .duckdb file and read table metadata lazily (no full loads)."""
        path = Path(db_path)
        self._reset_connection(path, is_temp=False)
        self.file_type = "duckdb"
        self.memo_usage = round(path.stat().st_size / (1024 * 1024), 2)
        self.entries = {}

        tables = [r[0] for r in self.db.execute("SHOW TABLES").fetchall()]
        for table_name in tables:
            row_count = self.db.execute(f'SELECT COUNT(*) FROM "{table_name}"').fetchone()[0]
            col_names = [
                r[0] for r in self.db.execute(f'DESCRIBE "{table_name}"').fetchall()
            ]
            self.entries[table_name] = {
                "path": str(path),
                "ext": ".duckdb",
                "sheet_name": table_name,
                "table_name": table_name,
                "rows": row_count,
                "cols": len(col_names),
                "columns": col_names,
            }

        self.sheet_count = len(self.entries)
        if self.entries:
            first_name = next(iter(self.entries))
            self.update_current_data(first_name, preview_only=True)

    def append_entries(self, entries: dict[str, dict]):
        """Ingest new files/sheets directly into the active DuckDB database."""
        for display_name, meta in entries.items():
            table_name = self._unique_table_name(_safe_table_name(display_name))
            path = meta["path"]
            ext = meta["ext"]

            if ext == ".csv":
                self.db.execute(
                    f'CREATE TABLE "{table_name}" AS SELECT * FROM read_csv_auto(?)',
                    [path],
                )
            elif ext in (".parquet", ".pq"):
                self.db.execute(
                    f'CREATE TABLE "{table_name}" AS SELECT * FROM read_parquet(?)',
                    [path],
                )
            elif ext == ".json":
                self.db.execute(
                    f'CREATE TABLE "{table_name}" AS SELECT * FROM read_json_auto(?)',
                    [path],
                )
            else:
                df = Parser.load_full(meta)
                self.db.register("_tmp_import", df)
                self.db.execute(f'CREATE TABLE "{table_name}" AS SELECT * FROM _tmp_import')
                self.db.unregister("_tmp_import")

            row_count = self.db.execute(f'SELECT COUNT(*) FROM "{table_name}"').fetchone()[0]
            col_names = [
                r[0] for r in self.db.execute(f'DESCRIBE "{table_name}"').fetchall()
            ]

            self.entries[table_name] = {
                **meta,
                "table_name": table_name,
                "rows": row_count,
                "cols": len(col_names),
                "columns": col_names,
            }

        self.sheet_count = len(self.entries)

    def _unique_table_name(self, base: str) -> str:
        if base not in self.entries:
            return base
        i = 2
        while f"{base}_{i}" in self.entries:
            i += 1
        return f"{base}_{i}"

    def get_table_df(self, name: str, limit: int | None = None) -> pd.DataFrame:
        table_name = self.entries[name]["table_name"]
        sql = f'SELECT * FROM "{table_name}"'
        if limit is not None:
            sql += f" LIMIT {int(limit)}"
        return self.db.execute(sql).df()

    def update_current_data(self, name: str, preview_only: bool = True):
        meta = self.entries[name]
        limit = self.PREVIEW_ROWS if preview_only else None
        self.current_sheet_name = name
        self.current_sheet = self.get_table_df(name, limit=limit)
        self.current_row_count = meta["rows"]
        self.current_columns_count = meta["cols"]
        self.current_columns = meta["columns"]

    def add_saved_sheet(self, name: str, df: pd.DataFrame) -> str:
        table_name = _safe_table_name(name)
        self.db.register("_tmp_save", df)
        self.db.execute(f'CREATE OR REPLACE TABLE "{table_name}" AS SELECT * FROM _tmp_save')
        self.db.unregister("_tmp_save")

        self.entries[table_name] = {
            "path": None,
            "ext": None,
            "sheet_name": table_name,
            "table_name": table_name,
            "rows": len(df),
            "cols": len(df.columns),
            "columns": df.columns.tolist(),
        }
        self.sheet_count = len(self.entries)
        return table_name

    def save_database_as(self, target_path: str):
        """Checkpoint and move/copy the active database to a permanent .duckdb path."""
        if self.db is None or self.db_path is None:
            return
        dest = Path(target_path)
        if dest.suffix.lower() != ".duckdb":
            dest = dest.with_suffix(".duckdb")

        self.db.execute("CHECKPOINT")
        old_path = self.db_path
        was_temp = self.is_temp
        self.db.close()

        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(old_path, dest)

        if was_temp:
            for p in (old_path, Path(f"{old_path}.wal")):
                if p.exists():
                    try:
                        p.unlink()
                    except OSError:
                        pass

        self.db_path = dest
        self.is_temp = False
        self.db = duckdb.connect(str(dest))

    def cleanup(self):
        if self.db is not None:
            try:
                self.db.close()
                print("Cleaned up DB")
            except Exception:
                pass
            self.db = None

        if self.is_temp and self.db_path is not None:
            for p in (self.db_path, Path(f"{self.db_path}.wal")):
                if p.exists():
                    try:
                        p.unlink()
                    except OSError:
                        pass
        self.db_path = None


    def rename_column(self, sheet_name: str, old_name: str, new_name: str):
        table_name = self.entries[sheet_name]["table_name"]
        self.db.execute(
            f'ALTER TABLE "{table_name}" RENAME COLUMN "{old_name}" TO "{new_name}"'
        )
        cols = self.entries[sheet_name]["columns"]
        idx = cols.index(old_name)
        cols[idx] = new_name
        if self.current_sheet_name == sheet_name:
            self.current_columns = cols