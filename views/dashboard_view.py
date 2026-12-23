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
from views.schema_view import SchemaView
from views.table_view import DataTableView
from views.sql_tabs import SqlTabs
from views.process_view import ProcessView
from views.view_tabs import ViewTabs

RUN_SQL_TIP = "Run the selected SQL, or the whole query if nothing is selected (Ctrl+Enter)"
RUN_TOOL_TIP = "Run this tool on the current table"


class DashboardView(QWidget):
    """The workspace: the databases, and beside them its views as tabs next to each other.

    Every view keeps what is in it while another one is open.
    """

    tab_opened = pyqtSignal()  # by the user, so the view may need something to show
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

        # Workspace card: the tabs, the buttons of the open one, and the views
        center_card = QFrame()
        center_card.setObjectName("Card")
        center_layout = QVBoxLayout(center_card)
        center_layout.setContentsMargins(12, 12, 12, 12)
        center_layout.setSpacing(10)

        action_bar = QHBoxLayout()
        action_bar.setSpacing(6)

        self.tabs = ViewTabs("Data View", "Schema", "SQL Editor", "Actions")
        self.tabs.set_icons("table-2", "columns-3", "square-terminal", "zap")
        self.tabs.setAccessibleName("Workspace")
        self.tabs.currentChanged.connect(self._on_tab_opened)

        # Contextual: Plugin-only
        self.btn_actions = IconButton(
            "zap", "Choose a tool to run on the current table", "Choose Tool"
        )
        self.btn_actions.setObjectName("ActionsButton")
        self.actions_menu = QMenu(self.btn_actions)
        self.actions_menu.triggered.connect(self._on_action)
        self.act_add_plugins: QAction | None = None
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

        action_bar.addWidget(self.tabs)
        action_bar.addStretch()
        for btn in (self.btn_undo, self.btn_redo, self.btn_save):
            action_bar.addWidget(btn)

        # A row of their own, so that they can't make the window or the tree narrower
        self.view_bar = QWidget()
        self.view_bar.setObjectName("FormInput")
        view_buttons = QHBoxLayout(self.view_bar)
        view_buttons.setContentsMargins(0, 0, 0, 0)
        view_buttons.setSpacing(6)
        for btn in (
            self.btn_actions,
            self.btn_run,
            self.btn_format_sql,
            self.btn_load_sql,
            self.btn_save_sql,
            self.btn_clear,
        ):
            view_buttons.addWidget(btn)
        view_buttons.addStretch()

        center_layout.addLayout(action_bar)
        center_layout.addWidget(self.view_bar)

        self.center_stack = QStackedWidget()  # in the order of the tabs

        self.table_view = DataTableView()
        self.schema_page = SchemaView()
        self.sql_editor = SqlTabs()
        self.process_view = ProcessView()

        # Results open inside these two views and never touch the data table
        self.sql_page = ResultSplit(self.sql_editor)
        self.tool_page = ResultSplit(self.process_view)

        for page in (self.table_view, self.schema_page, self.sql_page, self.tool_page):
            self.center_stack.addWidget(page)
        self.process_view.tool_selected.connect(self.action_selected)
        self.process_view.form_changed.connect(self._sync_action_bar)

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

    def is_schema_view(self) -> bool:
        return self.center_stack.currentWidget() is self.schema_page

    def is_sql_view(self) -> bool:
        return self.center_stack.currentWidget() is self.sql_page

    def is_tool_view(self) -> bool:
        return self.center_stack.currentWidget() is self.tool_page

    def _sync_action_bar(self):
        is_sql = self.is_sql_view()
        is_plugin = self.is_tool_view()

        has_form = is_plugin and self.process_view.has_form
        self.view_bar.setVisible(is_sql or is_plugin)
        self.btn_actions.setVisible(is_plugin)
        self.btn_run.setVisible(is_sql or has_form)
        self.btn_run.setToolTip(RUN_SQL_TIP if is_sql else RUN_TOOL_TIP)
        self.btn_format_sql.setVisible(is_sql)
        self.btn_load_sql.setVisible(is_sql)
        self.btn_save_sql.setVisible(is_sql)
        self.btn_clear.setVisible(has_form)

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

    # --- Switching between the views ---

    def _on_tab_opened(self, index: int):
        self.center_stack.setCurrentIndex(index)
        self.tab_opened.emit()

    def _show(self, page: QWidget):
        self.tabs.blockSignals(True)
        self.tabs.setCurrentIndex(self.center_stack.indexOf(page))
        self.tabs.blockSignals(False)
        self.center_stack.setCurrentWidget(page)

    def show_table_view(self):
        self._show(self.table_view)

    def show_schema(self):
        self._show(self.schema_page)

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
        self._show(self.sql_page)

    def show_process_view(self):
        self._show(self.tool_page)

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
