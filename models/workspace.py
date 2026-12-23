import re
from pathlib import Path
import duckdb
import pandas as pd
from models.catalog import MAIN_SCHEMA, ListedTable, Relation, quote_name
from models.db_connection import ImportRequest, RemoteTable
from models.export_request import ExportRequest
from models.grid import GridContent, GridPage, GridState
from models.header_choice import guess
from models.history import Step
from models.sql_script import SqlScript
from services.catalog_reader import CatalogReader
from services.cell_editor import CellEditor
from services.database_files import DatabaseFiles
from services.excel_reader import ExcelBook
from services.export import Exporter
from services.grid_reader import GridReader
from services.header_changer import HeaderChanger
from services.live_server import Check, LiveServer, no_check
from services.parser import Parser
from services.server_errors import ConnectionFailed
from services.result_table import ResultTable
from services.sql_errors import short_error
from services.table_changer import TableBackups, TableChanger
from services.table_importer import TableImporter


def _safe_table_name(name: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_]+", "_", name.strip()).strip("_").lower()
    if not cleaned or cleaned[0].isdigit():
        cleaned = f"t_{cleaned}"
    return cleaned


class WorkSpace:
    DEFAULT_DB_NAME = "default_db"
    PREVIEW_ROWS = 100  # read of an Excel sheet to show it
    # SQL that can reach tables without naming them
    _WHOLE_CATALOG = (
        r"\b(show|summarize|pragma|database|query|query_table|information_schema|sqlite_master"
        r"|pg_\w+|duckdb_\w+)\b"
    )

    def __init__(self):
        self.db: duckdb.DuckDBPyConnection | None = None
        self.db_path: Path | None = None
        self.db_name = ""
        # The tabs of the SQL editor while this database is active
        self.scripts: list[SqlScript] = []
        self.active_script = 0
        self.is_stopped = False
        self.is_temp: bool = True
        # The file or folder this was opened from, which is the database file if it has one
        self.source_path: Path | None = None
        self._temp_dir: Path | None = None
        self._backups = TableBackups()
        self._results: list[ResultTable] = []  # behind the content of `tool_result`
        self.import_notes: list[str] = []  # about the files that were imported last

        self.entries: dict[str, dict] = {}
        self._clear_sheets()

    def _clear_sheets(self):
        self.entries = {}
        self.sheet_count = 0
        self.current_sheet_name = ""  # the open table
        self.current_columns: list[str] = []
        # Each view with a table keeps its own content and undo steps
        self.data = GridState()
        self.schema = GridState()
        self.schema_sheet = ""  # the table that was open when the schema view was filled
        self.sql_result = GridState()
        self.tool_result = GridState()
        self._moved_rows: dict[tuple[str, int], int] = {}  # (sheet, old row id) -> new id
        # First rows of the open sheet, while it isn't loaded. Never kept for any other sheet.
        self._preview: tuple[str, pd.DataFrame] | None = None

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
        self,
        source: str,
        paths: list[str],
        name: str = DEFAULT_DB_NAME,
        chosen_sheets: dict[str, list[str]] | None = None,
    ) -> tuple[list[str], list[str]]:
        """Import files into a new temporary database. `source` is the file or folder opened.

        Returns the same as import_files().
        """
        self._create_temp_db(name)
        self.source_path = Path(source)
        return self.import_files(paths, chosen_sheets)

    def create_temporary(self, name: str = DEFAULT_DB_NAME):
        """Start with an empty temporary database."""
        self._create_temp_db(name)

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

        for relation in self.tables():
            if relation.schema != MAIN_SCHEMA:
                self.add_relation(relation)

        self.sheet_count = len(self.entries)
        if self.entries:
            self.select_sheet(next(iter(self.entries)))

    # --- Schemas ---

    def schemas(self) -> list[str]:
        """The schemas of the database, "main" first."""
        return CatalogReader.schemas(self.db, self.db_name)

    def create_schema(self, name: str):
        self.db.execute(f"CREATE SCHEMA IF NOT EXISTS {quote_name(self.db_name, name)}")

    def schema_name_error(self, name: str) -> str:
        """Why a new schema can't have this name, or "" if it can."""
        if error := self.database_name_error(name):
            return error
        taken = {schema.lower() for schema in self.schemas()}
        if name.lower() in taken | {"information_schema", "pg_catalog", "temp"}:
            return f'"{name}" already exists. Pick another name.'
        if name.lower() == self.db_name.lower():  # SQL couldn't tell which one is meant
            return "The database already has this name. Pick another one."
        return ""

    def import_files(
        self, paths: list[str], chosen_sheets: dict[str, list[str]] | None = None
    ) -> tuple[list[str], list[str]]:
        """Make a table of every file, and of every (chosen) sheet of an Excel file.

        In a temporary database, Excel sheets are only listed: see load_sheets().
        A database file has to hold its data by itself, so there they are copied now.

        Returns the names of the new tables, and a message for everything that
        could not be imported. One bad file doesn't stop the others. What to know about
        files that were imported is in `import_notes`.
        """
        entries, problems = Parser.scan_files(paths, chosen_sheets)
        self.import_notes = []
        added, copies = [], {}
        for name, meta in entries.items():
            if self.is_stopped:
                break
            try:
                if self.is_temp and meta["ext"] in Parser.EXCEL_EXTS:
                    added.append(self._list_sheet(name, meta, copies))
                else:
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
        self._create_table(table_name, meta)
        return table_name

    def _create_table(self, table_name: str, meta: dict):
        source = {**meta, "is_stopped": lambda: self.is_stopped}
        note = TableImporter.create_table(self.db, table_name, source)
        if note:
            self.import_notes.append(f"{Path(meta['path']).name}: {note}.")
        row_count, col_names = self._describe(quote_name(table_name))
        self.entries[table_name] = {
            **meta,
            "table_name": table_name,
            "rows": row_count,
            "cols": len(col_names),
            "columns": col_names,
        }

    def import_live(
        self, server: LiveServer, request: ImportRequest, check: Check
    ) -> tuple[list[str], list[str]]:
        """Copy tables of a database outside the app into this one.

        `check` is called between them, and can raise to stop. Returns the names of the new
        sheets, and a message for every table that could not be copied.
        """
        added, problems = [], []
        with server.attached_to(self.db, check=check):
            for source_schema, table in request.tables:
                check()
                schema = request.target_schema or source_schema
                try:
                    if schema != MAIN_SCHEMA:
                        self.create_schema(schema)
                    relation = Relation(self.db_name, schema, self._free_name(table, schema))
                    server.copy_to(self.db, server.find(source_schema, table), relation, check)
                except (duckdb.Error, ConnectionFailed) as e:
                    check()
                    problems.append(f"{source_schema}.{table}: {short_error(e)}")
                else:
                    added.append(self.add_relation(relation))
        if added and not self.current_sheet_name:
            self.select_sheet(added[0])
        return added, problems

    # --- Tables that stay on a server ---

    def add_live(self, server: LiveServer, table: RemoteTable) -> str:
        """Make a live table available as a sheet. Returns the name of that."""
        relation = server.relation(table)
        name = ".".join(relation)
        self.entries.setdefault(
            name,
            {
                "path": None,
                "ext": None,
                "sheet_name": name,
                "table_name": table.name,
                "relation": relation,
                "rows": None,
                "columns": [],
            },
        )
        self.entries[name].update(server=server, table=table)
        return name

    def server_of(self, name: str | None) -> LiveServer | None:
        """The server that a sheet is on, None if it is in this database."""
        return self.entries.get(name, {}).get("server")

    def drop_lost_live(self, servers: list[LiveServer]):
        """Forget the sheets of servers that were closed, and of tables that aren't live now."""
        for name in list(self.entries):
            server = self.server_of(name)
            if server is None:
                continue
            if server in servers and self.entries[name]["table"] in server.live:
                continue
            if name == self.current_sheet_name:
                self.close_sheet()
            else:
                del self.entries[name]
        self.sheet_count = len(self.entries)

    def save_to_server(
        self, server: LiveServer, schema: str, name: str, source: pd.DataFrame | Relation, check: Check
    ):
        """Make a new table on a server, from rows in memory or a table of this database."""
        if isinstance(source, Relation):
            self._load_relation(source)
            server.save(self.db, source.sql_ref, schema, name, check)
            return
        self.db.register("_tmp_save", source)
        try:
            server.save(self.db, "_tmp_save", schema, name, check)
        finally:
            self.db.unregister("_tmp_save")

    # --- Excel sheets that are read when they are needed ---

    def _list_sheet(self, name: str, meta: dict, copies: dict[str, Path]) -> str:
        """Make an Excel sheet available as a table, reading only the names of its columns."""
        path = meta["path"]
        with ExcelBook(path) as book:
            sheet = book.sheet(meta["sheet_name"])
            if sheet.is_empty:
                raise ValueError("there is no data in it")
            sheet.head(1)  # may be wider than the names
            columns, row_count = sheet.names(), sheet.row_estimate
        if path not in copies:  # the user may change or delete the file before it is needed
            copies[path] = DatabaseFiles.copy_aside(Path(path), self._temp_dir)
        table_name = self.unused_table_name(name)
        self.entries[table_name] = {
            **meta,
            "copy": str(copies[path]),
            "table_name": table_name,
            "rows": row_count,  # None if the file doesn't say
            "cols": len(columns),
            "columns": columns,
        }
        return table_name

    def is_pending(self, name: str | None) -> bool:
        """Whether a sheet is only listed, so its rows are not in the database yet."""
        return "copy" in self.entries.get(name, {})

    def pending_names(self) -> list[str]:
        return [name for name in self.entries if self.is_pending(name)]

    def listed_tables(self) -> list[ListedTable]:
        return [
            ListedTable(self.relation(name), tuple(meta["columns"]), meta["rows"])
            for name, meta in self.entries.items()
            if self.is_pending(name)
        ]

    def pending_names_in(self, sql: str) -> list[str]:
        """The listed sheets that this SQL may read. Errs on the side of too many."""
        if re.search(self._WHOLE_CATALOG, sql, re.IGNORECASE):
            return self.pending_names()
        text = sql.lower()
        return [name for name in self.pending_names() if name.lower() in text]

    def tables_named_in(self, sql: str) -> list[str]:
        """The known tables whose names are in this SQL."""
        words = set(re.findall(r"\w+", sql.lower()))
        return [name for name in self.entries if name.lower() in words]

    def files_of(self, names: list[str]) -> set[Path]:
        """The files that tables were imported from."""
        return {Path(self.entries[name]["path"]) for name in names if name in self.entries}

    def load_sheets(self, names: list[str]):
        """Copy listed sheets into the database, so that every row of them can be used."""
        for name in names:
            if not self.is_pending(name):
                continue
            meta = dict(self.entries[name])
            try:
                self._create_table(name, meta)
            except (duckdb.Error, InterruptedError):
                raise
            except Exception as e:  # a damaged file can fail in any way
                raise ValueError(Parser.problem(meta["path"], e, meta["sheet_name"])) from e
            copy = self.entries[name].pop("copy")
            if self._preview is not None and self._preview[0] == name:
                self._preview = None
            if name == self.current_sheet_name:
                self.current_columns = self.entries[name]["columns"]
            self._delete_unused_copy(copy)

    def _delete_unused_copy(self, copy: str):
        if all(meta.get("copy") != copy for meta in self.entries.values()):
            Path(copy).unlink(missing_ok=True)

    def _read_preview(self, name: str) -> pd.DataFrame:
        """The first rows of a listed sheet. Those of the sheet before it are let go."""
        if self._preview is None or self._preview[0] != name:
            self._preview = None
            meta = self.entries[name]
            with ExcelBook(meta["copy"]) as book:
                frame = book.sheet(meta["sheet_name"]).head(self.PREVIEW_ROWS)
            meta.update(columns=frame.columns.tolist(), cols=len(frame.columns))
            if len(frame) < self.PREVIEW_ROWS:
                meta["rows"] = len(frame)  # that was all of it
            elif meta["rows"] is not None and meta["rows"] <= len(frame):
                meta["rows"] = None  # the file states a size that can't be right
            self._preview = (name, frame)
        return self._preview[1]

    def _preview_page(self, content: GridContent, size: int) -> GridPage:
        name = content.sheet
        frame = self._read_preview(name).head(size)
        total = self.entries[name]["rows"]
        is_all = total == len(frame)
        return GridPage(
            rows=frame,
            row_ids=list(range(len(frame))),  # the same as in the table made from the sheet
            total_rows=len(frame) if total is None else total,
            page_count=1 if is_all else 2 if total is None else max(2, -(-total // size)),
            can_edit=True,
            is_preview=not is_all,
            is_estimate=total is not None and total > self.PREVIEW_ROWS,
        )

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
        if self.is_pending(name):
            return name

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
        listed = [self.relation(name) for name in self.pending_names()]
        return sorted(
            [*listed, *(Relation(*row) for row in rows)],
            key=lambda table: (table.schema != "main", table.schema, table.name),
        )

    def export_table(self, relation: Relation, request: ExportRequest) -> list[Path]:
        """Write every row of a table or view to a file, and return the file."""
        self._load_relation(relation)
        db = self._db_of(relation)
        return Exporter.export_relation(db, relation.name, relation.sql_ref, request)

    def read_table(self, relation: Relation) -> pd.DataFrame:
        self._load_relation(relation)
        return self.db.execute(f"SELECT * FROM {relation.sql_ref}").df()

    def _db_of(self, relation: Relation) -> duckdb.DuckDBPyConnection:
        """The connection that can read a table: this database, or that of its server."""
        for name in self.entries:
            server = self.server_of(name)
            if server is not None and server.alias == relation.database:
                return server.db
        return self.db

    def _load_relation(self, relation: Relation):
        if relation[:2] == (self.db_name, "main"):
            self.load_sheets([relation.name])

    def get_table_df(self, name: str, limit: int | None = None) -> pd.DataFrame:
        self.load_sheets([name])
        sql = f"SELECT * FROM {self.table_ref(name)}"
        if limit is not None:
            sql += f" LIMIT {int(limit)}"
        return self._db_of(self.relation(name)).execute(sql).df()

    def write_parquet(self, name: str, path: Path) -> int:
        """Write every row of a table to a file, without reading them into memory.

        Returns how many there are.
        """
        self.load_sheets([name])
        return self.copy_to_parquet(self._db_of(self.relation(name)), self.table_ref(name), path)

    @staticmethod
    def copy_to_parquet(db: duckdb.DuckDBPyConnection, ref: str, path: Path) -> int:
        target = str(path).replace("'", "''")
        copy = f"COPY (SELECT * FROM {ref}) TO '{target}' (FORMAT PARQUET)"
        return db.execute(copy).fetchall()[0][0]

    def count_rows(self, name: str) -> int:
        """How many rows a table has, once all of it is in the database."""
        self.load_sheets([name])
        db = self._db_of(self.relation(name))
        return db.execute(f"SELECT COUNT(*) FROM {self.table_ref(name)}").fetchall()[0][0]

    def select_sheet(self, name: str, check: Check = no_check):
        """Make a table or view the open one. `check` can raise to stop reading a server."""
        server = self.server_of(name)
        if server is not None:
            table = self.entries[name]["table"]
            server.prepare(table, check)
            columns = [column for column, _ in server.live[table]]
            self.entries[name].update(cols=len(columns), columns=columns)
            self._preview = None
        elif self.is_pending(name):
            self._read_preview(name)
            columns = self.entries[name]["columns"]
        else:
            # Query first: if the table is gone, the open one stays as it was
            row_count, columns = self._describe(self.table_ref(name))
            self.entries[name].update(rows=row_count, cols=len(columns), columns=columns)
            self._preview = None
        self.current_sheet_name = name
        self.current_columns = columns
        self.data.content = self.sheet_content(name)

    def drop_relation(self, relation: Relation, kind: str):
        """Delete a table or view from the database. `kind` is "table" or "view"."""
        copies = [self.entries[name]["copy"] for name in self.pending_names()
                  if self.relation(name) == relation]
        if not copies:
            self.db.execute(f"DROP {'VIEW' if kind == 'view' else 'TABLE'} {relation.sql_ref}")
        for name in [name for name in self.entries if self.relation(name) == relation]:
            if name == self.current_sheet_name:
                self.close_sheet()
            else:
                del self.entries[name]
        for copy in copies:
            self._delete_unused_copy(copy)
        self.sheet_count = len(self.entries)

    def close_sheet(self):
        """Forget the open table, after it was dropped."""
        self.entries.pop(self.current_sheet_name, None)
        self.sheet_count = len(self.entries)
        self.current_sheet_name = ""
        self.current_columns = []
        self.data.content = None
        self._preview = None

    def sheet_content(self, name: str) -> GridContent:
        # Rows of a server have no fixed number to change them by, so that takes SQL
        return GridContent(name, sheet=name, read_only=self.server_of(name) is not None)

    # --- Rows of a table view ---

    def keep_result(self, table: ResultTable | None):
        """Remember the result on disk that is shown now, and delete those before it."""
        for old in self._results:
            if old is not table:
                old.close()
        self._results = [table] if table is not None else []

    def _connection(self, content: GridContent) -> duckdb.DuckDBPyConnection:
        """The database that the rows of a content are in."""
        if content.table is not None:
            return content.table.db
        server = self.server_of(content.sheet)
        return self.db if server is None else server.db

    def _content_ref(self, content: GridContent) -> str | None:
        if content.table is not None:
            return content.table.REF
        if content.sheet is None:
            return None
        self.load_sheets([content.sheet])
        return self.table_ref(content.sheet)

    def read_page(self, content: GridContent, size: int) -> GridPage:
        """One page of a content, which is all that is read of a table to show it."""
        if self.is_pending(content.sheet) and self.is_first_page(content):
            return self._preview_page(content, size)
        ref = self._content_ref(content)
        return GridReader.read_page(self._connection(content), content, ref, size)

    @staticmethod
    def is_first_page(content: GridContent) -> bool:
        """Whether the first rows of the table are enough to show this."""
        return not content.where.strip() and content.order_by is None and content.page == 0

    def read_all(self, content: GridContent, limit: int | None = None) -> pd.DataFrame:
        """Every row (or the first ones) of a content, filtered and sorted."""
        ref = self._content_ref(content)
        return GridReader.read_all(self._connection(content), content, ref, limit)

    def edit_cell(self, content: GridContent, row_id: int, column: int, text: str | None) -> Step:
        """Change one cell of a table. None empties it."""
        self._check_editable(content)
        sheet, ref = content.sheet, self._content_ref(content)
        name = self.entries[sheet]["columns"][column]

        def read() -> str | None:
            return CellEditor.read_cell(self.db, ref, self._current_row_id(sheet, row_id), name)

        def change(before: str | None, after: str | None):
            current = self._current_row_id(sheet, row_id)
            moved_to = CellEditor.write_cell(self.db, ref, current, name, before, after)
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

    @staticmethod
    def _check_editable(content: GridContent):
        if not content.is_editable:
            raise ValueError("only tables of the database can be changed here, not results")

    def _current_row_id(self, sheet: str, row_id: int) -> int:
        while (sheet, row_id) in self._moved_rows:
            row_id = self._moved_rows[(sheet, row_id)]
        return row_id

    def forget_data_history(self):
        """Drop the data view's undo steps, after something changed the tables behind them."""
        self.data.history.clear()
        self._moved_rows.clear()
        self._backups.clear()

    # --- Changing columns and rows of a table ---

    def can_undo_changes(self, sheet: str) -> bool:
        """Whether the changes below can be undone. Tables with keys or other rules can't."""
        self.load_sheets([sheet])
        return TableChanger.is_plain(self.db, self.relation(sheet), self.db_name)

    def count_misfits(self, sheet: str, column: int, type_id: str) -> tuple[int, str]:
        """How many values would be lost by change_type(), and one of them."""
        self.load_sheets([sheet])
        name = self.entries[sheet]["columns"][column]
        return TableChanger.count_misfits(
            self.db, self.table_ref(sheet), name, TableChanger.column_type(type_id)
        )

    def change_type(self, sheet: str, column: int, type_id: str) -> Step | None:
        """Convert a column. Values that don't fit the new type become empty."""
        self.load_sheets([sheet])
        name, new_type = self.entries[sheet]["columns"][column], TableChanger.column_type(type_id)
        ref, quoted = self.table_ref(sheet), quote_name(name)
        value = TableChanger.converted(name, new_type)
        return self._change_table(
            sheet,
            f'changing the type of "{name}"',
            f"SELECT * REPLACE (CAST({value} AS {new_type.sql}) AS {quoted}) FROM {ref}",
            f"ALTER TABLE {ref} ALTER COLUMN {quoted} SET DATA TYPE {new_type.sql} USING {value}",
        )

    def drop_column(self, sheet: str, column: int) -> Step | None:
        self.load_sheets([sheet])
        columns = self.entries[sheet]["columns"]
        if len(columns) == 1:
            raise ValueError("a table needs at least one column")
        ref, quoted = self.table_ref(sheet), quote_name(columns[column])
        return self._change_table(
            sheet,
            f'dropping "{columns[column]}"',
            f"SELECT * EXCLUDE ({quoted}) FROM {ref}",
            f"ALTER TABLE {ref} DROP COLUMN {quoted}",
        )

    def drop_rows(self, sheet: str, row_ids: list[int]) -> Step | None:
        self.load_sheets([sheet])
        ref = self.table_ref(sheet)
        ids = ", ".join(str(int(self._current_row_id(sheet, row_id))) for row_id in row_ids)
        what = "a row" if len(row_ids) == 1 else f"{len(row_ids)} rows"
        return self._change_table(
            sheet,
            f"dropping {what}",
            f"SELECT * FROM {ref} WHERE rowid NOT IN ({ids})",
            f"DELETE FROM {ref} WHERE rowid IN ({ids})",
        )

    def first_rows(self, sheet: str, count: int) -> list[list[str | None]]:
        self.load_sheets([sheet])
        return HeaderChanger.first_rows(self.db, self.table_ref(sheet), count)

    HEADER_EXTS = {".csv", ".txt", *Parser.EXCEL_EXTS}  # files that may have none
    HEADER_ROWS = 1000  # searched for the names

    def header_guess(self, sheet: str) -> str | None:
        """What was probably read wrong about the header of an imported file, None if nothing."""
        meta = self.entries[sheet]
        names = meta["columns"]
        if meta["ext"] not in self.HEADER_EXTS or not names:
            return None
        if self.is_pending(sheet):  # its first row always has the names
            return guess(names, [], set())
        if meta["ext"] == ".txt" and len(names) == 1:
            return None  # lines of text, not a table
        ref = self.table_ref(sheet)
        rows = self.first_rows(sheet, 1)
        if not rows:
            return None
        found = self.db.execute(
            "SELECT "
            + ", ".join(f"coalesce(bool_or(CAST({quote_name(n)} AS VARCHAR) = ?), false)" for n in names)
            + f" FROM (SELECT * FROM {ref} LIMIT {self.HEADER_ROWS})",
            names,
        ).fetchall()[0]
        return guess(names, rows[0], {name for name, is_in in zip(names, found) if is_in})

    def change_header(self, sheet: str, choice: str) -> Step:
        """Make the first row the column names, or the names the first row."""
        if not self.can_undo_changes(sheet):
            raise ValueError("this table has keys, indexes or other rules that would be lost")
        select = HeaderChanger.select(self.db, self.table_ref(sheet), choice)
        return self._change_table(sheet, "changing the header row", select, "")

    def _change_table(self, sheet: str, label: str, select: str, in_place: str) -> Step | None:
        """Write a table anew from a SELECT, which can be undone. Returns the undo step.

        A table with keys or other rules is changed in place instead, without an undo step.
        """
        ref = self.table_ref(sheet)
        if not self.can_undo_changes(sheet):
            self.db.execute(in_place)
            self.forget_data_history()
            self._refresh_columns(sheet)
            return None

        # Writing a table numbers its rows from 0. Earlier steps know rows by their number,
        # so they stay usable only if it was numbered like that already.
        if not TableChanger.has_plain_row_ids(self.db, ref):
            self.forget_data_history()
        backup = self._backups.save(self.db, ref)

        def change():
            self.db.execute(f"CREATE OR REPLACE TABLE {ref} AS {select}")
            self._refresh_columns(sheet)

        def restore():
            self._backups.restore(self.db, ref, backup)
            self._refresh_columns(sheet)

        change()
        return Step(label, undo=restore, redo=change)

    def _refresh_columns(self, sheet: str):
        row_count, columns = self._describe(self.table_ref(sheet))
        self.entries[sheet].update(rows=row_count, cols=len(columns), columns=columns)
        if sheet == self.current_sheet_name:
            self.current_columns = columns

    def _has_relation(self, name: str, schema: str) -> bool:
        if schema == MAIN_SCHEMA and name in self.entries:
            return True
        # A temporary table would hide one in "main" with the same name
        count = self.db.execute(
            "SELECT COUNT(*) FROM information_schema.tables "
            "WHERE lower(table_name) = lower(?) AND lower(table_schema) = lower(?) "
            "AND table_catalog IN (?, 'temp')",
            [name, schema, self.db_name],
        ).fetchall()[0][0]
        return count > 0

    def saved_name_error(self, name: str, schema: str = MAIN_SCHEMA) -> str:
        """Why a new table can't be saved under this name, or "" if it can."""
        table_name = _safe_table_name(name)
        if self._has_relation(table_name, schema):
            where = "" if schema == MAIN_SCHEMA else f' in "{schema}"'
            return f'"{table_name}" already exists{where}. Pick another name.'
        return ""

    @staticmethod
    def safe_table_name(name: str) -> str:
        """What a table is called that gets this name."""
        return _safe_table_name(name)

    def unused_table_name(self, name: str, schema: str = MAIN_SCHEMA) -> str:
        """A free table name made from any text."""
        return self._free_name(_safe_table_name(name), schema)

    def _free_name(self, name: str, schema: str) -> str:
        """The name itself, or with a number if the schema has a table with it."""
        base = candidate = name
        number = 2
        while self._has_relation(candidate, schema):
            candidate = f"{base}_{number}"
            number += 1
        return candidate

    def add_saved_sheet(self, name: str, df: pd.DataFrame, schema: str = MAIN_SCHEMA) -> str:
        """Save rows as a new table. Returns the name of its sheet."""
        table_name = _safe_table_name(name)
        relation = Relation(self.db_name, schema, table_name)
        self.db.register("_tmp_save", df)
        try:
            self.db.execute(f"CREATE TABLE {relation.sql_ref} AS SELECT * FROM _tmp_save")
        finally:
            self.db.unregister("_tmp_save")
        if schema != MAIN_SCHEMA:
            return self.add_relation(relation)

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
        self.load_sheets(self.pending_names())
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

    def interrupt(self):
        """Cut short what the database is doing on another thread. It stays open."""
        if self.db is not None:
            self.db.interrupt()

    def stop(self):
        """Cut short what the database is doing on another thread, as the app is closing."""
        self.is_stopped = True
        self.interrupt()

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
            except Exception:
                pass
            self.db = None

        self.keep_result(None)
        self._backups.clear()
        self._delete_temp_dir()
        self.db_path = None

    def rename_column(self, content: GridContent, column: int, new_name: str):
        self._check_editable(content)
        ref, columns = self._content_ref(content), self.entries[content.sheet]["columns"]
        self.db.execute(
            f"ALTER TABLE {ref} "
            f"RENAME COLUMN {quote_name(columns[column])} TO {quote_name(new_name)}"
        )
        columns[column] = new_name  # current_columns is this same list
