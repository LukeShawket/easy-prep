import re
from collections.abc import Callable
from contextlib import ExitStack
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from time import perf_counter
from typing import Any

import duckdb
import pandas as pd
from PyQt6.QtCore import QEventLoop, Qt
from PyQt6.QtWidgets import QFileDialog

from controllers.data_controller import DataController
from controllers.grid_controller import GridController
from controllers.log_controller import LogController
from controllers.result_controller import ResultController
from controllers.schema_controller import SchemaController
from controllers.usage_controller import UsageController
from models.catalog import (
    MAIN_SCHEMA,
    CatalogNode,
    DatabaseNode,
    Relation,
    ServerNode,
)
from models.completion import ColumnInfo, SchemaSnapshot, TableInfo
from models.db_connection import DbConnection, ImportRequest, RemoteTable
from models.export_request import ExportRequest
from models.grid import GridContent
from models.import_item import ImportItem
from models.log import LogModel
from models.plugin_changes import PluginChanges, PluginRow
from models.run_log import CANCELLED, FAILED, SUCCESS, RunEntry
from models.save_target import SaveTarget
from models.settings import AppSettings
from models.table_choice import TableChoice
from models.table_source import TableSource
from models.sql_script import SqlScript
from models.usage import EXPORT, IMPORT, SQL, TOOL, UsageLog
from models.workspace import WorkSpace
from services.cancellation import Cancellation, TaskCancelled
from services.catalog_reader import CatalogReader
from services.database_files import DatabaseFiles
from services.db_connector import DbConnector
from services.export import Exporter, ExportTable
from services.live_server import LiveServer
from services.parser import Parser
from services.print_html import PrintHtml
from services.schema_reader import SchemaReader
from services.server_errors import ConnectionFailed
from services.sql_completer import SQLCompleter
from services.sql_errors import short_error
from services.sql_executor import SQLExecutor, SQLOutcome
from services.plugin_installer import PluginInstaller
from services.plugin_loader import is_built_in, load_plugins, plugin_key
from services.plugin_process import PluginProcess
from services.plugin_runner import PluginRun, PluginRunner
from services.plugin_schema import PluginSchema
from services.when import when_text
from views.add_sheet_dialog import AddSheetDialog
from views.confirm_dialog import ConfirmDialog
from views.connections_window import ConnectionsWindow
from views.export_dialog import ExportDialog, TableExportDialog
from views.import_dialog import ImportDialog
from views.message_dialog import MessageDialog
from views.name_dialog import NameDialog
from views.password_dialog import PasswordDialog
from views.plugins_window import PluginsWindow
from views.print_dialog import PrintDialog
from views.settings_window import SettingsWindow
from views.theme import theme_manager


