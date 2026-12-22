from collections.abc import Iterable
from typing import Any, NamedTuple

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QVBoxLayout,
    QWidget,
)

from views.detail_delegate import DETAIL_ROLE, DetailDelegate
from views.icons import IconButton

VALUE_ROLE = Qt.ItemDataRole.UserRole


class CheckOption(NamedTuple):
    value: Any
    label: str
    detail: str = ""  # shown dimmed after the label
    is_checked: bool = False


class CheckList(QWidget):
    """List in which any number of options can be ticked."""

    changed = pyqtSignal()

    def __init__(self, options: Iterable[CheckOption], max_rows: int = 7):
        super().__init__()
        self.setObjectName("FormInput")
        self._max_rows = max_rows

        self.list = QListWidget()
        self.list.setObjectName("CheckList")
        self.list.setItemDelegate(DetailDelegate(self.list))
        self.list.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.list.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        for option in options:
            item = QListWidgetItem(option.label, self.list)
            item.setData(VALUE_ROLE, option.value)
            item.setData(DETAIL_ROLE, option.detail)
            item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(
                Qt.CheckState.Checked if option.is_checked else Qt.CheckState.Unchecked
            )

        self.count = QLabel()
        self.count.setObjectName("MutedText")
        self.btn_all = IconButton("list-checks", "Tick every item", "Select All")
        self.btn_all.clicked.connect(lambda: self._set_all(Qt.CheckState.Checked))
        self.btn_none = IconButton("x", "Untick every item", "Deselect All")
        self.btn_none.clicked.connect(lambda: self._set_all(Qt.CheckState.Unchecked))
        tools = QHBoxLayout()
        tools.addWidget(self.count, 1)
        for button in (self.btn_all, self.btn_none):
            button.setAutoDefault(False)
            tools.addWidget(button)

        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(6)
        column.addWidget(self.list)
        column.addLayout(tools)

        self.list.itemChanged.connect(self._on_changed)
        self._update_count()

    def showEvent(self, event):
        super().showEvent(event)
        # As tall as its rows, up to a limit. The style's row height is known only now.
        rows = max(1, min(self.list.count(), self._max_rows))
        height = max(self.list.sizeHintForRow(0), 20) * rows + 2 * self.list.frameWidth() + 10
        self.list.setFixedHeight(height)

    def values(self) -> list:
        """The values of the ticked options."""
        items = [self.list.item(index) for index in range(self.list.count())]
        return [i.data(VALUE_ROLE) for i in items if i.checkState() == Qt.CheckState.Checked]

    def _set_all(self, state: Qt.CheckState):
        self.list.blockSignals(True)
        for index in range(self.list.count()):
            self.list.item(index).setCheckState(state)
        self.list.blockSignals(False)
        self.list.viewport().update()
        self._on_changed()

    def _on_changed(self):
        self._update_count()
        self.changed.emit()

    def _update_count(self):
        self.count.setText(f"{len(self.values())} of {self.list.count()} selected")
