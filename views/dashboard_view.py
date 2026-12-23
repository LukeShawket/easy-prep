from PyQt6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QFrame,
    QMenu,
    QSplitter,
    QStackedWidget,
)
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QAction
import re

from views.database_panel import DatabasePanel
from views.icons import IconButton
from views.result_split import ResultSplit
from views.table_view import DataTableView
from views.sql_tabs import SqlTabs
from views.process_view import ProcessView

RUN_SQL_TIP = "Run the selected SQL, or the whole query if nothing is selected (Ctrl+Enter)"
RUN_TOOL_TIP = "Run this tool on the current table"


class DashboardView(QWidget):
    action_selected = pyqtSignal(str)
    add_plugins_requested = pyqtSignal()
    undo_requested = pyqtSignal()
    redo_requested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._build_ui()

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(14)

        # Workspace card: contextual toolbar and shared view stack
        center_card = QFrame()
        center_card.setObjectName("Card")
        center_layout = QVBoxLayout(center_card)
        center_layout.setContentsMargins(12, 12, 12, 12)
        center_layout.setSpacing(10)

        action_bar = QHBoxLayout()
        action_bar.setSpacing(6)

        # Always visible
        self.btn_data = IconButton("table-2", "Show the current table", "Data")
        self.btn_sql = IconButton("square-terminal", "Show or hide the SQL editor", "SQL")
        self.btn_actions = IconButton(
            "zap", "Choose a tool to run on the current table", "Actions"
        )
        self.btn_actions.setObjectName("ActionsButton")
        self.actions_menu = QMenu(self.btn_actions)
        self.actions_menu.triggered.connect(self._on_action)
        self.btn_actions.setMenu(self.actions_menu)

        # Contextual: Run (SQL + Plugins)
        self.btn_run = IconButton(
            "play", RUN_TOOL_TIP, "Run", primary=True
        )

        # Contextual: SQL-only
        self.btn_format_sql = IconButton("text-align-start", "Put SQL keywords in capitals", "Format")
        self.btn_load_sql = IconButton("folder-open", "Open a .sql file in the editor", "Load SQL")
        self.btn_save_sql = IconButton("file-code", "Save the query to a .sql file", "Save SQL")

        # Contextual: Plugin-only
        self.btn_clear = IconButton("eraser", "Reset this tool's options", "Clear")

        # Always visible (right side)
        self.btn_undo = IconButton("undo-2", "Nothing to undo")
        self.btn_undo.clicked.connect(self.undo_requested)
        self.btn_redo = IconButton("redo-2", "Nothing to redo")
        self.btn_redo.clicked.connect(self.redo_requested)
        self.btn_save = IconButton(
            "save", "Save every row of the table or result on screen as a new table", "Save"
        )

        for btn in (
            self.btn_data,
            self.btn_sql,
            self.btn_actions,
            self.btn_run,
            self.btn_format_sql,
            self.btn_load_sql,
            self.btn_save_sql,
            self.btn_clear,
        ):
            action_bar.addWidget(btn)

        action_bar.addStretch()
        for btn in (self.btn_undo, self.btn_redo, self.btn_save):
            action_bar.addWidget(btn)

        center_layout.addLayout(action_bar)

        # Single shared stack: 0 = Table View, 1 = SQL Editor, 2 = Process View
        self.center_stack = QStackedWidget()

        self.table_view = DataTableView()
        self.sql_editor = SqlTabs()
        self.process_view = ProcessView()

        # Results open inside these two views and never touch the data table
        self.sql_page = ResultSplit(self.sql_editor)
        self.tool_page = ResultSplit(self.process_view)

        self.center_stack.addWidget(self.table_view)     # index 0
        self.center_stack.addWidget(self.sql_page)       # index 1
        self.center_stack.addWidget(self.tool_page)      # index 2

        self.center_stack.currentChanged.connect(lambda _: self._sync_action_bar())
        self._sync_action_bar()

        center_layout.addWidget(self.center_stack, 1)

        # Left: database tree, resized by dragging the splitter
        self.db_panel = DatabasePanel()
        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setHandleWidth(12)
        self.splitter.setChildrenCollapsible(False)
        self.splitter.addWidget(self.db_panel)
        self.splitter.addWidget(center_card)
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setSizes([270, 970])

        root.addWidget(self.splitter, 1)

    def is_sql_view(self) -> bool:
        return self.center_stack.currentWidget() is self.sql_page

    def is_tool_view(self) -> bool:
        return self.center_stack.currentWidget() is self.tool_page

    def _sync_action_bar(self):
        is_sql = self.is_sql_view()
        is_plugin = self.is_tool_view()

        self.btn_run.setVisible(is_sql or is_plugin)
        self.btn_run.setToolTip(RUN_SQL_TIP if is_sql else RUN_TOOL_TIP)
        self.btn_format_sql.setVisible(is_sql)
        self.btn_load_sql.setVisible(is_sql)
        self.btn_save_sql.setVisible(is_sql)
        self.btn_clear.setVisible(is_plugin)

    def show_undo_state(self, undo_label: str, redo_label: str):
        """Say what the undo and redo buttons would do. "" disables a button."""
        for button, verb, label, keys in (
            (self.btn_undo, "Undo", undo_label, "Ctrl+Z"),
            (self.btn_redo, "Redo", redo_label, "Ctrl+Y"),
        ):
            button.setEnabled(bool(label))
            button.setToolTip(
                f"{verb} {label} ({keys})" if label else f"Nothing to {verb.lower()}"
            )

    def show_table_view(self):
        self.center_stack.setCurrentWidget(self.table_view)

    def show_sql_editor(self, table_ref: str | None = None):
        """Open the editor on a table, given as a quoted SQL reference."""
        if table_ref:
            current_sql = self.sql_editor.get_sql()
            if not current_sql:
                self.sql_editor.set_sql(f"SELECT *\nFROM {table_ref}\nLIMIT 100")
            else:
                # Replace the table name after FROM while keeping the rest of your query
                updated_sql = re.sub(
                    r'(\bFROM\s+)(?:"[^"]+"(?:\."[^"]+")*|[^\s;]+)',
                    lambda match: match.group(1) + table_ref,
                    current_sql,
                    count=1,
                    flags=re.IGNORECASE,
                )
                self.sql_editor.set_sql(updated_sql)
        self.center_stack.setCurrentWidget(self.sql_page)

    def toggle_sql_editor(self, table_ref: str | None = None):
        if self.is_sql_view():
            self.show_table_view()
        else:
            # A query that is already written stays as it is, to match its results
            self.show_sql_editor(None if self.sql_editor.get_sql() else table_ref)

    def show_process_view(self):
        self.center_stack.setCurrentWidget(self.tool_page)

    def set_actions(self, names: list[str]):
        """List the tools, and below them the item that adds more."""
        self.actions_menu.clear()
        for name in names:
            self.actions_menu.addAction(name.replace("&", "&&")).setData(name)
        self.actions_menu.addSeparator()
        self.act_add_plugins = self.actions_menu.addAction("Add Plugins...")

    def _on_action(self, action: QAction):
        if action is self.act_add_plugins:
            self.add_plugins_requested.emit()
        else:
            self.action_selected.emit(action.data())
