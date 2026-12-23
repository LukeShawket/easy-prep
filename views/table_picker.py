from collections.abc import Iterable

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QVBoxLayout,
    QWidget,
)

from models.db_connection import RemoteTable, TableSelection, by_schema
from views.detail_delegate import DETAIL_ROLE, DetailDelegate
from views.elided_label import ElidedLabel
from views.icons import IconButton

KEY_ROLE = Qt.ItemDataRole.UserRole


class TablePicker(QWidget):
    """Picks tables of a database, one schema at a time.

    What is ticked in one schema stays picked while another is shown. The limit is for all
    of them together.
    """

    changed = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.setObjectName("FormInput")
        self.selection = TableSelection()
        self._schemas: dict[str, list[RemoteTable]] = {}

        self.schema_combo = QComboBox()
        self.schema_combo.setAccessibleName("Schema")
        self.schema_combo.setMinimumWidth(180)
        self.schema_combo.currentIndexChanged.connect(self._show_schema)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search tables")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._apply_search)
        top = QHBoxLayout()
        top.setSpacing(8)
        top.addWidget(QLabel("Schema"))
        top.addWidget(self.schema_combo)
        top.addWidget(self.search, 1)

        self.list = QListWidget()
        self.list.setObjectName("CheckList")
        self.list.setAccessibleName("Tables and views")
        self.list.setItemDelegate(DetailDelegate(self.list))
        self.list.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.list.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.list.itemChanged.connect(self._on_ticked)

        self.counter = QLabel()
        self.counter.setObjectName("ItemTitle")
        self.picked = ElidedLabel()
        self.picked.setObjectName("MutedText")
        self.btn_clear = IconButton("x", "Untick the tables of every schema", "Clear")
        self.btn_clear.setAutoDefault(False)
        self.btn_clear.clicked.connect(self.clear)
        bottom = QHBoxLayout()
        bottom.setSpacing(10)
        bottom.addWidget(self.counter)
        bottom.addWidget(self.picked, 1)
        bottom.addWidget(self.btn_clear)
        self.notice = QLabel()
        self.notice.setObjectName("WarningText")
        self.notice.setWordWrap(True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        layout.addLayout(top)
        layout.addWidget(self.list, 1)
        layout.addLayout(bottom)
        layout.addWidget(self.notice)
        self._update()

    def set_tables(self, tables: Iterable[RemoteTable], first_schema: str = ""):
        """Offer the tables of another database, with none of them picked."""
        self._schemas = by_schema(tables)
        self.selection.clear()
        self.schema_combo.blockSignals(True)
        self.schema_combo.clear()
        for schema, found in self._schemas.items():
            self.schema_combo.addItem(schema)
            self.schema_combo.setItemData(
                self.schema_combo.count() - 1, f"{len(found):,} tables", Qt.ItemDataRole.ToolTipRole
            )
        self.schema_combo.setCurrentIndex(max(0, self.schema_combo.findText(first_schema)))
        self.schema_combo.blockSignals(False)
        self.search.clear()
        self._show_schema()

    def set_limit(self, limit: int | None):
        """The most that can be picked. None is no limit. What is picked stays."""
        self.selection.limit = limit
        self._update()

    def clear(self):
        self.selection.clear()
        self._show_schema()
        self.changed.emit()

    def _show_schema(self):
        self.list.blockSignals(True)
        self.list.clear()
        for table in self._schemas.get(self.schema_combo.currentText(), ()):
            item = QListWidgetItem(table.name, self.list)
            key = (table.schema, table.name)
            item.setData(KEY_ROLE, key)
            item.setData(DETAIL_ROLE, "view" if table.is_view else "")
            item.setCheckState(
                Qt.CheckState.Checked if key in self.selection else Qt.CheckState.Unchecked
            )
        self.list.blockSignals(False)
        self._apply_search()
        self._update()

    def _apply_search(self):
        text = self.search.text().strip().lower()
        for item in self._items():
            item.setHidden(text not in item.text().lower())

    def _items(self) -> list[QListWidgetItem]:
        return [self.list.item(index) for index in range(self.list.count())]

    def _on_ticked(self, item: QListWidgetItem):
        key = item.data(KEY_ROLE)
        if item.checkState() == Qt.CheckState.Checked:
            self.selection.pick(key)
        else:
            self.selection.unpick(key)
        self._update()
        self.changed.emit()

    def _update(self):
        """Show the count, and let nothing more be ticked once the limit is reached."""
        is_full = self.selection.is_full
        self.list.blockSignals(True)
        for item in self._items():
            flags = Qt.ItemFlag.ItemIsUserCheckable
            if not is_full or item.data(KEY_ROLE) in self.selection:
                flags |= Qt.ItemFlag.ItemIsEnabled
            item.setFlags(flags)
        self.list.blockSignals(False)
        self.list.viewport().update()
        limit, excess = self.selection.limit, self.selection.excess
        self.counter.setText(
            f"Selected: {len(self.selection)}" + ("" if limit is None else f" / {limit}")
        )
        self.picked.set_full_text(", ".join(".".join(key) for key in self.selection))
        self.btn_clear.setEnabled(len(self.selection) > 0)
        if excess:
            self.notice.setText(
                f"Only {limit} more can be live. Untick {excess}, or copy the tables instead."
            )
        elif is_full:
            self.notice.setText("That is the most that can be live. Untick one to pick another.")
        self.notice.setVisible(is_full)
