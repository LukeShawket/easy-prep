from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QKeySequence, QShortcut
from PyQt6.QtWidgets import (
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from models.grid import GridContent, GridPage
from views.icons import IconButton
from views.name_dialog import NameDialog
from views.table_model import GridTableModel


class DataTableView(QWidget):
    """Table with a SQL filter bar above it and page buttons below it."""

    filter_requested = pyqtSignal(str)  # SQL condition, "" to show every row
    sort_requested = pyqtSignal(int)  # column
    page_requested = pyqtSignal(int)
    column_rename_requested = pyqtSignal(int, str)  # column, new name
    undo_requested = pyqtSignal()
    redo_requested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.model = GridTableModel()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        layout.addLayout(self._build_filter_bar())

        self.filter_error = QLabel()
        self.filter_error.setObjectName("ErrorText")
        self.filter_error.setTextFormat(Qt.TextFormat.PlainText)
        self.filter_error.setWordWrap(True)
        self.filter_error.hide()
        layout.addWidget(self.filter_error)

        layout.addWidget(self._build_table(), 1)
        layout.addLayout(self._build_footer())

        for keys, signal in (
            ("Ctrl+Z", self.undo_requested),
            ("Ctrl+Y", self.redo_requested),
            ("Ctrl+Shift+Z", self.redo_requested),
        ):
            shortcut = QShortcut(QKeySequence(keys), self)
            shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            shortcut.activated.connect(signal)

    def _build_filter_bar(self) -> QHBoxLayout:
        self.filter_input = QLineEdit()
        self.filter_input.setPlaceholderText(
            "Filter all rows with a SQL condition, such as  price > 10 AND city = 'Paris'"
        )
        self.filter_input.returnPressed.connect(self._request_filter)
        apply = IconButton("funnel", "Show only the rows that match (Enter)", "Filter")
        apply.clicked.connect(self._request_filter)
        clear = IconButton("x", "Clear the filter and show every row")
        clear.clicked.connect(self.clear_filter)

        bar = QHBoxLayout()
        bar.addWidget(self.filter_input, 1)
        bar.addWidget(apply)
        bar.addWidget(clear)
        return bar

    def _build_table(self) -> QTableView:
        self.table = QTableView()
        self.table.setModel(self.model)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QTableView.SelectionBehavior.SelectItems)
        self.table.setSelectionMode(QTableView.SelectionMode.ExtendedSelection)
        self.table.verticalHeader().setDefaultSectionSize(28)

        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header.setDefaultSectionSize(140)
        header.setSectionsClickable(True)
        header.setToolTip("Click to sort, double-click to rename")
        header.sectionClicked.connect(self.sort_requested)
        header.sectionDoubleClicked.connect(self._on_header_double_clicked)
        return self.table

    def _build_footer(self) -> QHBoxLayout:
        self.rows_label = QLabel()
        self.rows_label.setObjectName("MutedText")
        self.page_label = QLabel()
        self.page_label.setObjectName("MutedText")
        self.btn_previous = IconButton("chevron-left", "Previous page")
        self.btn_previous.clicked.connect(
            lambda: self.page_requested.emit(self.model.page.page - 1)
        )
        self.btn_next = IconButton("chevron-right", "Next page")
        self.btn_next.clicked.connect(lambda: self.page_requested.emit(self.model.page.page + 1))

        footer = QHBoxLayout()
        footer.addWidget(self.rows_label, 1)
        footer.addWidget(self.btn_previous)
        footer.addWidget(self.page_label)
        footer.addWidget(self.btn_next)
        return footer

    # --- Public API ---

    def show_page(self, content: GridContent | None, page: GridPage):
        """Show a page of rows, and the filter and sorting it was read with."""
        if page.first_row != self.model.page.first_row:
            self.table.scrollToTop()
        self.model.set_page(page)
        self.filter_input.setText(content.where if content else "")
        self.show_filter_error("")

        header = self.table.horizontalHeader()
        is_sorted = content is not None and content.order_by is not None
        header.setSortIndicatorShown(is_sorted)
        if is_sorted:
            header.setSortIndicator(
                content.order_by,
                Qt.SortOrder.DescendingOrder if content.descending else Qt.SortOrder.AscendingOrder,
            )
        self._update_footer(content, page)

    def show_filter_error(self, message: str):
        """Explain below the filter bar why it can't be used. The rows stay as they are."""
        self.filter_error.setText(message)
        self.filter_error.setVisible(bool(message))

    def clear_filter(self):
        self.filter_input.clear()
        self._request_filter()

    # --- Internals ---

    def _update_footer(self, content: GridContent | None, page: GridPage):
        count = len(page.rows.index)
        shown = f"{page.first_row + 1:,}–{page.first_row + count:,} of " if count else ""
        matching = "matching " if content and content.where else ""
        self.rows_label.setText(
            f"{shown}{page.total_rows:,} {matching}rows × {len(page.rows.columns)} columns"
        )
        self.page_label.setText(f"Page {page.page + 1:,} of {page.page_count:,}")
        self.btn_previous.setEnabled(page.page > 0)
        self.btn_next.setEnabled(page.page < page.page_count - 1)

    def _request_filter(self):
        self.filter_requested.emit(self.filter_input.text().strip())

    def _on_header_double_clicked(self, column: int):
        names = self.model.column_names()
        if not self.model.page.can_edit or not 0 <= column < len(names):
            return
        old_name = names[column]
        dialog = NameDialog(
            "Rename Column",
            "New column name:",
            ok_text="Rename",
            default_name=old_name,
            taken_names=[name for name in names if name != old_name],
            parent=self,
        )
        if dialog.exec() and dialog.name != old_name:
            self.column_rename_requested.emit(column, dialog.name)
