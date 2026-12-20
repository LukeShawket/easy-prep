import ast
from pathlib import Path
from PyQt6.QtWidgets import QFileDialog

from services.parser import Parser
from services.sql_executor import SQLExecutor
from services.plugin_loader import load_plugins
from views.add_sheet_dialog import AddSheetDialog
from views.export_dialog import ExportDialog


class AppController:
    def __init__(self, window, work_space, worker):
        self.win = window
        self.work_space = work_space
        self.worker = worker

        self.app_base = self._get_app_dict()
        self.apps = load_plugins(app_base=self.app_base)
        self._load_result = None
        self._import_count = 0

        self._wire_signals()

    def _wire_signals(self):
        tb = self.win.title_bar
        home = self.win.home_page
        dash = self.win.dashboard_page

        # Title bar
        tb.btn_home.clicked.connect(self.go_home)
        tb.btn_open.clicked.connect(self.open_file_dialog)
        tb.btn_import.clicked.connect(self.import_into_current_db)
        tb.btn_export.clicked.connect(self.open_export_dialog)

        # Home page
        home.file_selected.connect(self.parse_file)
        home.folder_selected.connect(self.parse_file)

        # Dashboard
        dash.sheet_selected.connect(self.on_sheet_selected)
        dash.action_selected.connect(self.on_action_selected)
        dash.btn_data.clicked.connect(dash.show_table_view)
        dash.btn_sql.clicked.connect(self.open_sql_editor)
        dash.btn_run.clicked.connect(self.run_current_view)
        dash.btn_clear.clicked.connect(self.clear_current_view)
        dash.btn_run_block.clicked.connect(self.run_sql_block)
        dash.btn_format_sql.clicked.connect(dash.sql_editor.format_sql)
        dash.btn_save_sql.clicked.connect(self.save_sql_file)
        dash.btn_save.clicked.connect(self.open_save_sheet_dialog)
        dash.sql_editor.run_requested.connect(self.run_sql_query)
        dash.table_view.model.column_renamed.connect(self.on_column_renamed)

    # --- Navigation & Open ---

    def go_home(self):
        self.win.stack.setCurrentIndex(0)
        self.win.title_bar.set_workspace_mode(False)

    def open_file_dialog(self):
        path, _ = QFileDialog.getOpenFileName(
            self.win,
            "Open File or Database",
            "",
            "All Supported (*.duckdb *.csv *.xlsx *.xls *.parquet *.pq *.json *.txt);;"
            "DuckDB Database (*.duckdb);;"
            "Data Files (*.csv *.xlsx *.xls *.parquet *.pq *.json *.txt);;"
            "All Files (*)",
        )
        if path:
            self.parse_file(path)

    def parse_file(self, path: str):
        target = Path(path)
        if target.is_file() and target.suffix.lower() == ".duckdb":
            self.worker.run(
                tasks=lambda: self._open_db_task(str(target)),
                progress=self.win.update_status,
                done=self._file_loaded,
                p_text=f"Opening {target.name}...",
            )
            return

        self.worker.run(
            tasks=lambda: self._parse_task(path),
            progress=self.win.update_status,
            done=self._file_loaded,
            p_text=f"Loading {target.name}...",
        )

    def _open_db_task(self, db_path: str):
        self.work_space.open_existing_database(db_path)
        self._load_result = self.work_space.entries

    def _parse_task(self, path: str):
        parser = Parser()
        entries = parser.scan_path(path)
        if entries:
            self.work_space.load_from_source(path, entries, parser)
        self._load_result = self.work_space.entries if entries else None

    def _file_loaded(self):
        if not self._load_result:
            self.win.update_status("No supported data files found.", False)
            return

        self.win.title_bar.set_workspace_mode(True)
        action_names = [a.b_name for a in self.apps]
        self.win.dashboard_page.load_workspace(self.work_space, action_names)
        self.win.stack.setCurrentIndex(1)

        db_label = "Temp DB" if self.work_space.is_temp else self.work_space.db_path.name
        self.win.update_status(
            f"{db_label} | {self.work_space.sheet_count} table(s) | "
            f"Previewing first {self.work_space.PREVIEW_ROWS} rows of {self.work_space.current_sheet_name}",
            False,
        )

    # --- Import into Active DB ---

    def import_into_current_db(self):
        if self.work_space.db is None:
            self.win.update_status("Open a database or workspace before importing.", False)
            return

        paths, _ = QFileDialog.getOpenFileNames(
            self.win,
            "Import Files into Current Database",
            "",
            "Data Files (*.csv *.xlsx *.xls *.parquet *.pq *.json *.txt);;All Files (*)",
        )
        if not paths:
            return

        self.worker.run(
            tasks=lambda: self._import_files_task(paths),
            progress=self.win.update_status,
            done=self._import_finished,
            p_text=f"Importing {len(paths)} file(s)...",
        )

    def _import_files_task(self, paths: list[str]):
        parser = Parser()
        added = 0
        for p in paths:
            entries = parser.scan_path(p)
            self.work_space.append_entries(entries)
            added += len(entries)
        self._import_count = added

    def _import_finished(self):
        action_names = [a.b_name for a in self.apps]
        self.win.dashboard_page.load_workspace(self.work_space, action_names)
        self.win.update_status(
            f"Imported {self._import_count} table(s) into current database.",
            False,
        )

    # --- Workspace Actions ---

    def on_sheet_selected(self, sheet_name: str):
        self.work_space.update_current_data(sheet_name, preview_only=True)
        self.win.dashboard_page.update_kpis(
            rows=self.work_space.current_row_count,
            columns=self.work_space.current_columns_count,
        )
        self.win.dashboard_page.table_view.load_dataframe(self.work_space.current_sheet)
        self.win.dashboard_page.show_table_view()
        self.win.update_status(
            f"Table: {sheet_name} ({self.work_space.current_row_count:,} total rows, "
            f"previewing {len(self.work_space.current_sheet)})",
            False,
        )

    def on_action_selected(self, action_name: str):
        for plugin in self.apps:
            if plugin.b_name == action_name:
                self.win.dashboard_page.show_process_view(
                    plugin, self.work_space.current_columns
                )
                self.win.update_status(f"Action: {action_name}", False)
                return

    def open_sql_editor(self):
        self.win.dashboard_page.toggle_sql_editor(self.work_space.current_sheet_name)

    def run_current_view(self):
        dash = self.win.dashboard_page
        current = dash.center_stack.currentWidget()
        if current is dash.sql_editor:
            sql = dash.sql_editor.get_sql()
            if sql:
                self.run_sql_query(sql)
        elif current is dash.process_view:
            self.run_active_plugin()

    def clear_current_view(self):
        dash = self.win.dashboard_page
        current = dash.center_stack.currentWidget()
        if current is dash.sql_editor:
            dash.sql_editor.set_sql("")
        elif current is dash.process_view:
            dash.process_view.reset_form()
        elif current is dash.table_view:
            dash.table_view.search_input.clear()

    def run_active_plugin(self):
        dash = self.win.dashboard_page
        plugin = dash.process_view.current_app
        if not plugin:
            return
        dash.process_view.apply_values_to_plugin()
        df_full = self.work_space.get_table_df(self.work_space.current_sheet_name, limit=None)
        df = plugin.start_app(df=df_full, db=self.work_space.db)
        dash.table_view.load_dataframe(df)
        dash.update_kpis(rows=len(df), columns=len(df.columns))
        dash.show_table_view()
        self.win.update_status(f"Ran {plugin.b_name} — {len(df):,} rows", False)

    def run_sql_query(self, sql: str):
        dash = self.win.dashboard_page
        try:
            df = SQLExecutor.execute(self.work_space.db, sql)
            dash.table_view.load_dataframe(df)
            dash.update_kpis(rows=len(df), columns=len(df.columns))
            dash.show_table_view()
            self.win.update_status(f"SQL executed — {len(df):,} rows returned", False)
        except Exception as e:
            self.win.update_status(f"SQL Error: {e}", False)

    def run_sql_block(self):
        sql = self.win.dashboard_page.sql_editor.get_selected_or_current_block()
        if sql:
            self.run_sql_query(sql)

    def save_sql_file(self):
        sql = self.win.dashboard_page.sql_editor.get_sql()
        if not sql:
            self.win.update_status("Nothing to save — SQL editor is empty.", False)
            return
        path, _ = QFileDialog.getSaveFileName(
            self.win,
            "Save SQL Query",
            "",
            "SQL Files (*.sql);;Text Files (*.txt);;All Files (*)",
        )
        if path:
            Path(path).write_text(sql, encoding="utf-8")
            self.win.update_status(f"Saved query to {Path(path).name}", False)

    def open_save_sheet_dialog(self):
        dash = self.win.dashboard_page
        df = dash.table_view.model.get_dataframe()
        if df is None or df.empty:
            self.win.update_status("Nothing to save — table is empty.", False)
            return

        dialog = AddSheetDialog(
            existing_names=list(self.work_space.raw_data.keys()),
            default_name=f"{self.work_space.current_sheet_name}_copy",
            parent=self.win,
        )
        if dialog.exec() and dialog.sheet_name:
            table_name = self.work_space.add_saved_sheet(dialog.sheet_name, df)
            btn = dash.add_sheet_button(table_name)
            dash._set_active_button(dash.sheet_buttons, btn)
            self.work_space.update_current_data(table_name, preview_only=True)
            dash.update_kpis(
                sheets=self.work_space.sheet_count,
                rows=self.work_space.current_row_count,
                columns=self.work_space.current_columns_count,
            )
            self.win.update_status(f'Saved table "{table_name}" ({len(df):,} rows)', False)

    def open_export_dialog(self):
        df = self.win.dashboard_page.table_view.model.get_dataframe()
        if df is None or df.empty:
            self.win.update_status("Nothing to export — table is empty.", False)
            return

        dialog = ExportDialog(
            df=df,
            default_name=self.work_space.current_sheet_name or "export",
            parent=self.win,
        )
        if dialog.exec() and dialog.exported_path:
            self.win.update_status(f"Exported to {Path(dialog.exported_path).name}", False)

    def save_database_dialog(self):
        if self.work_space.db is None:
            return
        default_dir = Path.home() / ".easyprep" / "databases"
        default_dir.mkdir(parents=True, exist_ok=True)
        path, _ = QFileDialog.getSaveFileName(
            self.win,
            "Save Database",
            str(default_dir / (self.work_space.db_path.name if self.work_space.db_path else "workspace.duckdb")),
            "DuckDB Database (*.duckdb)",
        )
        if path:
            self.work_space.save_database_as(path)
            self.win.update_status(f"Database saved to {Path(path).name}", False)

    def _get_app_dict(self):
        result = {}
        for tools_file in Path("apps").glob("*.py"):
            with open(tools_file, "r", encoding="utf-8") as f:
                tree = ast.parse(f.read())
            clss = [node.name for node in ast.walk(tree) if isinstance(node, ast.ClassDef)]
            if clss:
                result[tools_file.stem] = clss[0]
        return result

    def on_column_renamed(self, old_name: str, new_name: str):
        name = self.work_space.current_sheet_name
        if name and self.work_space.db is not None:
            try:
                self.work_space.rename_column(name, old_name, new_name)
                self.win.update_status(f'Renamed column "{old_name}" → "{new_name}"', False)
            except Exception as e:
                self.win.update_status(f"Rename failed: {e}", False)