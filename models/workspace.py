import re
from pathlib import Path
import duckdb
import pandas as pd
from models.catalog import Relation, quote_name
from models.grid import GridContent, GridPage, GridState
from models.history import Step
from services.cell_editor import CellEditor
from services.database_files import DatabaseFiles
from services.grid_reader import GridReader
from services.parser import Parser
from services.table_importer import TableImporter


def _safe_table_name(name: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_]+", "_", name.strip()).strip("_").lower()
    if not cleaned or cleaned[0].isdigit():
        cleaned = f"t_{cleaned}"
    return cleaned


class WorkSpace:
    DEFAULT_DB_NAME = "default_db"

    def __init__(self):
        self.db: duckdb.DuckDBPyConnection | None = None
        self.db_path: Path | None = None
        self.db_name = ""
        self.sql_text = ""  # what the SQL editor holds while this database is active
        self._is_stopped = False
        self.is_temp: bool = True
        # The file or folder this was opened from, which is the database file if it has one
        self.source_path: Path | None = None
        self._temp_dir: Path | None = None

        self.entries: dict[str, dict] = {}
        self._clear_sheets()

    def _clear_sheets(self):
        self.entries = {}
        self.sheet_count = 0
        self.current_sheet_name = ""  # the open table
        self.current_columns: list[str] = []
        # Each view with a table keeps its own content and undo steps
        self.data = GridState()
        self.sql_result = GridState()
        self.tool_result = GridState()
        self._moved_rows: dict[tuple[str, int], int] = {}  # (sheet, old row id) -> new id

    def _reset_connection(self, db_path: Path, is_temp: bool):
        self.cleanup()
        self._clear_sheets()
        self.db_path = db_path
        self.is_temp = is_temp
        self.source_path = None if is_temp else db_path
        self._connect(db_path)

    def _connect(self, db_path: Path):
        self.db = duckdb.connect(str(db_path))
        self.db_name = self._scalar("SELECT current_database()")

    def _scalar(self, sql: str):
        """Single value of a query.

        Uses fetchall because fetchone leaves the result unfinished, and DuckDB
        then refuses to register DataFrames (needed to load Excel files).
        """
        return self.db.execute(sql).fetchall()[0][0]

    def _create_temp_db(self, name: str):
        path = DatabaseFiles.make_temp_path(name)
        self._reset_connection(path, is_temp=True)
        self._temp_dir = path.parent

    def _delete_temp_dir(self):
        if self._temp_dir is not None:
            DatabaseFiles.delete_folder(self._temp_dir)
            self._temp_dir = None

    def load_from_source(
        self, source: str, paths: list[str], name: str = DEFAULT_DB_NAME
    ) -> tuple[list[str], list[str]]:
        """Import files into a new temporary database. `source` is the file or folder opened.

        Returns the same as import_files().
        """
        self._create_temp_db(name)
        self.source_path = Path(source)
        return self.import_files(paths)

    def create_temporary(self, name: str = DEFAULT_DB_NAME):
        """Start with an empty temporary database."""
        self._create_temp_db(name)

    @property
    def is_blank(self) -> bool:
        """Whether this is a temporary database that nothing was put in yet."""
        return self.is_temp and self.db is not None and not self._scalar(
            "SELECT (SELECT COUNT(*) FROM duckdb_tables() WHERE NOT internal)"
            " + (SELECT COUNT(*) FROM duckdb_views() WHERE NOT internal)"
        )

    def create_database(self, db_path: str | Path):
        """Create an empty .duckdb file and switch to it."""
        path = Path(db_path)
        if path.exists():
            raise FileExistsError(f'"{path.stem}" already exists.')
        path.parent.mkdir(parents=True, exist_ok=True)
        self._reset_connection(path, is_temp=False)

    @staticmethod
    def database_name_error(name: str) -> str:
        """Why a database can't have this name, or "" if it can."""
        if re.fullmatch(r"\w[\w -]*", name):
            return ""
        return "Use only letters, numbers, spaces, hyphens and underscores."

    def rename_database(self, new_name: str):
        """Rename the database and its file, which is where DuckDB takes the name from."""
        old_path, old_name = self.db_path, self.db_name
        new_path = old_path.with_name(new_name + old_path.suffix)
        if new_path == old_path and new_name == old_name:
            return
        if new_path.exists() and not new_path.samefile(old_path):
            raise FileExistsError(f'"{new_name}" already exists in the same folder.')
        self._refuse_to_lose_session_objects()

        self.db.execute("CHECKPOINT")
        self.db.close()
        try:
            old_path.rename(new_path)
            self.db_path = new_path
        finally:
            self._connect(self.db_path)

        if not self.is_temp:
            self.source_path = new_path
        self._update_relations(old_name)

    def _update_relations(self, old_name: str):
        """Point the sheets at the database's new name."""
        for meta in self.entries.values():
            relation = meta.get("relation")
            if relation is not None and relation.database == old_name:
                meta["relation"] = relation._replace(database=self.db_name)

    def _refuse_to_lose_session_objects(self):
        """Raise ValueError if reconnecting would discard something of the user's."""
        count = self._scalar(
            "SELECT (SELECT COUNT(*) FROM duckdb_tables() WHERE temporary AND NOT internal)"
            " + (SELECT COUNT(*) FROM duckdb_views() WHERE temporary AND NOT internal)"
            " + (SELECT COUNT(*) FROM duckdb_databases()"
            "    WHERE NOT internal AND database_name <> current_database())"
        )
        if count:
            raise ValueError(
                "This reconnects to the database, which would lose your temporary "
                "tables, temporary views and attached databases. Remove them first."
            )

    def open_existing_database(self, db_path: str):
        """Open a saved .duckdb file and read table metadata lazily (no full loads)."""
        path = Path(db_path)
        self._reset_connection(path, is_temp=False)

        tables = [r[0] for r in self.db.execute("SHOW TABLES").fetchall()]
        for table_name in tables:
            row_count, col_names = self._describe(quote_name(table_name))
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
            self.select_sheet(next(iter(self.entries)))

    def import_files(self, paths: list[str]) -> tuple[list[str], list[str]]:
        """Make a table of every file, and of every sheet of an Excel file.

        Returns the names of the new tables, and a message for everything that
        could not be imported. One bad file doesn't stop the others.
        """
        entries, problems = Parser.scan_files(paths)
        added = []
        for name, meta in entries.items():
            if self._is_stopped:
                break
            try:
                added.append(self._import_entry(name, meta))
            except Exception as e:  # a damaged file can fail in any way
                problems.append(Parser.problem(meta["path"], e, meta["sheet_name"]))

        self.sheet_count = len(self.entries)
        if added and not self.current_sheet_name:
            self.select_sheet(added[0])
        return added, problems

    def _import_entry(self, name: str, meta: dict) -> str:
        """Copy one file or Excel sheet into a new table, and return the table's name."""
        table_name = self.unused_table_name(name)
        TableImporter.create_table(self.db, table_name, meta)
        row_count, col_names = self._describe(quote_name(table_name))
        self.entries[table_name] = {
            **meta,
            "table_name": table_name,
            "rows": row_count,
            "cols": len(col_names),
            "columns": col_names,
        }
        return table_name

    def _describe(self, ref: str) -> tuple[int, list[str]]:
        """Row count and column names of a quoted table reference."""
        row_count = self._scalar(f"SELECT COUNT(*) FROM {ref}")
        col_names = [r[0] for r in self.db.execute(f"DESCRIBE {ref}").fetchall()]
        return row_count, col_names

    def relation(self, name: str) -> Relation:
        """Where a sheet lives in the database."""
        meta = self.entries[name]
        return meta.get("relation") or Relation(self.db_name, "main", meta["table_name"])

    def table_ref(self, name: str) -> str:
        """Quoted SQL reference to a sheet's table."""
        relation = self.relation(name)
        if relation[:2] == (self.db_name, "main"):
            return quote_name(relation.name)
        return relation.sql_ref

    def add_relation(self, relation: Relation) -> str:
        """Make any table or view in the database available as a sheet.

        Returns the sheet name. An existing sheet gets its row count and
        columns refreshed, since SQL may have changed the table.
        """
        if relation.database != self.db_name:
            name = ".".join(relation)
        elif relation.schema != "main":
            name = f"{relation.schema}.{relation.name}"
        else:
            name = relation.name

        row_count, col_names = self._describe(relation.sql_ref)
        self.entries[name] = {
            "path": None,
            "ext": None,
            "sheet_name": name,
            "table_name": relation.name,
            **self.entries.get(name, {}),
            "relation": relation,
            "rows": row_count,
            "cols": len(col_names),
            "columns": col_names,
        }
        self.sheet_count = len(self.entries)
        return name

    def tables(self) -> list[Relation]:
        """Every table in the database, but no views."""
        rows = self.db.execute(
            "SELECT database_name, schema_name, table_name FROM duckdb_tables() "
            "WHERE database_name = current_database() AND NOT internal "
            "ORDER BY schema_name <> 'main', schema_name, table_name"
        ).fetchall()
        return [Relation(*row) for row in rows]

    def read_table(self, relation: Relation) -> pd.DataFrame:
        return self.db.execute(f"SELECT * FROM {relation.sql_ref}").df()

    def get_table_df(self, name: str, limit: int | None = None) -> pd.DataFrame:
        sql = f"SELECT * FROM {self.table_ref(name)}"
        if limit is not None:
            sql += f" LIMIT {int(limit)}"
        return self.db.execute(sql).df()

    def select_sheet(self, name: str):
        """Make a table or view the open one."""
        # Query first: if the table is gone, the open one stays as it was
        row_count, columns = self._describe(self.table_ref(name))
        self.entries[name].update(rows=row_count, cols=len(columns), columns=columns)
        self.current_sheet_name = name
        self.current_columns = columns
        self.data.content = self.sheet_content(name)

    def drop_relation(self, relation: Relation, kind: str):
        """Delete a table or view from the database. `kind` is "table" or "view"."""
        self.db.execute(f"DROP {'VIEW' if kind == 'view' else 'TABLE'} {relation.sql_ref}")
        for name in [name for name in self.entries if self.relation(name) == relation]:
            if name == self.current_sheet_name:
                self.close_sheet()
            else:
                del self.entries[name]
        self.sheet_count = len(self.entries)

    def close_sheet(self):
        """Forget the open table, after it was dropped."""
        self.entries.pop(self.current_sheet_name, None)
        self.sheet_count = len(self.entries)
        self.current_sheet_name = ""
        self.current_columns = []
        self.data.content = None

    @staticmethod
    def sheet_content(name: str) -> GridContent:
        return GridContent(name, sheet=name)

    # --- Rows of a table view ---

    def _content_ref(self, content: GridContent) -> str | None:
        return self.table_ref(content.sheet) if content.sheet is not None else None

    def read_page(self, content: GridContent, size: int) -> GridPage:
        """One page of a content, which is all that is read of a table to show it."""
        return GridReader.read_page(self.db, content, self._content_ref(content), size)

    def read_all(self, content: GridContent, limit: int | None = None) -> pd.DataFrame:
        """Every row (or the first ones) of a content, filtered and sorted."""
        return GridReader.read_all(self.db, content, self._content_ref(content), limit)

    def edit_cell(self, content: GridContent, row_id: int, column: int, text: str | None) -> Step:
        """Change one cell of a table or result. None empties it."""
        if content.frame is not None:
            frame = content.frame
            label = f'the change to "{frame.columns[column]}"'
            old, dtype = frame.iat[row_id, column], frame.dtypes.iloc[column]
            new = CellEditor.parse(frame, column, text)

            def write(value, back_to=None):
                CellEditor.write_frame_cell(frame, row_id, column, value, back_to)

            write(new)
            return Step(label, undo=lambda: write(old, dtype), redo=lambda: write(new))

        sheet, name = content.sheet, self.entries[content.sheet]["columns"][column]

        def read() -> str | None:
            current = self._current_row_id(sheet, row_id)
            return CellEditor.read_table_cell(self.db, self.table_ref(sheet), current, name)

        def change(before: str | None, after: str | None):
            current = self._current_row_id(sheet, row_id)
            moved_to = CellEditor.write_table_cell(
                self.db, self.table_ref(sheet), current, name, before, after
            )
            if moved_to != current:
                self._moved_rows[(sheet, current)] = moved_to

        old_text = read()
        change(old_text, text)
        new_text = read()  # the column's type may write the value in another way
        return Step(
            f'the change to "{name}"',
            undo=lambda: change(new_text, old_text),
            redo=lambda: change(old_text, new_text),
        )

    def _current_row_id(self, sheet: str, row_id: int) -> int:
        while (sheet, row_id) in self._moved_rows:
            row_id = self._moved_rows[(sheet, row_id)]
        return row_id

    def forget_data_history(self):
        """Drop the data view's undo steps, after something changed the tables behind them."""
        self.data.history.clear()
        self._moved_rows.clear()

    def _has_relation(self, name: str) -> bool:
        return name in self.entries or self._scalar(
            "SELECT COUNT(*) FROM information_schema.tables "
            f"WHERE table_schema = 'main' AND lower(table_name) = '{name.lower()}'"
        ) > 0

    def saved_name_error(self, name: str) -> str:
        """Why a new table can't be saved under this name, or "" if it can."""
        table_name = _safe_table_name(name)
        if self._has_relation(table_name):
            return f'"{table_name}" already exists. Pick another name.'
        return ""

    def unused_table_name(self, name: str) -> str:
        """A free table name made from any text."""
        base = candidate = _safe_table_name(name)
        number = 2
        while self._has_relation(candidate):
            candidate = f"{base}_{number}"
            number += 1
        return candidate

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

    def save_database_as(self, target_path: str | Path):
        """Copy the database to a permanent .duckdb file, and work on that from now on.

        If that fails, the database stays open as it was.
        """
        dest = DatabaseFiles.with_suffix(target_path)
        self._refuse_to_lose_session_objects()

        old_path, old_name = self.db_path, self.db_name
        self.db.execute("CHECKPOINT")
        self.db.close()
        try:
            DatabaseFiles.copy(old_path, dest)
            self._connect(dest)
        except (OSError, duckdb.Error):
            self._connect(old_path)
            raise

        self._delete_temp_dir()
        self.db_path = self.source_path = dest
        self.is_temp = False
        self._update_relations(old_name)

    def stop(self):
        """Cut short what the database is doing on another thread, as the app is closing."""
        self._is_stopped = True
        if self.db is not None:
            self.db.interrupt()

    def drop(self):
        """Close the database and delete it: a saved one goes to the recycle bin.

        If that fails, the database stays open as it was.
        """
        if not self.is_temp:
            self.db.execute("CHECKPOINT")  # so everything is in the one file
            self.db.close()
            try:
                DatabaseFiles.move_to_trash(self.db_path)
            except OSError:
                self._connect(self.db_path)
                raise
        self.cleanup()

    def cleanup(self):
        if self.db is not None:
            try:
                self.db.close()
                print("Cleaned up DB")
            except Exception:
                pass
            self.db = None

        self._delete_temp_dir()
        self.db_path = None

    def rename_column(self, content: GridContent, column: int, new_name: str):
        if content.frame is not None:
            names = list(content.frame.columns)
            names[column] = new_name
            content.frame.columns = names
            return
        columns = self.entries[content.sheet]["columns"]
        self.db.execute(
            f"ALTER TABLE {self._content_ref(content)} "
            f"RENAME COLUMN {quote_name(columns[column])} TO {quote_name(new_name)}"
        )
        columns[column] = new_name  # current_columns is this same list