class AppController:
    START_DIR = Path.home() / "Downloads"  # where the open dialogs begin
    DATABASES_DIR = Path.home() / ".easyprep" / "databases"
    DATA_PATTERNS = " ".join(sorted(f"*{ext}" for ext in Parser.SUPPORTED_EXTS))
    QUICK_SECONDS = 0.1  # tasks this short end before the window would be locked
    CLOSE_WAIT_MS = 10_000
    MAX_PROBLEMS = 8  # listed in one message
    MAX_HEADER_QUESTIONS = 5  # after one import
    MAX_PRINTED_CELLS = 10_000  # laying out more would keep the user waiting

    def __init__(self, window, databases, worker, memory, logs: LogModel, usage: UsageLog):
        self.win = window
        self.log = LogController(
            window, logs, memory.settings, check_target=databases.check_not_original
        )
        self._is_busy = False  # a slow task is running
        self._is_closed = False
        self._opening: WorkSpace | None = None  # being loaded, so not in the list yet
        self.databases = databases
        self.worker = worker
        self.memory = memory

        self.apps, plugin_problems = load_plugins()
        self._plugin = None  # the tool that is open in the Actions view
        self._schema = SchemaSnapshot()  # names the SQL editor can suggest

        dash = window.dashboard_page
        self.data = DataController(
            window, databases, self.log, on_schema_changed=self.refresh_catalog
        )
        self.schema = SchemaController(window, databases, self.log)
        self.sql_result = ResultController(
            window, databases, self.log, dash.sql_page, lambda work_space: work_space.sql_result
        )
        self.tool_result = ResultController(
            window, databases, self.log, dash.tool_page, lambda work_space: work_space.tool_result
        )
        self.connector = DbConnector()
        self.usage = usage
        self.usage_time = UsageController(
            window, usage, lambda: self._plugin.b_name if self._plugin else None
        )
        self._wire_signals()
        self.go_home()
        for problem in plugin_problems:
            self.log.error(f"Could not load {problem}")

    @property
    def work_space(self) -> WorkSpace:
        """The active database."""
        return self.databases.active

    def _wire_signals(self):
        tb = self.win.title_bar
        home = self.win.home_page
        dash = self.win.dashboard_page

        # Title bar
        tb.btn_home.clicked.connect(self.go_home)
        tb.btn_back.clicked.connect(self.go_to_workspace)
        tb.act_open_file.triggered.connect(self.open_file_dialog)
        tb.act_open_folder.triggered.connect(self.open_folder_dialog)
        tb.act_new_temp.triggered.connect(self.open_temp_database)
        tb.act_new_database.triggered.connect(self.create_database)
        tb.btn_recent.clicked.connect(self.open_recent)
        tb.act_import_files.triggered.connect(self.import_into_current_db)
        tb.act_import_folder.triggered.connect(self.import_folder_into_current_db)
        tb.act_export_data.triggered.connect(self.open_export_dialog)
        tb.btn_quick_export.clicked.connect(self.quick_export)
        tb.show_quick_export(self.memory.settings.quick_export_rows)
        tb.btn_print.clicked.connect(self.open_print_dialog)
        tb.btn_add_plugins.clicked.connect(self.open_plugins_window)
        tb.btn_settings.clicked.connect(self.open_settings)
        tb.btn_connect_db.clicked.connect(lambda: self.open_connections())

        # Queued, so the program the files come from doesn't wait for our dialogs
        self.win.paths_dropped.connect(self.open_dropped, Qt.ConnectionType.QueuedConnection)

        # Home page
        home.open_file_requested.connect(self.open_file_dialog)
        home.open_folder_requested.connect(self.open_folder_dialog)
        home.recent_selected.connect(self.open_recent_path)
        home.server_selected.connect(self.connect_server)

        # Dashboard
        dash.action_selected.connect(self.on_action_selected)
        dash.add_plugins_requested.connect(self.open_plugins_window)
        dash.db_panel.open_requested.connect(self.open_relation)
        dash.db_panel.query_requested.connect(self.query_relation)
        dash.db_panel.refresh_requested.connect(self.refresh_catalog)
        dash.db_panel.info_requested.connect(self.schema.show_database_info)
        dash.db_panel.schema_requested.connect(
            lambda relation: self.schema.show_table(relation, self._find_live(relation)[0])
        )
        dash.db_panel.new_schema_requested.connect(self.create_schema)
        dash.db_panel.rename_requested.connect(self.rename_database)
        dash.db_panel.select_requested.connect(self.select_database)
        dash.db_panel.save_requested.connect(self.save_database_dialog)
        dash.db_panel.create_requested.connect(self.create_database)
        dash.db_panel.drop_requested.connect(self.drop_database)
        dash.db_panel.export_requested.connect(self.export_table)
        dash.db_panel.drop_table_requested.connect(self.drop_table)
        dash.db_panel.header_requested.connect(self.ask_header)
        dash.db_panel.copy_to_server_requested.connect(self.copy_to_server)
        dash.db_panel.connect_requested.connect(self.connect_server)
        dash.db_panel.server_tables_requested.connect(self.show_server_tables)
        dash.db_panel.disconnect_requested.connect(self.disconnect_server)
        dash.db_panel.live_removed.connect(self.remove_live)
        dash.db_panel.copy_live_requested.connect(self.copy_live)
        dash.tab_opened.connect(self.fill_open_view)
        dash.btn_run.clicked.connect(self.run_current_view)
        dash.btn_clear.clicked.connect(self.clear_current_view)
        dash.btn_format_sql.clicked.connect(dash.sql_editor.format_sql)
        dash.btn_load_sql.clicked.connect(self.load_sql_file)
        dash.btn_save_sql.clicked.connect(self.save_sql_file)
        dash.btn_save.clicked.connect(self.open_save_sheet_dialog)
        dash.undo_requested.connect(self.undo)
        dash.redo_requested.connect(self.redo)
        dash.center_stack.currentChanged.connect(self.sync_undo_buttons)
        dash.sql_editor.undo_changed.connect(self.sync_undo_buttons)
        for grid in (self.data, self.schema, self.sql_result, self.tool_result):
            grid.on_history_changed = self.sync_undo_buttons
            grid.run_task = self.run_and_wait
        for result in (self.schema, self.sql_result, self.tool_result):
            result.view.export_requested.connect(self.open_export_dialog)
            result.view.print_requested.connect(self.open_print_dialog)
            result.view.reload_requested.connect(result.reload)
        self.sync_undo_buttons()
        dash.sql_editor.completion_requested.connect(self.suggest_sql)
        dash.sql_editor.run_requested.connect(self.run_sql_query)

    # --- Navigation & Open ---

    def _show_recent(self):
        self.win.home_page.show_recent(
            [(path, when_text(self.memory.last_opened(path))) for path in self.memory.recent_files],
            [(c.id, c.name, c.address, c.engine.label) for c in self.connector.connections],
        )

    def go_home(self):
        self._show_recent()
        self.win.stack.setCurrentIndex(0)
        self.win.title_bar.set_workspace_mode(False, can_go_back=self.work_space.db is not None)
        self.usage_time.show_report()

    def go_to_workspace(self):
        self.win.stack.setCurrentIndex(1)
        self.win.title_bar.set_workspace_mode(True)

    def open_recent(self):
        """Go back to the file or database that was worked on last."""
        path = self.memory.get_last_file()
        if path is None:
            MessageDialog.show_message(
                self.win, "No Recent Files", "Files you open will be remembered here."
            )
        else:
            self.open_recent_path(path)

    def open_recent_path(self, path: str):
        """Open something from the recent list, or drop it from there if it is gone."""
        if not Path(path).exists():
            self.memory.remove_recent_file(path)
            self._show_recent()
            MessageDialog.show_message(
                self.win,
                "File Not Found",
                f'"{Path(path).name}" was moved or deleted, '
                "so it was removed from your recent files.",
            )
            return

        key = self.databases.find(path)
        if key is None:
            self.parse_file(path)
        else:  # still open, with any changes the user made
            self.memory.add_recent_file(path)
            self.select_database(key)
            self.go_to_workspace()

    def open_file_dialog(self):
        path, _ = QFileDialog.getOpenFileName(
            self.win,
            "Open File or Database",
            str(self.START_DIR),
            f"All Supported (*.duckdb {self.DATA_PATTERNS});;"
            "DuckDB Database (*.duckdb);;"
            f"Data Files ({self.DATA_PATTERNS});;"
            "All Files (*)",
        )
        if path:
            self.parse_file(path)

    def open_folder_dialog(self):
        folder = QFileDialog.getExistingDirectory(
            self.win, "Open Folder", str(self.START_DIR)
        )
        if folder:
            self.parse_file(folder)

    def open_dropped(self, paths: list[str]):
        """Files or folders were dropped on the window.

        In a workspace they are added to the open database, and elsewhere
        they are opened as a new one.
        """
        if self._is_busy:
            self.log.warning("Wait until the current task is done, then try again.")
        elif any(self._is_database(path) for path in paths):
            if len(paths) == 1:
                self.parse_file(paths[0])
            else:
                MessageDialog.show_message(
                    self.win, "One Database at a Time", "Drop a database file by itself to open it."
                )
        elif self.win.stack.currentWidget() is self.win.dashboard_page:
            self.import_files(paths)
        else:
            self.open_files(paths)

    @staticmethod
    def _is_database(path: str) -> bool:
        target = Path(path)
        return target.suffix.lower() == ".duckdb" and target.is_file()

    def parse_file(self, path: str):
        """Open a file, folder or database next to the ones that are open."""
        if not self._is_database(path):
            self.open_files([path])
            return

        key = self.databases.find(path)
        if key is not None:
            self.memory.add_recent_file(path)
            self.select_database(key)
            self.go_to_workspace()
            return

        work_space = self._opening = WorkSpace()
        self._run_alone(
            lambda: work_space.open_existing_database(path),
            lambda _: self._add_workspace(work_space),
            lambda error: work_space.cleanup(),
            f"Opening {Path(path).name}...",
        )

    def open_files(self, sources: list[str]):
        """Load data files, and what the user picks from folders, into a new database."""
        items = self._pick_items(sources)
        if not items:
            return
        paths, sheets = self._paths_and_sheets(items)
        work_space = self._opening = WorkSpace()
        name = self.databases.unused_name(WorkSpace.DEFAULT_DB_NAME)

        def on_loaded(result):
            added, problems = result
            self._count_import(work_space, paths, added)
            if added:
                self._add_workspace(work_space, sources)
            else:
                work_space.cleanup()
                self.log.warning("Nothing was imported.")
            self._report_import(work_space, problems)
            if added:
                self._ask_unsure_headers(added)

        def on_failed(error: Exception):
            self.usage.add_failure(IMPORT, error, len(paths))
            work_space.cleanup()

        what = Path(sources[0]).name if len(sources) == 1 else f"{len(paths)} files"
        self._run_alone(
            lambda: work_space.load_from_source(sources[0], paths, name, sheets),
            on_loaded,
            on_failed,
            f"Loading {what}...",
        )

    def _pick_items(self, sources: list[str]) -> list[ImportItem]:
        """What to import. Asks which files and sheets if there are several, or for a folder.

        Empty if there is nothing, or the user cancelled.
        """
        paths, has_folder = [], False
        for source in sources:
            folder = Path(source)
            if not folder.is_dir():
                paths.append(source)
                continue
            name = folder.name or source  # a drive has no name
            try:
                files = Parser.find_files(folder)
            except OSError as e:
                self.log.error(f"Could not read the folder: {e}", e)
                MessageDialog.show_message(self.win, "Could Not Read Folder", str(e))
                continue
            if not files:
                MessageDialog.show_message(
                    self.win,
                    "No Data Files Found",
                    f'"{name}" has no CSV, Excel, Parquet, JSON or text files directly inside it.',
                )
                continue
            has_folder = True
            paths.extend(file.path for file in files)
        if not paths:
            return []

        try:
            items = self.run_and_wait(lambda: Parser.list_items(paths), "Looking into the files...")
        except (OSError, ValueError, duckdb.Error) as e:
            self.log.error(f"Could not read the files: {e}", e)
            return []
        if has_folder or len(items) > 1:
            title = Path(sources[0]).name if len(sources) == 1 else f"{len(paths)} files"
            dialog = ImportDialog(title or sources[0], items, parent=self.win)
            if not dialog.exec():
                return []
            items = dialog.items()
        self.databases.protect([item.path for item in items])
        return items

    @staticmethod
    def _paths_and_sheets(items: list[ImportItem]) -> tuple[list[str], dict[str, list[str]]]:
        """The files of the items, and the chosen sheets of those that have several."""
        sheets: dict[str, list[str]] = {}
        for item in items:
            if item.sheet is not None:
                sheets.setdefault(str(Path(item.path)), []).append(item.sheet)
        return list(dict.fromkeys(item.path for item in items)), sheets

    def _count_import(self, work_space: WorkSpace, paths: list[str], added: list[str]):
        """Record which files became tables."""
        imported = work_space.files_of(added)
        self.usage.add_run(IMPORT, count=len(imported))
        self.usage.add_failure(IMPORT, count=len(paths) - len(imported))
        for path in imported:
            self.usage.add_format(path.suffix)

    def _report_import(self, work_space: WorkSpace, problems: list[str]):
        """Tell the user which files could not be imported, or not quite as they are."""
        for note in work_space.import_notes:
            self.log.warning(note)
        if not problems:
            return
        for problem in problems:
            self.log.error(f"Not imported: {problem}")
        lines = problems[: self.MAX_PROBLEMS]
        if len(problems) > len(lines):
            lines.append(f"... and {len(problems) - len(lines)} more")
        MessageDialog.show_message(self.win, "Some Data Was Not Imported", "\n\n".join(lines))

    def _run_alone(
        self,
        task,
        on_success,
        on_failure,
        text: str,
        failure_text: str = "",
        cancellation: Cancellation | None = None,
        is_reload: bool = False,
    ):
        """Run a slow task in the background, with the window locked meanwhile.

        on_success gets what the task returned, and on_failure the exception.
        With a cancellation the user can stop it, and on_failure gets a TaskCancelled.
        The task may use a database connection that the window's widgets use too.
        """

        def finish(then, outcome):
            if self._is_closed:
                return
            self._is_busy = False
            self._opening = None
            self.win.set_locked(False)
            self.log.end_task()
            then(outcome)

        def fail(error: Exception):
            on_failure(error)
            if isinstance(error, TaskCancelled):
                self.log.info("Cancelled")
            else:
                self.log.error(failure_text + short_error(error), error)

        self._is_busy = True
        self.log.start_task(text, cancellation.request if cancellation else None, is_reload)
        work = (lambda: cancellation.run(task)) if cancellation else task
        done = self.worker.run(
            work, lambda result: finish(on_success, result), lambda error: finish(fail, error)
        )
        if not done.wait(self.QUICK_SECONDS):  # else the window would only flicker
            self.win.set_locked(True)

    def run_and_wait(
        self, task: Callable[[], Any], text: str, cancellation: Cancellation | None = None
    ) -> Any:
        """Run a task that may be slow, and return its result or raise its exception.

        It runs in the background with the window locked, like _run_alone(), but the
        caller goes on only after it. Meant for a step in the middle of something.
        With a cancellation the user can stop it, which raises a TaskCancelled.
        """
        if self._is_busy:
            raise ValueError("another task is still running")
        loop, results, errors = QEventLoop(), [], []
        self._is_busy = True
        self.log.start_task(text, cancellation.request if cancellation else None)
        done = self.worker.run(
            (lambda: cancellation.run(task)) if cancellation else task,
            lambda result: (results.append(result), loop.quit()),
            lambda error: (errors.append(error), loop.quit()),
        )
        if not done.wait(self.QUICK_SECONDS):
            self.win.set_locked(True)
        loop.exec()
        if self._is_closed or not (results or errors):
            raise InterruptedError("the app is closing")
        self._is_busy = False
        self.win.set_locked(False)
        self.log.end_task()
        if errors:
            raise errors[0]
        return results[0]

    def close(self):
        """Stop everything and close the databases, because the window is closing."""
        self._is_closed = True
        self.usage_time.close()
        work_spaces = [work_space for _, work_space in self.databases.items()]
        if self._opening is not None:
            work_spaces.append(self._opening)
        for work_space in work_spaces:
            work_space.stop()
        self.connector.interrupt()
        self.worker.wait(self.CLOSE_WAIT_MS)
        for work_space in work_spaces:
            work_space.cleanup()
        self.connector.close()

    def _add_workspace(self, work_space: WorkSpace, sources: list[str] | None = None):
        """List a database that was just opened, and switch to it.

        `sources` is what the user opened, if that was more than one file.
        """
        if sources is None:
            sources = [work_space.source_path] if work_space.source_path else []
        self._keep_scripts()
        self.databases.add(work_space)
        self.win.title_bar.hide_recent()
        for source in reversed(sources):
            self.memory.add_recent_file(source)
        self._show_actions()
        self._show_workspace()
        self.go_to_workspace()

    def fill_open_view(self):
        """Give the view that is open what it needs, if there is nothing in it yet."""
        dash = self.win.dashboard_page
        if dash.is_sql_view():
            self.open_sql_editor()
        elif dash.is_schema_view():
            self.schema.follow_table()
        elif dash.is_tool_view():
            self._fit_tool_to_table()
        else:
            self.data.show_current_table()

    def _show_workspace(self, bring_up: bool = True):
        """Bring the active database on screen. `bring_up` opens the data view for that."""
        work_space = self.work_space
        self.win.dashboard_page.sql_editor.set_scripts(
            work_space.scripts, work_space.active_script
        )
        self.data.show(work_space.data.content, bring_up=bring_up)
        self.schema.show(work_space.schema.content, bring_up=False)
        self.sql_result.restore()
        self.tool_result.restore()
        self.sync_undo_buttons()
        self.refresh_catalog()

        status = f"{work_space.db_name} | {work_space.sheet_count} table(s)"
        if work_space.current_sheet_name:
            status += f" | Showing {work_space.current_sheet_name}"
        self.log.info(status)

    # --- Database: switch, rename, create and save ---

    def select_database(self, key: int):
        self._keep_scripts()
        self.databases.select(key)
        self._show_workspace(bring_up=False)
        self.fill_open_view()

    def _keep_scripts(self):
        """Remember the SQL tabs with their database, before another one becomes active."""
        editor = self.win.dashboard_page.sql_editor
        self.work_space.scripts = editor.scripts()
        self.work_space.active_script = editor.current_index

    def rename_database(self):
        work_space = self.work_space
        if work_space.db is None:
            return
        prompt = "New database name:"
        if not work_space.is_temp:
            prompt = f"New database name. This also renames the file {work_space.db_path.name}:"
        dialog = NameDialog(
            "Rename Database",
            prompt,
            ok_text="Rename",
            default_name=work_space.db_name,
            find_error=work_space.database_name_error,
            parent=self.win,
        )
        if not dialog.exec():
            return

        old_path = work_space.db_path
        try:
            work_space.rename_database(dialog.name)
        except (OSError, ValueError, duckdb.Error) as e:
            self.log.error(f"Could not rename: {short_error(e)}", e)
            MessageDialog.show_message(self.win, "Could Not Rename", str(e))
            return
        if not work_space.is_temp:
            self.memory.remove_recent_file(old_path)
            self.memory.add_recent_file(work_space.db_path)
        self.refresh_catalog()
        self.log.info(f"Database renamed to {work_space.db_name}")

    def open_temp_database(self):
        """Start a new, empty temporary database, which needs no file and no name."""
        work_space = WorkSpace()
        try:
            work_space.create_temporary(self.databases.unused_name(WorkSpace.DEFAULT_DB_NAME))
        except (OSError, duckdb.Error) as e:
            self.log.error(f"Could not create a temporary database: {short_error(e)}", e)
            return
        self._add_workspace(work_space)

    def create_database(self):
        prompt = (
            "Creates an empty database and switches to it. "
            "It is saved in .easyprep/databases in your user folder. "
            "The databases that are open now stay in the list."
        )
        dialog = NameDialog(
            "Create New DB",
            prompt,
            ok_text="Create",
            placeholder="e.g. sales_2026",
            taken_names=DatabaseFiles.names_in(self.DATABASES_DIR),
            find_error=self.work_space.database_name_error,
            parent=self.win,
        )
        if not dialog.exec():
            return

        path = self.DATABASES_DIR / f"{dialog.name}.duckdb"
        work_space = WorkSpace()
        try:
            work_space.create_database(path)
        except (OSError, duckdb.Error) as e:
            self.log.error(f"Could not create database: {short_error(e)}", e)
            MessageDialog.show_message(self.win, "Could Not Create Database", str(e))
            return
        self._add_workspace(work_space)

    def create_schema(self):
        """Add an empty schema to the active database."""
        work_space = self.work_space
        if work_space.db is None:
            return
        dialog = NameDialog(
            "New Schema",
            f"A schema is a group of tables inside {work_space.db_name}. "
            "Tables with the same name can be in different schemas.",
            ok_text="Create",
            placeholder="e.g. reporting",
            find_error=work_space.schema_name_error,
            parent=self.win,
        )
        if not dialog.exec():
            return
        try:
            work_space.create_schema(dialog.name)
        except duckdb.Error as e:
            self.log.error(f"Could not create the schema: {short_error(e)}", e)
            MessageDialog.show_message(self.win, "Could Not Create Schema", short_error(e))
            return
        self.refresh_catalog()
        self.log.info(f"Created schema {dialog.name}")

    def drop_database(self, key: int):
        """Delete an open database, after the user confirmed it."""
        work_space = self.databases.get(key)
        name = work_space.db_name
        if work_space.is_temp:
            message = (
                f'This deletes the temporary database "{name}" with all its tables and changes. '
                "It was never saved, so it can't be brought back.\n\n"
                "The files you imported into it stay as they are."
            )
        else:
            message = (
                f'This closes "{name}" and moves its file to the recycle bin:\n\n'
                f"{work_space.db_path}"
            )
        if not ConfirmDialog.ask(self.win, "Drop Database", message, "Drop DB", "trash-2"):
            return

        path, was_active = work_space.db_path, work_space is self.work_space
        try:
            work_space.drop()
        except (OSError, duckdb.Error) as e:
            self.log.error(f"Could not drop {name}: {short_error(e)}", e)
            MessageDialog.show_message(self.win, "Could Not Drop Database", str(e))
            return
        self.memory.remove_recent_file(path)
        self.databases.remove(key)
        if self.work_space.db is None:
            self.win.dashboard_page.sql_editor.set_scripts([], 0)
            self.go_home()
        elif was_active:
            self._show_workspace()
        else:
            self.refresh_catalog()
        self.log.info(f"Dropped {name}")

    def drop_table(self, relation: Relation, kind: str):
        """Delete a table or view of the active database, after the user confirmed it."""
        work_space = self.work_space
        if kind == "view":
            message = f'This deletes the view "{relation.name}". The tables it reads from stay.'
        else:
            message = f'This deletes the table "{relation.name}" with all its rows and changes.'
            if work_space.is_temp:
                message += "\n\nThe file you imported it from stays as it is."
            else:
                message += (
                    f"\n\nIt is removed from the database file {work_space.db_path.name} too. "
                    "A file you imported it from stays as it is."
                )
        message += "\n\nThis can't be undone."
        title = f"Drop {kind.capitalize()}"
        if not ConfirmDialog.ask(self.win, title, message, title, "trash-2"):
            return

        try:
            work_space.drop_relation(relation, kind)
        except duckdb.Error as e:
            self.log.error(f"Could not drop {relation.name}: {short_error(e)}", e)
            MessageDialog.show_message(self.win, f"Could Not Drop {kind.capitalize()}", short_error(e))
            return
        if not work_space.current_sheet_name and work_space.entries:
            try:
                work_space.select_sheet(next(iter(work_space.entries)))
            except duckdb.Error:
                pass  # such as a view of the dropped table: nothing is open then
        self.data.reload_changed_tables()
        self.refresh_catalog()
        self.log.info(f"Dropped {kind} {relation.name}")

    # --- Settings ---

    def open_settings(self):
        window = SettingsWindow(
            themes=self.memory.THEMES,
            current_theme=self.memory.get_theme(),
            settings=self.memory.settings,
            parent=self.win,
        )
        window.theme_selected.connect(self.change_theme)
        window.settings_changed.connect(self.change_settings)
        window.exec()

    def change_theme(self, theme: str):
        theme_manager.apply(theme)
        self.memory.set_theme(theme)

    def change_settings(self, settings: AppSettings):
        old = self.memory.settings
        self.memory.set_settings(settings)
        self.log.apply_settings(settings)
        self.win.title_bar.show_quick_export(settings.quick_export_rows)
        if settings.editor_font_size != old.editor_font_size:
            theme_manager.set_editor_font_size(settings.editor_font_size)
        if settings.page_rows != old.page_rows:
            self.databases.page_rows = settings.page_rows
            for grid in (self.data, self.schema, self.sql_result, self.tool_result):
                grid.fit_page_size()

    # --- Import into Active DB ---

    def import_into_current_db(self):
        paths, _ = QFileDialog.getOpenFileNames(
            self.win,
            "Import Files into Current Database",
            "",
            f"Data Files ({self.DATA_PATTERNS});;All Files (*)",
        )
        if paths:
            self.import_files(paths)

    def import_folder_into_current_db(self):
        folder = QFileDialog.getExistingDirectory(self.win, "Import Folder into Current Database")
        if folder:
            self.import_files([folder])

    def import_files(self, sources: list[str]):
        """Add data files, and what the user picks from folders, to the active database."""
        work_space = self.work_space
        if work_space.db is None:
            self.log.warning("Open a database or workspace before importing.")
            return
        items = self._pick_items(sources)
        if not items:
            return
        paths, sheets = self._paths_and_sheets(items)

        def on_loaded(result):
            added, problems = result
            self._count_import(work_space, paths, added)
            self._show_import()
            self.log.info(f"Imported {len(added)} table(s) into {work_space.db_name}")
            self._report_import(work_space, problems)
            self._ask_unsure_headers(added)

        def on_failed(error: Exception):
            self.usage.add_failure(IMPORT, error, len(paths))
            self._show_import()

        self._run_alone(
            lambda: work_space.import_files(paths, sheets),
            on_loaded,
            on_failed,
            f"Importing {len(paths)} file(s)...",
        )

    def _show_import(self):
        self.data.show(self.work_space.data.content)
        self.refresh_catalog()

    # --- Import from a database outside the app ---

    def open_connections(self, connection: DbConnection | None = None):
        """Manage connections, and use the tables that the user picks from one."""
        if self._is_busy:
            return
        connected = set(self.connector.servers)
        work_space = self.work_space
        schemas = [MAIN_SCHEMA] if work_space.db is None else work_space.schemas()
        window = ConnectionsWindow(self.connector, self.worker, schemas, self.win, connection)
        is_accepted = bool(window.exec())
        if is_accepted or set(self.connector.servers) - connected:
            self._show_server_workspace()
        else:
            self._show_recent()
        self._forget_lost_tables()
        if is_accepted and window.request is not None:
            self._import_live(window.request)

    def connect_server(self, connection_id: str):
        """Connect to a saved server with what is known of it, and show its tables."""
        connection = self.connector.find(connection_id)
        if connection is None or self._is_busy:
            return
        if self.connector.server(connection) is not None:
            self._show_server_workspace()
            return
        password = None
        if self.connector.needs_password(connection):
            dialog = PasswordDialog(connection.name, connection.address, self.win)
            if not dialog.exec():
                return
            password = dialog.password.text()
            if dialog.remember.isChecked():
                connection = replace(connection, remember=True)
                try:
                    self.connector.save(connection)
                except ConnectionFailed as e:
                    self.log.error(f"Could not save the connection: {e}", e)

        def on_connected(server: LiveServer):
            self._show_server_workspace()
            self.log.info(f"Connected to {server.name}, {len(server.tables):,} tables")
            self.open_connections(connection)

        self._run_alone(
            lambda: self.connector.connect(connection, password),
            on_connected,
            lambda error: MessageDialog.show_message(
                self.win, f"Could Not Connect to {connection.name}", short_error(error)
            ),
            f"Connecting to {connection.name}...",
            failure_text=f"Could not connect to {connection.name}: ",
        )

    def _show_server_workspace(self):
        """Show the servers in the workspace, next to a database that imports can go to."""
        if self.work_space.db is None:
            self.open_temp_database()
        elif self.win.stack.currentWidget() is not self.win.dashboard_page:
            self.go_to_workspace()
        self.refresh_catalog()

    def show_server_tables(self, connection_id: str):
        connection = self.connector.find(connection_id)
        if connection is not None:
            self.open_connections(connection)

    def disconnect_server(self, connection_id: str):
        connection = self.connector.find(connection_id)
        if connection is None or self._is_busy:
            return
        self.connector.disconnect(connection)
        self._forget_lost_tables()
        self.log.info(f"Disconnected from {connection.name}")

    def _forget_lost_tables(self):
        """Close what is no longer live, in every open database."""
        name = self.work_space.current_sheet_name
        for _, work_space in self.databases.items():
            work_space.drop_lost_live(self.connector.servers)
        if name and not self.work_space.current_sheet_name:
            self.data.show(None, bring_up=False)
            self._fit_tool_to_table()
        self.refresh_catalog()

    def remove_live(self, relation: Relation):
        """Take a table of a server off the list. It stays on the server."""
        server, table = self._find_live(relation)
        if server is not None:
            server.remove_live(table)
            self._forget_lost_tables()
            self.log.info(f"Removed {relation.name} from the list. It is still on {server.name}.")

    def copy_live(self, relation: Relation):
        """Copy a live table into the active database."""
        server, table = self._find_live(relation)
        if server is not None:
            self._import_live(ImportRequest(server.connection, (table[:2],), MAIN_SCHEMA))

    def _find_live(self, relation: Relation) -> tuple[LiveServer | None, RemoteTable | None]:
        for server in self.connector.servers:
            if table := server.table_of(relation):
                return server, table
        return None, None

    def _import_live(self, request: ImportRequest):
        """Copy tables of a server into the active database, or list them as live tables."""
        work_space, server = self.work_space, self.connector.server(request.connection)
        if self._is_busy or work_space.db is None or server is None:
            return
        cancellation = Cancellation(lambda: (work_space.interrupt(), server.interrupt()))
        count = len(request.tables)

        def check():
            cancellation.check()
            if work_space.is_stopped:
                raise InterruptedError("the app is closing")

        def on_copied(result):
            added, problems = result
            self.usage.add_run(IMPORT, count=len(added))
            self.usage.add_failure(IMPORT, count=len(problems))
            self._show_import()
            self.log.info(f"Imported {len(added)} table(s) from {server.name}")
            self._report_import(work_space, problems)

        def on_listed(tables: list[RemoteTable]):
            self.refresh_catalog()
            self.log.info(f"{len(tables)} live table(s) of {server.name}")
            self.open_relation(server.relation(tables[0]))

        def on_failed(error: Exception):
            self.usage.add_failure(IMPORT, error, count)
            self._show_import()  # some may have been copied before it stopped

        what = f"{count} table(s) from {server.name}..."
        self._run_alone(
            (lambda: server.add_live(list(request.tables)))
            if request.is_live
            else (lambda: work_space.import_live(server, request, check)),
            on_listed if request.is_live else on_copied,
            on_failed,
            f"{'Opening' if request.is_live else 'Importing'} {what}",
            failure_text="Could not import: ",
            cancellation=cancellation,
        )

    # --- Saving to a server ---

    def _save_targets(self, only_servers: bool = False) -> list[SaveTarget]:
        """Where a new table can go. Servers are offered if the account may add tables there."""
        targets = [] if only_servers else [SaveTarget(s) for s in self.work_space.schemas()]
        return targets + [
            SaveTarget(schema, server) for server in self.connector.servers for schema in server.schemas
        ]

    def _target_error(self, name: str, target: SaveTarget) -> str:
        """Why a new table can't have this name there, or "" if it can."""
        if target.server is None:
            return self.work_space.saved_name_error(name, target.schema)
        safe = WorkSpace.safe_table_name(name)
        if any(
            (table.schema, table.name.lower()) == (target.schema, safe)
            for table in target.server.tables
        ):
            return f'"{safe}" already exists on {target.server.name}. Pick another name.'
        return ""

    def copy_to_server(self, relation: Relation):
        """Copy a table of the active database to a server."""
        targets = self._save_targets(only_servers=True)
        if not targets:
            MessageDialog.show_message(
                self.win,
                "No Place for It",
                "Your accounts on the connected servers aren't allowed to add tables.",
            )
            return
        dialog = AddSheetDialog(
            self._target_error, relation.name, targets, "Copy to Server", parent=self.win
        )
        if dialog.exec():
            self._save_to_server(dialog.target, dialog.name, relation)

    def _save_to_server(self, target: SaveTarget, name: str, source: pd.DataFrame | Relation):
        work_space, server = self.work_space, target.server
        name = work_space.safe_table_name(name)
        cancellation = Cancellation(lambda: (work_space.interrupt(), server.interrupt()))

        def work():
            work_space.save_to_server(server, target.schema, name, source, cancellation.check)
            server.reload()
            if server.room:
                server.add_live([(target.schema, name)])

        def on_saved(_):
            self.refresh_catalog()
            self.log.info(f'Saved table "{target.schema}.{name}" on {server.name}')

        def on_failed(error: Exception):
            self.refresh_catalog()
            if not isinstance(error, TaskCancelled):
                MessageDialog.show_message(self.win, "Could Not Save Table", short_error(error))

        self._run_alone(
            work,
            on_saved,
            on_failed,
            f"Saving {name} on {server.name}...",
            failure_text="Could not save the table: ",
            cancellation=cancellation,
        )

    # --- Workspace Actions ---

    def refresh_catalog(self):
        """Re-read the database tree, for example after SQL changed the schema."""
        if self.work_space.db is None:
            return
        try:
            catalog = self._read_catalog()
        except duckdb.Error as e:
            self.log.error(f"Could not read the database: {short_error(e)}", e)
            return
        self._show_catalog(*catalog)

    def _read_catalog(self) -> tuple[list[DatabaseNode], SchemaSnapshot]:
        """What the tree and the SQL editor's suggestions need. Doesn't touch the window."""
        work_space = self.work_space
        return self._read_databases(), SchemaReader.read(
            work_space.db, work_space.db_name, work_space.listed_tables()
        )

    def _show_catalog(self, databases: list[DatabaseNode], schema: SchemaSnapshot):
        self.win.dashboard_page.db_panel.set_catalog(databases, self._server_nodes())
        self._schema = replace(schema, tables=(*schema.tables, *self._live_table_infos()))
        self._fit_tool_to_table()  # its form may offer the tables
        self._mark_current_table()

    def _server_nodes(self) -> list[ServerNode]:
        """The saved servers. What is known of them was read when they were connected."""
        nodes = []
        for connection in self.connector.connections:
            server = self.connector.server(connection)
            node = ServerNode("server", connection.name, connection.engine.label, key=connection.id)
            if server is not None:
                node.is_open, node.can_write, node.expanded = True, server.can_write, True
                node.detail = "connected" if server.can_write else "connected, read-only"
                node.children = [
                    CatalogNode(
                        "view" if table.is_view else "table",
                        table.name,
                        table.schema,
                        relation=server.relation(table),
                        children=[CatalogNode("column", *column) for column in columns],
                    )
                    for table, columns in server.live.items()
                ]
            nodes.append(node)
        return nodes

    def _live_table_infos(self) -> list[TableInfo]:
        return [
            TableInfo(
                table.schema,
                table.name,
                "view" if table.is_view else "table",
                tuple(ColumnInfo(*column) for column in columns),
                server.alias,
            )
            for server in self.connector.servers
            for table, columns in server.live.items()
        ]

    def _read_databases(self) -> list[DatabaseNode]:
        nodes = []
        for key, work_space in self.databases.items():
            is_active = work_space is self.work_space
            node = DatabaseNode(
                kind="database",
                name=work_space.db_name,
                detail="temporary" if work_space.is_temp else "",
                expanded=is_active,
                key=key,
                is_active=is_active,
                is_temp=work_space.is_temp,
                path=str(work_space.source_path or "Not saved yet"),
            )
            if is_active:
                node.children = CatalogReader.read(
                    work_space.db, work_space.db_name, work_space.listed_tables()
                )
            nodes.append(node)
        return nodes

    def _mark_current_table(self):
        name = self.work_space.current_sheet_name
        relation = self.work_space.relation(name) if name in self.work_space.entries else None
        self.win.dashboard_page.db_panel.set_active(relation)

    def _open_as_sheet(self, relation: Relation) -> bool:
        """Open a table or view from the tree in the table view."""
        server, table = self._find_live(relation)
        if server is not None:
            name = self.work_space.add_live(server, table)
            if not self.data.show_sheet(name):
                return False
            self._mark_current_table()
            self.usage.add_tables([table.name])
            return True
        try:
            name = self.work_space.add_relation(relation)
        except duckdb.Error as e:
            self.data.report_error(f"Could not open {relation.name}", e)
            return False
        if not self.data.show_sheet(name):
            return False
        self._mark_current_table()
        self.usage.add_tables([name])
        return True

    def open_relation(self, relation: Relation):
        self._open_as_sheet(relation)

    def ask_header(self, relation: Relation):
        """Open a table, and ask whether it has a header row."""
        if not self._is_busy and self._open_as_sheet(relation):
            self.data.ask_header()

    def _ask_unsure_headers(self, sheets: list[str]):
        """After an import, ask about the tables whose header row may have been read wrong."""
        work_space = self.work_space
        guesses = {}
        for sheet in sheets:
            try:
                if (choice := work_space.header_guess(sheet)) is not None:
                    guesses[sheet] = choice
            except duckdb.Error:
                pass  # then nothing is known about it
        if len(guesses) > self.MAX_HEADER_QUESTIONS:
            self.log.warning(
                f"The header row of {len(guesses)} tables may have been read wrong, such as "
                f"{next(iter(guesses))}. Right-click one and choose Header Row... to check."
            )
            return
        first = work_space.current_sheet_name
        for sheet, choice in guesses.items():
            if self.data.show_sheet(sheet):
                self.data.ask_header(choice)
        if guesses and work_space.current_sheet_name != first:
            self.data.show_sheet(first)
        if guesses:
            self._mark_current_table()

    def query_relation(self, relation: Relation):
        if self._open_as_sheet(relation):
            self.win.dashboard_page.show_sql_editor(self._current_table_ref())

    def _current_table_ref(self) -> str | None:
        name = self.work_space.current_sheet_name
        return self.work_space.table_ref(name) if name in self.work_space.entries else None

    def on_action_selected(self, action_name: str):
        for plugin in self.apps:
            if plugin.b_name == action_name:
                shown = self.work_space.tool_result.content
                if shown is None or shown.title != self._result_title(plugin):
                    self.tool_result.reset()  # nothing of another tool
                self._plugin = plugin
                self.win.dashboard_page.process_view.show_form(
                    plugin.title.strip(),
                    getattr(plugin, "description", ""),
                    PluginSchema.read(plugin),
                )
                self._fit_tool_to_table()
                self.win.dashboard_page.show_process_view()
                self.usage_time.note_area()  # the view stays the same between two tools
                self.log.info(f"Action: {action_name}")
                return

    def _fit_tool_to_table(self):
        """The open tool works on the open table, which may be another one than before."""
        if self._plugin is not None:
            work_space = self.work_space
            self.win.dashboard_page.process_view.set_table(
                work_space.current_sheet_name,
                work_space.current_columns,
                {name: source.choice for name, source in self._table_sources().items()},
            )

    def _table_sources(self) -> dict[str, TableSource]:
        """The tables that a tool's form can offer, by the names that the tool gets.

        Those of the active database come first, then other open ones, then servers.
        """
        if self._plugin is None or not PluginSchema.asks_for_tables(self._plugin):
            return {}
        active, sources, taken = self.work_space, {}, set()

        def add(label: str, owner, tables, is_other: bool = False):
            unique, number = label, 2
            while unique in taken:  # two files can have the same name
                unique, number = f"{label} ({number})", number + 1
            taken.add(unique)
            for table in sorted(tables, key=lambda table: table.schema != "main"):
                path = (unique, table.schema, table.name) if is_other else table.path
                columns = tuple(column.name for column in table.columns)
                choice = TableChoice(".".join(path), table.name, unique, table.schema, columns)
                sources.setdefault(choice.value, TableSource(choice, table, owner))

        if active.db is not None:
            add(active.db_name, active, [t for t in self._schema.tables if not t.server])
        for _, other in self.databases.items():
            if other is not active:
                try:
                    found = SchemaReader.read(other.db, other.db_name, other.listed_tables())
                except duckdb.Error:
                    continue
                add(other.db_name, other, found.tables, is_other=True)
        for server in self.connector.servers:
            infos = [t for t in self._schema.tables if t.server == server.alias]
            add(server.name, server, infos)
        return sources

    def _show_actions(self):
        dash = self.win.dashboard_page
        shown = [plugin for plugin in self.apps if self._is_shown(plugin)]
        dash.set_actions([plugin.b_name for plugin in shown])
        if self._plugin is None:
            dash.process_view.show_tools(
                [(plugin.b_name, str(getattr(plugin, "description", ""))) for plugin in shown]
            )

    def _is_shown(self, plugin) -> bool:
        return plugin_key(plugin) not in self.memory.hidden_plugins

    def open_plugins_window(self):
        """Let the user hide, add and drop tools. All of it happens once they apply it."""
        if self._is_busy:
            return
        rows = [
            PluginRow(
                key=plugin_key(plugin),
                name=plugin.b_name,
                description=str(getattr(plugin, "description", "")),
                is_built_in=is_built_in(plugin_key(plugin)),
                is_hidden=not self._is_shown(plugin),
            )
            for plugin in self.apps
        ]
        window = PluginsWindow(rows, PluginInstaller.inspect, str(self.START_DIR), self.win)
        if not window.exec():
            return
        changes = window.changes
        if not (changes.add or changes.drop):
            self._show_plugins((self.apps, [], [], []), changes)
            return
        self._run_alone(
            lambda: PluginInstaller.change(changes.add, changes.drop, self.apps),
            lambda result: self._show_plugins(result, changes),
            lambda error: None,
            "Changing the plugins...",
            failure_text="Could not change the plugins: ",
        )

    def _show_plugins(self, result: tuple[list, list, list, list[str]], changes: PluginChanges):
        """Show the tools there are now, after the changes were made."""
        open_plugin = self._plugin
        self.apps, added, dropped, problems = result
        self.memory.set_hidden_plugins(changes.hidden & {plugin_key(p) for p in self.apps})
        self._show_actions()
        if open_plugin is not None and not (
            open_plugin in self.apps and self._is_shown(open_plugin)
        ):
            self._close_replaced_tool(open_plugin)
        done = [
            f"{what} {', '.join(plugin.b_name for plugin in plugins)}"
            for what, plugins in (("added", added), ("removed", dropped))
            if plugins
        ]
        self.log.info(f"Plugins: {'; '.join(done)}" if done else "Plugins updated")
        if problems:
            for problem in problems:
                self.log.error(f"Plugin not changed: {problem}")
            MessageDialog.show_message(
                self.win,
                "Some Plugins Were Not Changed",
                "\n\n".join(problems[: self.MAX_PROBLEMS]),
            )

    def _close_replaced_tool(self, plugin):
        """Show the new version of the tool that was open, or the table if there is none."""
        self._plugin = None
        self._show_actions()
        dash = self.win.dashboard_page
        if not dash.is_tool_view():
            return
        if any(other.b_name == plugin.b_name and self._is_shown(other) for other in self.apps):
            self.on_action_selected(plugin.b_name)
        else:
            self.data.show_current_table()

    @staticmethod
    def _result_title(plugin) -> str:
        return f"{plugin.b_name} result"

    def open_sql_editor(self):
        """Open the editor. If nothing is written there yet, it starts on the open table."""
        dash = self.win.dashboard_page
        dash.show_sql_editor(None if dash.sql_editor.get_sql() else self._current_table_ref())

    # --- Undo and redo ---

    def undo(self):
        """Undo typing in the SQL editor while it is open, or else the visible table's last step."""
        dash = self.win.dashboard_page
        if dash.is_sql_view():
            dash.sql_editor.editor.undo()
        else:
            self._visible_grid().undo()

    def redo(self):
        dash = self.win.dashboard_page
        if dash.is_sql_view():
            dash.sql_editor.editor.redo()
        else:
            self._visible_grid().redo()

    def sync_undo_buttons(self):
        dash = self.win.dashboard_page
        if dash.is_sql_view():
            document = dash.sql_editor.editor.document()
            labels = (
                "typing" if document.isUndoAvailable() else "",
                "typing" if document.isRedoAvailable() else "",
            )
        else:
            history = self._visible_grid().state.history
            labels = (history.undo_label, history.redo_label)
        dash.show_undo_state(*labels)

    # --- Tools and SQL ---

    def run_current_view(self):
        dash = self.win.dashboard_page
        if dash.is_sql_view():
            sql = dash.sql_editor.get_sql_to_run()
            if sql:
                self.run_sql_query(sql)
        elif dash.is_tool_view():
            self.run_active_plugin()

    def clear_current_view(self):
        dash = self.win.dashboard_page
        if dash.is_sql_view():
            dash.sql_editor.set_sql("")
        elif dash.is_tool_view():
            dash.process_view.reset_form()
        else:
            dash.table_view.clear_filter()

    def run_active_plugin(self):
        dash = self.win.dashboard_page
        plugin = self._plugin
        if plugin is None or self._is_busy:
            return
        if not self.work_space.current_sheet_name:
            self.log.warning("Import or create a table first.")
            return
        if not dash.process_view.check_required():
            self.log.warning("Fill in the required fields first.")
            return
        self._run_plugin(plugin, dash.process_view.values(), self.work_space.current_sheet_name)

    def _run_plugin(
        self, plugin, values: dict[Any, Any], sheet: str, is_reload: bool = False
    ):
        """Run a tool on a table and show what it returns, or else only the log."""
        if self._is_busy:
            return
        work_space = self.work_space
        if sheet not in work_space.entries:
            self.log.warning(f'The table "{sheet}" is no longer there.')
            return
        # Other tables that the form asked for. A tool that takes none gets None instead.
        picked = PluginSchema.picked_tables(plugin, values)
        known = self._table_sources() if picked else {}
        if lost := [name for name in picked or () if name not in known]:
            self.log.warning(f'The table "{lost[0]}" is no longer there.')
            return
        others = [known[name] for name in picked or ()]
        uses_all = PluginRunner.uses_database(plugin)
        own = [other.table.name for other in others if other.owner is work_space]
        needed = work_space.pending_names() if uses_all else [sheet, *own]
        loads_rows = any(work_space.is_pending(name) for name in needed)
        time, run = datetime.now(), PluginRun()
        used = {id(each): each for each in (work_space, *(other.owner for other in others))}
        cancellation = Cancellation(lambda: [each.interrupt() for each in used.values()])
        page_rows = self.databases.page_rows
        shown: dict[str, Any] = {}  # read in the background too, so the window needn't wait

        def result_content() -> GridContent:
            return GridContent(
                self._result_title(plugin),
                frame=run.frame,
                table=run.table,
                rerun=lambda: self._run_plugin(plugin, values, sheet, is_reload=True),
            )

        def check():
            cancellation.check()
            if work_space.is_stopped:
                raise InterruptedError("the app is closing")

        def run_tool():
            work_space.load_sheets(needed)
            for other in others:
                check()
                other.prepare(check)
            check()
            sources = [(other.owner.db, other.ref) for other in others]
            row_count = work_space.count_rows(sheet) + sum(
                db.execute(f"SELECT COUNT(*) FROM {ref}").fetchall()[0][0] for db, ref in sources
            )
            if PluginRunner.needs_process(plugin, values, row_count):
                with PluginProcess() as process:
                    try:
                        rows = work_space.write_parquet(sheet, process.table_path)
                        for number, (db, ref) in enumerate(sources):
                            work_space.copy_to_parquet(db, ref, process.picked_path(number))
                    except duckdb.Error:
                        check()  # else it has a type that Parquet doesn't know
                    else:
                        PluginRunner.run_isolated(
                            plugin, values, rows, process, run, check, picked
                        )
                        return
            df = work_space.get_table_df(sheet)
            tables = None
            if picked is not None:
                tables = {
                    name: db.execute(f"SELECT * FROM {ref}").df()
                    for name, (db, ref) in zip(picked, sources)
                }
            PluginRunner.run(plugin, values, df, work_space.db, run, cancellation, tables)

        def read_loaded():
            try:
                content = work_space.data.content
                if content is not None:
                    shown["data"] = work_space.read_page(content, page_rows)
                shown["catalog"] = self._read_catalog()
            except (OSError, ValueError, duckdb.Error):
                pass  # it is read again when it is shown, which reports the problem

        def work():
            try:
                run_tool()
                if run.table is not None:
                    shown["result"] = work_space.read_page(result_content(), page_rows)
                    check()
            except BaseException:
                if run.table is not None:
                    run.table.close()
                raise
            finally:
                if loads_rows and not work_space.is_stopped:
                    read_loaded()

        def finish(status: str, message: str):
            rows = f"{run.checked:,} checked" if run.has_started else ""
            self.tool_result.log_run(RunEntry(status, run.seconds, message, rows, time))
            if loads_rows:
                self.data.show_loaded(shown.get("data"))
                if "catalog" in shown:
                    self._show_catalog(*shown["catalog"])
                else:
                    self.refresh_catalog()

        def show_outcome(_):
            self.usage.add_run(TOOL)
            self.usage.add_tables([sheet, *(other.table.name for other in others)])
            if run.result_rows is None:
                finish(SUCCESS, f"{plugin.b_name} returned no table")
                self.tool_result.show_log_only()
                self.log.warning(f"{plugin.b_name} returned no table.")
                return
            count = f"{run.result_rows:,} rows"
            finish(SUCCESS, f"Ran {plugin.b_name} on {sheet}: {count}")
            self.tool_result.show_result(result_content(), shown.get("result"))
            self.log.info(f"Ran {plugin.b_name} — {count}")

        def show_failure(error: Exception):
            self.usage.add_failure(TOOL, error)
            if isinstance(error, TaskCancelled):
                finish(CANCELLED, f"{plugin.b_name} was cancelled")
            else:
                finish(FAILED, f"{plugin.b_name} failed: {short_error(error)}")
            self.tool_result.show_log_only()

        self._run_alone(
            work,
            show_outcome,
            show_failure,
            f"{'Reloading' if is_reload else 'Running'} {plugin.b_name}...",
            failure_text=f"{plugin.b_name} failed: ",
            cancellation=cancellation,
            is_reload=is_reload,
        )

    def run_sql_query(self, sql: str, is_reload: bool = False):
        if self._is_busy:
            return
        work_space = self.work_space
        db, db_name = work_space.db, work_space.db_name
        listed = work_space.pending_names_in(sql)  # Excel sheets whose rows are needed now
        servers = self.connector.servers_in(sql)
        time = datetime.now()
        seconds = [0.0]
        cancellation = Cancellation(
            lambda: [each.interrupt() for each in (work_space, *servers)]
        )

        def run_there(statement) -> tuple[bool, int | None]:
            for server in servers:
                is_done, count = server.run_there(db, statement, cancellation.check)
                if is_done:
                    return True, count
            return False, None

        def run() -> SQLOutcome:
            work_space.load_sheets(listed)
            start = perf_counter()
            try:
                with ExitStack() as attached:
                    for server in servers:
                        attached.enter_context(server.attached_to(db, sql, cancellation.check))
                    return SQLExecutor.execute(db, sql, cancellation.check, run_there)
            finally:
                seconds[0] = perf_counter() - start
                if not (SQLExecutor.only_reads(sql) or work_space.is_stopped):
                    for server in servers:
                        try:
                            server.reload()
                        except ConnectionFailed:
                            pass  # what is listed stays as it was

        def log_run(status: str, message: str, rows: str = ""):
            self.sql_result.log_run(RunEntry(status, seconds[0], message, rows, time))

        def refresh():
            if not SQLExecutor.only_reads(sql):
                # Even a failed script may have changed tables before it stopped
                if servers:
                    self._forget_lost_tables()
                self.data.reload_changed_tables()
            elif listed:
                self.data.show_loaded()
            self.refresh_catalog()

        def show_outcome(outcome: SQLOutcome):
            self.usage.add_run(SQL)
            self.usage.add_tables(work_space.tables_named_in(sql))
            frame, affected = outcome.frame, outcome.affected
            counts = []
            if frame is not None:
                counts.append(f"{len(frame):,} checked")
            if affected is not None:
                counts.append(f"{affected:,} affected")
            what = "1 statement" if outcome.statements == 1 else f"{outcome.statements} statements"
            if frame is not None:
                message = f"{len(frame):,} rows returned"
            elif affected is not None:
                message = f"{affected:,} rows affected"
            else:
                message = "Done"
            log_run(SUCCESS, f"{message} ({what}): {sql.strip()}", ", ".join(counts))
            if frame is not None:
                self.sql_result.show_result(
                    GridContent("SQL result", frame=frame, rerun=lambda: self._rerun_sql(sql))
                )
            else:
                self.sql_result.show_log_only()
            refresh()
            self.log.info(f"SQL executed on {db_name} — {message}")

        def show_failure(error: Exception):
            self.usage.add_failure(SQL, error)
            if isinstance(error, TaskCancelled):
                log_run(CANCELLED, f"Cancelled: {sql.strip()}")
            else:
                log_run(FAILED, short_error(error))
            self.sql_result.show_log_only()
            refresh()

        self._run_alone(
            run,
            show_outcome,
            show_failure,
            f"{'Reloading the result' if is_reload else 'Running the query'} on {db_name}...",
            failure_text="SQL error: ",
            cancellation=cancellation,
            is_reload=is_reload,
        )

    def _rerun_sql(self, sql: str):
        """Run the query of the result on screen again, asking first if it changes tables."""
        if SQLExecutor.only_reads(sql) or ConfirmDialog.ask(
            self.win,
            "Reload Result",
            "The query of this result also changes tables or settings. "
            "Reloading runs all of it again.",
            "Run Again",
            "refresh-cw",
        ):
            self.run_sql_query(sql, is_reload=True)

    def suggest_sql(self, sql: str, position: int, explicit: bool):
        completion = SQLCompleter.suggest(sql, position, self._schema, explicit)
        self.win.dashboard_page.sql_editor.show_completions(completion.items, completion.typed)

    def load_sql_file(self):
        """Open a .sql file in the editor, in a new tab if the open one has something in it."""
        path, _ = QFileDialog.getOpenFileName(
            self.win,
            "Load SQL Script",
            "",
            "SQL Files (*.sql);;Text Files (*.txt);;All Files (*)",
        )
        if not path:
            return
        try:
            data = Path(path).read_bytes()
        except OSError as e:
            self.log.error(f"Could not load the script: {e}", e)
            return
        try:
            text = data.decode("utf-16" if data[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig")
        except UnicodeDecodeError:
            text = data.decode("cp1252", errors="replace")
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        name = Path(path).name
        self.win.dashboard_page.sql_editor.load_script(
            SqlScript(name, text, path=path, saved_text=text)
        )
        self.log.info(f"Loaded {name}")

    def save_sql_file(self):
        editor = self.win.dashboard_page.sql_editor
        sql = editor.get_sql()
        if not sql:
            self.log.warning("Nothing to save — SQL editor is empty.")
            return
        path, _ = QFileDialog.getSaveFileName(
            self.win,
            "Save SQL Query",
            editor.script.path or "",
            "SQL Files (*.sql);;Text Files (*.txt);;All Files (*)",
        )
        if not path:
            return
        try:
            self.databases.check_not_original(path)
            Exporter.export_text(sql, path)
        except (OSError, ValueError) as e:
            self.log.error(f"Could not save the query: {e}", e)
        else:
            editor.mark_saved(path, Path(path).name)
            self.log.info(f"Saved query to {Path(path).name}")

    def _visible_grid(self) -> GridController:
        """The table on screen: the results in the SQL and tool views, or else the data."""
        dash = self.win.dashboard_page
        if dash.is_sql_view():
            return self.sql_result
        if dash.is_schema_view():
            return self.schema
        return self.tool_result if dash.is_tool_view() else self.data

    def open_save_sheet_dialog(self):
        grid = self._visible_grid()
        df = grid.read_all_rows()
        if df is None:
            return
        if df.empty:
            self.log.warning("Nothing to save — there are no rows here.")
            return

        work_space = self.work_space
        dialog = AddSheetDialog(
            find_error=self._target_error,
            default_name=work_space.unused_table_name(self._suggested_name(grid, "_copy")),
            targets=self._save_targets(),
            parent=self.win,
        )
        if dialog.exec():
            if dialog.target.server is not None:
                self._save_to_server(dialog.target, dialog.name, df)
                return
            try:
                table_name = self.run_and_wait(
                    lambda: work_space.add_saved_sheet(dialog.name, df, dialog.target.schema),
                    f"Saving {dialog.name}...",
                )
            except (OSError, ValueError, duckdb.Error) as e:
                self.log.error(f"Could not save the table: {short_error(e)}", e)
                return
            if grid is self.data:
                self.data.show_sheet(table_name)
            self.refresh_catalog()
            self.log.info(f'Saved table "{table_name}" ({len(df):,} rows)')

    def _suggested_name(self, grid: GridController, table_suffix: str = "") -> str:
        """A name for a file or table with the rows of a view."""
        content = grid.state.content
        if content.sheet is not None:
            return content.sheet + table_suffix
        return re.sub(r"[^\w -]+", "", content.title)

    def open_export_dialog(self):
        """Export the selected table (or the results on screen), or the whole database."""
        work_space = self.work_space
        grid = self._visible_grid()
        if grid.state.content is None:
            grid = self.data  # no results yet, so the table that is open
        content, page = grid.state.content, grid.view.model.page
        relations = work_space.tables()
        has_rows = content is not None and page.total_rows > 0
        if not has_rows and not relations:
            self.log.warning("Nothing to export — there are no tables or rows here.")
            return

        def tables_for(request: ExportRequest) -> list[ExportTable]:
            if not request.whole_database:
                return [(content.title, lambda: work_space.read_all(content))]
            return [
                (
                    relation.name if relation.schema == "main" else ".".join(relation[1:]),
                    lambda relation=relation: work_space.read_table(relation),
                )
                for relation in relations
            ]

        def find_existing(request: ExportRequest) -> list[Path]:
            return self._files_to_replace(request, [name for name, _ in tables_for(request)])

        label = ""
        if has_rows:
            kind = "filtered rows" if content.where else "rows"
            label = f"{content.title} ({page.total_rows:,} {kind})"
        dialog = ExportDialog(
            table_label=label,
            table_name=self._suggested_name(grid) if has_rows else work_space.db_name,
            database_name=work_space.db_name,
            table_count=len(relations),
            find_existing=find_existing,
            parent=self.win,
        )
        if dialog.exec():
            request = dialog.request
            count = len(relations) if request.whole_database else 1
            self._run_export(request, lambda: Exporter.export(request, tables_for(request)), count)

    def quick_export(self):
        """Save the table or result on screen as a CSV file in Downloads, without questions.

        The settings say whether that is the page that is shown, or every page.
        """
        if self._is_busy:
            return
        work_space, grid = self.work_space, self._visible_grid()
        if grid.state.content is None:
            grid = self.data  # no results yet, so the table that is open
        content, page = grid.state.content, grid.view.model.page
        if content is None or page.rows.empty:
            self.log.warning("Nothing to export — there are no rows here.")
            return
        is_all = self.memory.settings.quick_export_rows == "all"
        name = re.sub(r"[^\w. -]+", "_", self._suggested_name(grid)).strip(". ") or "export"
        count = 0

        def read() -> pd.DataFrame:
            nonlocal count
            rows = work_space.read_all(content) if is_all else page.rows.infer_objects()
            count = len(rows)
            return rows

        was_pending = bool(work_space.pending_names())

        def refresh():
            if is_all and was_pending:  # that loads the rest of an Excel sheet
                self.data.show_loaded()
                self.refresh_catalog()

        def report(paths: list[Path]):
            which = "all" if is_all else "the visible"
            self.log.info(f"Exported {which} {count:,} rows to {paths[0]}")

        request = ExportRequest(Exporter.unused_name(self.START_DIR, name, "csv"), self.START_DIR, "csv")
        self._run_export(
            request, lambda: Exporter.export(request, [(name, read)]), refresh=refresh, report=report
        )

    def export_table(self, relation: Relation):
        """Export one table or view of the active database, whatever is on screen."""
        work_space = self.work_space
        dialog = TableExportDialog(
            table_name=relation.name,
            file_name=re.sub(r"[^\w -]+", "_", relation.name),
            find_existing=lambda request: self._files_to_replace(request, [relation.name]),
            parent=self.win,
        )
        if not dialog.exec():
            return
        request = dialog.request
        was_pending = bool(work_space.pending_names())

        def refresh():
            if was_pending:  # exporting an Excel sheet loads the rest of its rows
                self.data.show_loaded()
                self.refresh_catalog()

        server, table = self._find_live(relation)
        if server is not None:
            work_space.add_live(server, table)

        def export() -> list[Path]:
            if server is not None:
                server.prepare(table)
            return work_space.export_table(relation, request)

        self.usage.add_tables([relation.name])
        self._run_export(request, export, refresh=refresh)

    def _files_to_replace(self, request: ExportRequest, names: list[str]) -> list[Path]:
        """Files that an export would overwrite. Raises ValueError if it must not."""
        paths = Exporter.target_paths(request, names)
        for path in paths:
            self.databases.check_not_original(path)
        return [path for path in paths if path.exists()]

    def _run_export(
        self,
        request: ExportRequest,
        export: Callable[[], list[Path]],
        table_count: int = 1,
        refresh: Callable[[], None] = lambda: None,
        report: Callable[[list[Path]], None] | None = None,
    ):
        """Export in the background. `refresh` runs after it, also if it failed.

        `report` tells the user about the files, instead of the usual message.
        """

        def on_exported(paths: list[Path]):
            self.usage.add_run(EXPORT, count=table_count)
            self.usage.add_format(request.format)
            refresh()
            (report or self._report_export)(paths)

        def on_failed(error: Exception):
            self.usage.add_failure(EXPORT, error, table_count)
            refresh()
            MessageDialog.show_message(self.win, "Could Not Export", short_error(error))

        self._run_alone(
            export,
            on_exported,
            on_failed,
            f"Exporting {request.name}...",
            failure_text="Export failed: ",
        )

    def _report_export(self, paths: list[Path]):
        if len(paths) == 1:
            self.log.info(f"Exported to {paths[0]}")
        else:
            self.log.info(f"Exported {len(paths)} files to {paths[0].parent}")

    def open_print_dialog(self):
        """Preview and print the rows on screen, or the SQL query if no results are open."""
        dash = self.win.dashboard_page
        if dash.is_sql_view() and not (dash.sql_page.is_open and dash.sql_page.has_table):
            sql = dash.sql_editor.get_sql()
            if not sql:
                self.log.warning("Nothing to print — SQL editor is empty.")
                return
            dialog = PrintDialog(PrintHtml.sql(sql), "SQL query", parent=self.win)
        else:
            grid = self._visible_grid()
            page = grid.view.model.page
            limit = max(1, self.MAX_PRINTED_CELLS // max(1, len(page.rows.columns)))
            rows = grid.read_all_rows(limit=limit)
            if rows is None:
                return
            if rows.empty:
                self.log.warning("Nothing to print — there are no rows here.")
                return
            content = grid.state.content
            notes = [f"{page.total_rows:,} rows"]
            if page.total_rows > len(rows):
                notes = [f"First {len(rows):,} of {page.total_rows:,} rows"]
            if content.where:
                notes.append(f"Filter: {content.where}")
            dialog = PrintDialog(
                PrintHtml.table(content.title, notes, rows),
                content.title,
                landscape=len(rows.columns) > 5,
                parent=self.win,
            )
        if dialog.exec():
            self.log.info("Sent to the printer")

    def save_database_dialog(self):
        """Turn the temporary database into a file that stays."""
        work_space = self.work_space
        if work_space.db is None or not work_space.is_temp:
            return
        self.DATABASES_DIR.mkdir(parents=True, exist_ok=True)
        path, _ = QFileDialog.getSaveFileName(
            self.win,
            "Save Database",
            str(self.DATABASES_DIR / f"{work_space.db_name}.duckdb"),
            "DuckDB Database (*.duckdb)",
        )
        if not path:
            return
        if self.databases.find(path) is not None:
            MessageDialog.show_message(
                self.win,
                "Could Not Save Database",
                f'"{Path(path).name}" is open here. Pick another name.',
            )
            return

        def on_saved(_):
            self.memory.add_recent_file(work_space.db_path)
            self.refresh_catalog()
            self.log.info(f"Database saved to {work_space.db_path}")

        self._run_alone(
            lambda: work_space.save_database_as(path),
            on_saved,
            lambda error: MessageDialog.show_message(
                self.win, "Could Not Save Database", str(error)
            ),
            f"Saving {work_space.db_name}...",
        )
