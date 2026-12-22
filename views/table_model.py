import numpy as np
import pandas as pd
from PyQt6.QtCore import QAbstractTableModel, QModelIndex, Qt, pyqtSignal

from models.grid import GridPage


class GridTableModel(QAbstractTableModel):
    """Shows one page of rows. Edits are only reported: whoever listens applies them."""

    cell_edited = pyqtSignal(object, int, str)  # row id, column, text

    def __init__(self):
        super().__init__()
        self.page = GridPage()

    def set_page(self, page: GridPage):
        same_rows = page.row_ids and page.row_ids == self.page.row_ids
        if same_rows and list(page.rows.columns) == list(self.page.rows.columns):
            # Same rows with new values: keep the selection and scroll position
            self.page = page
            last = self.index(self.rowCount() - 1, self.columnCount() - 1)
            self.dataChanged.emit(self.index(0, 0), last)
            return
        self.beginResetModel()
        self.page = page
        self.endResetModel()

    def column_names(self) -> list[str]:
        return [str(column) for column in self.page.rows.columns]

    def rowCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.page.rows.index)

    def columnCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.page.rows.columns)

    def data(self, index: QModelIndex, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        if role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.EditRole):
            value = self.page.rows.iat[index.row(), index.column()]
            if isinstance(value, np.ndarray):
                return str(value.tolist())  # [1, 2] can be typed back, unlike [1 2]
            is_empty = pd.api.types.is_scalar(value) and pd.isna(value)
            return "" if is_empty else str(value)
        return None

    def setData(self, index: QModelIndex, value, role=Qt.ItemDataRole.EditRole) -> bool:
        if not index.isValid() or role != Qt.ItemDataRole.EditRole or not self.page.can_edit:
            return False
        if value != self.data(index, role):
            self.cell_edited.emit(self.page.row_ids[index.row()], index.column(), value)
        return False  # the cell keeps its value until the change is applied

    def flags(self, index: QModelIndex):
        if not index.isValid():
            return Qt.ItemFlag.NoItemFlags
        base = Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
        return base | Qt.ItemFlag.ItemIsEditable if self.page.can_edit else base

    def headerData(self, section: int, orientation: Qt.Orientation, role=Qt.ItemDataRole.DisplayRole):
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        if orientation == Qt.Orientation.Horizontal:
            return str(self.page.rows.columns[section])
        return f"{self.page.first_row + section + 1:,}"
