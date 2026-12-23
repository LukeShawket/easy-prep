from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QKeySequence, QShortcut
from PyQt6.QtWidgets import (
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMenu,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from models.grid import GridContent, GridPage
from services.table_changer import COLUMN_TYPES
from views.icons import IconButton, themed_icon
from views.name_dialog import NameDialog
from views.table_model import GridTableModel


class DataTableView(QWidget):
    """Table with a SQL filter bar above it and page buttons below it.

    One that is `for_results` shows what a query or tool returned, which can't be edited.
    """

    filter_requested = pyqtSignal(str)  # SQL condition, "" to show every row
    sort_requested = pyqtSignal(int)  # column
    page_requested = pyqtSignal(int)
    column_rename_requested = pyqtSignal(int, str)  # column, new name
    undo_requested = pyqtSignal()
    redo_requested = pyqtSignal()
    # From the menu of a table of the database
    type_change_requested = pyqtSignal(int, str)  # column, id of a ColumnType
    column_drop_requested = pyqtSignal(int)
    rows_drop_requested = pyqtSignal(list)  # row ids
    # From the menu of a result
    export_requested = pyqtSignal()
    print_requested = pyqtSignal()
    reload_requested = pyqtSignal()

    def __init__(self, for_results: bool = False, parent=None):
        super().__init__(parent)
        self._for_results = for_results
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
        if self._for_results:
            self.table.setEditTriggers(QTableView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableView.SelectionBehavior.SelectItems)
        self.table.setSelectionMode(QTableView.SelectionMode.ExtendedSelection)
        self.table.verticalHeader().setDefaultSectionSize(28)

        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header.setDefaultSectionSize(140)
        header.setSectionsClickable(True)
        header.setToolTip(
            "Click to sort, right-click for more"
            if self._for_results
            else "Click to sort, double-click to rename, right-click for more"
        )
        header.sectionClicked.connect(self.sort_requested)
        header.sectionDoubleClicked.connect(self._on_header_double_clicked)

        for area, show_menu in (
            (self.table, self._show_cell_menu),
            (header, self._show_column_menu),
            (self.table.verticalHeader(), self._show_row_menu),
        ):
            area.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            area.customContextMenuRequested.connect(show_menu)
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

    # --- Menus ---

    def _show_cell_menu(self, position):
        index = self.table.indexAt(position)
        menu = QMenu(self)
        if self._for_results:
            self._add_result_actions(menu)
        elif index.isValid() and self.model.page.can_edit:
            selection = self.table.selectionModel()
            rows = {index.row()}
            if selection.isSelected(index):
                rows = {selected.row() for selected in selection.selectedIndexes()}
            self._add_row_actions(menu, rows)
            menu.addSeparator()
            self._add_column_actions(menu, index.column())
        self._open_menu(menu, self.table.viewport().mapToGlobal(position))

    def _show_column_menu(self, position):
        header = self.table.horizontalHeader()
        column = header.logicalIndexAt(position)
        menu = QMenu(self)
        if self._for_results:
            self._add_result_actions(menu)
        elif column >= 0 and self.model.page.can_edit:
            self._add_column_actions(menu, column)
        self._open_menu(menu, header.mapToGlobal(position))

    def _show_row_menu(self, position):
        header = self.table.verticalHeader()
        row = header.logicalIndexAt(position)
        menu = QMenu(self)
        if self._for_results:
            self._add_result_actions(menu)
        elif row >= 0 and self.model.page.can_edit:
            selected = {index.row() for index in self.table.selectionModel().selectedRows()}
            self._add_row_actions(menu, selected if row in selected else {row})
        self._open_menu(menu, header.mapToGlobal(position))

    @staticmethod
    def _open_menu(menu: QMenu, position):
        if not menu.isEmpty():
            menu.exec(position)
        menu.deleteLater()

    def _add_result_actions(self, menu: QMenu):
        if not len(self.model.page.rows.columns):
            return
        menu.addAction(
            themed_icon("file-output"), "Export...", lambda: self.export_requested.emit()
        )
        menu.addAction(themed_icon("printer"), "Print...", lambda: self.print_requested.emit())
        menu.addSeparator()
        menu.addAction(themed_icon("refresh-cw"), "Reload", lambda: self.reload_requested.emit())

    def _add_column_actions(self, menu: QMenu, column: int):
        name = self.model.column_names()[column]
        short = name if len(name) <= 30 else f"{name[:29]}…"
        short = short.replace("&", "&&")
        types = menu.addMenu(themed_icon("columns-3"), f'Change Type of "{short}"')
        for column_type in COLUMN_TYPES:
            types.addAction(
                column_type.label,
                lambda type_id=column_type.id: self.type_change_requested.emit(column, type_id),
            )
        menu.addAction(
            themed_icon("trash-2", "error"),
            f'Drop Column "{short}"',
            lambda: self.column_drop_requested.emit(column),
        )

    def _add_row_actions(self, menu: QMenu, rows: set[int]):
        row_ids = [self.model.page.row_ids[row] for row in sorted(rows)]
        menu.addAction(
            themed_icon("trash-2", "error"),
            "Drop Row" if len(rows) == 1 else f"Drop {len(rows)} Rows",
            lambda: self.rows_drop_requested.emit(row_ids),
        )

    # --- Internals ---

    def _update_footer(self, content: GridContent | None, page: GridPage):
        count = len(page.rows.index)
        shown = f"{page.first_row + 1:,}–{page.first_row + count:,} of " if count else ""
        matching = "matching " if content and content.where else ""
        total = f"{page.total_rows:,}"
        pages = f"Page {page.page + 1:,} of {page.page_count:,}"
        if page.is_preview:  # nobody has counted the rows yet
            shown = f"First {count:,} of " if page.is_estimate else "First "
            total = f"about {total}" if page.is_estimate else total
            pages = "Preview"
        self.rows_label.setText(
            f"{shown}{total} {matching}rows × {len(page.rows.columns)} columns"
        )
        self.page_label.setText(pages)
        self.page_label.setToolTip(
            "The rest of this Excel sheet is loaded when you need it, such as for the next page, "
            "a filter or a query" if page.is_preview else ""
        )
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
