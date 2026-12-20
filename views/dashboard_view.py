from PyQt6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QFrame,
    QScrollArea,
    QStackedWidget,
)
from PyQt6.QtCore import Qt, pyqtSignal
import re

from views.table_view import DataTableView
from views.sql_editor_view import SQLEditor
from views.process_view import ProcessView


class DashboardView(QWidget):
    sheet_selected = pyqtSignal(str)
    action_selected = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.sheet_buttons: dict[str, QPushButton] = {}
        self.action_buttons: dict[str, QPushButton] = {}
        self.kpi_labels: dict[str, QLabel] = {}
        self._build_ui()

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(14)

        # Header
        header = QLabel("File Overview")
        header.setStyleSheet("font-size: 18px; font-weight: bold; color: #f8fafc;")
        root.addWidget(header)

        # KPI Cards row
        cards_row = QHBoxLayout()
        cards_row.setSpacing(12)
        for key in ("Sheets", "Rows", "Columns", "File Size"):
            card = QFrame()
            card.setObjectName("Card")
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(16, 12, 16, 12)
            card_layout.setSpacing(4)

            title_lbl = QLabel(key)
            title_lbl.setObjectName("MutedText")
            val_lbl = QLabel("—")
            val_lbl.setStyleSheet("font-size: 20px; font-weight: bold; color: #f8fafc;")

            card_layout.addWidget(title_lbl)
            card_layout.addWidget(val_lbl)
            cards_row.addWidget(card, 1)
            self.kpi_labels[key] = val_lbl

        root.addLayout(cards_row)

        # Main 3-column workspace
        workspace = QHBoxLayout()
        workspace.setSpacing(12)

        # Left: Sheets sidebar
        sheets_panel, self.sheets_layout = self._build_sidebar("SHEETS", width=190)
        workspace.addWidget(sheets_panel)

        # Center: Persistent contextual toolbar + single shared view stack
        center_card = QFrame()
        center_card.setObjectName("Card")
        center_layout = QVBoxLayout(center_card)
        center_layout.setContentsMargins(12, 12, 12, 12)
        center_layout.setSpacing(10)

        action_bar = QHBoxLayout()
        action_bar.setSpacing(6)

        # Always visible
        self.btn_data = QPushButton("Data")
        self.btn_sql = QPushButton("SQL")

        # Contextual: Run (SQL + Plugins)
        self.btn_run = QPushButton("Run")
        self.btn_run.setObjectName("PrimaryButton")

        # Contextual: SQL-only
        self.btn_run_block = QPushButton("Run Block")
        self.btn_format_sql = QPushButton("Format")
        self.btn_save_sql = QPushButton("Save SQL")

        # Contextual: Plugin-only
        self.btn_clear = QPushButton("Clear")

        # Always visible (right side)
        self.btn_save = QPushButton("Save")

        for btn in (
            self.btn_data,
            self.btn_sql,
            self.btn_run,
            self.btn_run_block,
            self.btn_format_sql,
            self.btn_save_sql,
            self.btn_clear,
        ):
            action_bar.addWidget(btn)

        action_bar.addStretch()
        action_bar.addWidget(self.btn_save)

        center_layout.addLayout(action_bar)

        # Single shared stack: 0 = Table View, 1 = SQL Editor, 2 = Process View
        self.center_stack = QStackedWidget()

        self.table_view = DataTableView(editable=True)
        self.sql_editor = SQLEditor()
        self.process_view = ProcessView()

        self.center_stack.addWidget(self.table_view)     # index 0
        self.center_stack.addWidget(self.sql_editor)     # index 1
        self.center_stack.addWidget(self.process_view)   # index 2

        self.center_stack.currentChanged.connect(self._sync_action_bar)
        self._sync_action_bar(0)

        center_layout.addWidget(self.center_stack, 1)
        workspace.addWidget(center_card, 1)

        # Right: Actions sidebar
        actions_panel, self.actions_layout = self._build_sidebar("ACTIONS", width=190)
        workspace.addWidget(actions_panel)

        root.addLayout(workspace, 1)

    def _build_sidebar(self, title: str, width: int = 190):
        panel = QFrame()
        panel.setObjectName("Card")
        panel.setFixedWidth(width)

        outer = QVBoxLayout(panel)
        outer.setContentsMargins(10, 12, 10, 10)
        outer.setSpacing(8)

        lbl = QLabel(title)
        lbl.setObjectName("SectionTitle")
        lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        outer.addWidget(lbl)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet("background: transparent;")

        container = QWidget()
        container.setStyleSheet("background: transparent;")
        btn_layout = QVBoxLayout(container)
        btn_layout.setContentsMargins(0, 0, 0, 0)
        btn_layout.setSpacing(6)
        btn_layout.addStretch()

        scroll.setWidget(container)
        outer.addWidget(scroll, 1)

        return panel, btn_layout

    def _sync_action_bar(self, index: int):
        current = self.center_stack.widget(index)
        is_sql = current is self.sql_editor
        is_plugin = current is self.process_view

        self.btn_run.setVisible(is_sql or is_plugin)
        self.btn_run_block.setVisible(is_sql)
        self.btn_format_sql.setVisible(is_sql)
        self.btn_save_sql.setVisible(is_sql)
        self.btn_clear.setVisible(is_plugin)

    def show_table_view(self):
        self.center_stack.setCurrentWidget(self.table_view)

    def show_sql_editor(self, sheet_name: str | None = None):
        if sheet_name:
            current_sql = self.sql_editor.get_sql()
            if not current_sql:
                self.sql_editor.set_sql(f'SELECT *\nFROM "{sheet_name}"\nLIMIT 100')
            else:
                # Replace the table name after FROM while keeping the rest of your query
                updated_sql = re.sub(
                    r'(\bFROM\s+)(?:"[^"]+"|\S+)',
                    rf'\1"{sheet_name}"',
                    current_sql,
                    count=1,
                    flags=re.IGNORECASE,
                )
                self.sql_editor.set_sql(updated_sql)
        self.center_stack.setCurrentWidget(self.sql_editor)

    def toggle_sql_editor(self, sheet_name: str | None = None):
        if self.center_stack.currentWidget() is self.sql_editor:
            self.show_table_view()
        else:
            self.show_sql_editor(sheet_name)

    def show_process_view(self, plugin_app, columns: list[str]):
        self.process_view.load_plugin(plugin_app, columns)
        self.center_stack.setCurrentWidget(self.process_view)

    def load_workspace(self, work_space, action_names: list[str]):
        self.update_kpis(
            sheets=work_space.sheet_count,
            rows=work_space.current_row_count,
            columns=work_space.current_columns_count,
            file_size=f"{work_space.memo_usage} MB",
        )

        # Populate Sheets sidebar
        self._clear_layout(self.sheets_layout)
        self.sheet_buttons.clear()
        for name in work_space.raw_data.keys():
            btn = self.add_sheet_button(name)
            if name == work_space.current_sheet_name:
                self._set_active_button(self.sheet_buttons, btn)

        # Populate Actions sidebar
        self._clear_layout(self.actions_layout)
        self.action_buttons.clear()
        for act_name in action_names:
            btn = QPushButton(act_name)
            btn.setMinimumHeight(36)
            btn.clicked.connect(lambda checked, n=act_name: self._on_action_clicked(n))
            self.actions_layout.insertWidget(self.actions_layout.count() - 1, btn)
            self.action_buttons[act_name] = btn

        # Load active sheet into table
        self.table_view.load_dataframe(work_space.current_sheet)
        self.show_table_view()

    def add_sheet_button(self, name: str) -> QPushButton:
        btn = QPushButton(name)
        btn.setMinimumHeight(36)
        btn.clicked.connect(lambda checked, n=name: self._on_sheet_clicked(n))
        self.sheets_layout.insertWidget(self.sheets_layout.count() - 1, btn)
        self.sheet_buttons[name] = btn
        return btn

    def update_kpis(self, sheets=None, rows=None, columns=None, file_size=None):
        if sheets is not None:
            self.kpi_labels["Sheets"].setText(f"{sheets:,}")
        if rows is not None:
            self.kpi_labels["Rows"].setText(f"{rows:,}")
        if columns is not None:
            self.kpi_labels["Columns"].setText(f"{columns:,}")
        if file_size is not None:
            self.kpi_labels["File Size"].setText(str(file_size))

    def _on_sheet_clicked(self, name: str):
        self._set_active_button(self.sheet_buttons, self.sheet_buttons[name])
        self.sheet_selected.emit(name)

    def _on_action_clicked(self, name: str):
        self._set_active_button(self.action_buttons, self.action_buttons[name])
        self.action_selected.emit(name)

    def _set_active_button(self, group: dict[str, QPushButton], active_btn: QPushButton):
        for btn in group.values():
            btn.setObjectName("PrimaryButton" if btn is active_btn else "")
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    def _clear_layout(self, layout: QVBoxLayout):
        while layout.count() > 1:  # keep trailing stretch
            item = layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()