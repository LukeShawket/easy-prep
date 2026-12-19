import ast
from pathlib import Path
from PyQt6.QtWidgets import (
    QMainWindow,
    QWidget,
    QVBoxLayout,
    QLabel,
    QStackedWidget,
    QStatusBar,
    QProgressBar,
    QFileDialog,
)
from PyQt6.QtCore import Qt

from services.parser import Parser
from services.plugin_loader import load_plugins
from services.data_worker import DataWorker
from models.workspace import WorkSpace
from views.theme import DARK_THEME
from views.title_bar import CustomTitleBar
from views.home_view import HomeView
from views.dashboard_view import DashboardView


class EasyPrepWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Easy Prep")
        self.resize(1280, 820)
        self.setStyleSheet(DARK_THEME)
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint)

        # Core backend
        self.worker = DataWorker()
        self.work_space = WorkSpace()
        self.app_base = self.get_app_dict()
        self.apps = load_plugins(app_base=self.app_base)
        self._load_result = None

        self._build_ui()

    def _build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        root_layout = QVBoxLayout(central)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # Custom title bar (app/file-level actions)
        self.title_bar = CustomTitleBar(self)
        root_layout.addWidget(self.title_bar)

        self.title_bar.btn_home.clicked.connect(self._go_home)
        self.title_bar.btn_open.clicked.connect(self.open_file_dialog)

        # Stacked views: 0 = Home, 1 = Dashboard
        self.stack = QStackedWidget()
        root_layout.addWidget(self.stack, 1)

        self.home_page = HomeView()
        self.home_page.file_selected.connect(self.parse_file)

        self.dashboard_page = DashboardView()
        self.dashboard_page.sheet_selected.connect(self._on_sheet_selected)
        self.dashboard_page.action_selected.connect(self._on_action_selected)
        self.dashboard_page.btn_data.clicked.connect(self.dashboard_page.show_table_view)
        self.dashboard_page.btn_sql.clicked.connect(self._open_sql_editor)
        self.dashboard_page.btn_run.clicked.connect(self._run_current_view)
        self.dashboard_page.btn_clear.clicked.connect(self._clear_current_view)
        self.dashboard_page.sql_editor.run_requested.connect(self._run_sql_query)
        self.dashboard_page.btn_run_block.clicked.connect(self._run_sql_block)
        self.dashboard_page.btn_format_sql.clicked.connect(self.dashboard_page.sql_editor.format_sql)
        self.dashboard_page.btn_save_sql.clicked.connect(self._save_sql_file)

        self.stack.addWidget(self.home_page)
        self.stack.addWidget(self.dashboard_page)

        # Status bar
        self.status_bar = QStatusBar()
        self.setStatusBar(self.status_bar)
        self.status_label = QLabel("Ready")
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)  # indeterminate
        self.progress.hide()

        self.status_bar.addWidget(self.status_label, 1)
        self.status_bar.addPermanentWidget(self.progress)

    def _go_home(self):
        self.stack.setCurrentIndex(0)
        self.title_bar.set_workspace_mode(False)

    def open_file_dialog(self):
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Open Data File",
            "",
            "Data Files (*.csv *.xlsx *.xls *.parquet *.pq *.json *.txt);;All Files (*)",
        )
        if path:
            self.parse_file(path)

    def parse_file(self, path: str):
        self.worker.run(
            tasks=lambda: self._parse_task(path),
            progress=self.update_status,
            done=self._file_loaded,
            p_text="Loading file...",
        )

    def _parse_task(self, path: str):
        parser = Parser()
        data = parser.parse_file(path)
        self._load_result = (data, parser)

    def _file_loaded(self):
        if not self._load_result:
            return
        data, parser = self._load_result
        self.work_space.load_work_space_data(data=data, parser=parser)
        self.work_space.register_tables()

        self.title_bar.set_workspace_mode(True)

        action_names = [a.b_name for a in self.apps]
        self.dashboard_page.load_workspace(self.work_space, action_names)
        self.stack.setCurrentIndex(1)
        self.update_status(
            f"Loaded {self.work_space.file_type} | Sheet: {self.work_space.current_sheet_name} | Ready",
            False,
        )

    def _on_sheet_selected(self, sheet_name: str):
        self.work_space.update_current_data(sheet_name)
        self.dashboard_page.update_kpis(
            rows=self.work_space.current_row_count,
            columns=self.work_space.current_columns_count,
        )
        self.dashboard_page.table_view.load_dataframe(self.work_space.current_sheet)
        self.dashboard_page.show_table_view()
        self.update_status(f"Sheet: {sheet_name} | Ready", False)

    def _on_action_selected(self, action_name: str):
        for plugin in self.apps:
            if plugin.b_name == action_name:
                self.dashboard_page.show_process_view(
                    plugin, self.work_space.current_columns
                )
                self.update_status(f"Action: {action_name}", False)
                return

    def _open_sql_editor(self):
        self.dashboard_page.toggle_sql_editor(self.work_space.current_sheet_name)

    def _run_current_view(self):
        current = self.dashboard_page.center_stack.currentWidget()
        if current is self.dashboard_page.sql_editor:
            sql = self.dashboard_page.sql_editor.get_sql()
            if sql:
                self._run_sql_query(sql)
        elif current is self.dashboard_page.process_view:
            self._run_active_plugin()

    def _clear_current_view(self):
        current = self.dashboard_page.center_stack.currentWidget()
        if current is self.dashboard_page.sql_editor:
            self.dashboard_page.sql_editor.set_sql("")
        elif current is self.dashboard_page.process_view:
            self.dashboard_page.process_view.reset_form()
        elif current is self.dashboard_page.table_view:
            self.dashboard_page.table_view.search_input.clear()

    def _run_active_plugin(self):
        plugin = self.dashboard_page.process_view.current_app
        if not plugin:
            return
        self.dashboard_page.process_view.apply_values_to_plugin()
        df = plugin.start_app(df=self.work_space.current_sheet, db=self.work_space.db)
        self.dashboard_page.table_view.load_dataframe(df)
        self.dashboard_page.update_kpis(rows=len(df), columns=len(df.columns))
        self.dashboard_page.show_table_view()
        self.update_status(f"Ran {plugin.b_name} — {len(df):,} rows", False)

    def _run_sql_query(self, sql: str):
        try:
            df = self.work_space.db.execute(sql).df()
            self.dashboard_page.table_view.load_dataframe(df)
            self.dashboard_page.update_kpis(rows=len(df), columns=len(df.columns))
            self.dashboard_page.show_table_view()
            self.update_status(f"SQL executed — {len(df):,} rows returned", False)
        except Exception as e:
            self.update_status(f"SQL Error: {e}", False)

    def update_status(self, text: str = "", animate: bool = False):
        if text:
            self.status_label.setText(text)
        self.progress.setVisible(animate)

    def get_app_dict(self):
        result = {}
        for tools_file in Path("apps").glob("*.py"):
            with open(tools_file, "r", encoding="utf-8") as f:
                tree = ast.parse(f.read())
            clss = [node.name for node in ast.walk(tree) if isinstance(node, ast.ClassDef)]
            if clss:
                result[tools_file.stem] = clss[0]
        return result

    def _run_sql_block(self):
        sql = self.dashboard_page.sql_editor.get_selected_or_current_block()
        if sql:
            self._run_sql_query(sql)

    def _save_sql_file(self):
        sql = self.dashboard_page.sql_editor.get_sql()
        if not sql:
            self.update_status("Nothing to save — SQL editor is empty.", False)
            return
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Save SQL Query",
            "",
            "SQL Files (*.sql);;Text Files (*.txt);;All Files (*)",
        )
        if path:
            Path(path).write_text(sql, encoding="utf-8")
            self.update_status(f"Saved query to {Path(path).name}", False)