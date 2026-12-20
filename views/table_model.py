import pandas as pd
from PyQt6.QtCore import QAbstractTableModel, Qt, QModelIndex, pyqtSignal


class PandasTableModel(QAbstractTableModel):
    data_edited = pyqtSignal(int, int, object)  # row, col, new_value
    column_renamed = pyqtSignal(str, str)      # old_name, new_name

    def __init__(self, df: pd.DataFrame | None = None, editable: bool = True):
        super().__init__()
        self._df = df if df is not None else pd.DataFrame()
        self.editable = editable

    def set_dataframe(self, df: pd.DataFrame):
        self.beginResetModel()
        self._df = df
        self.endResetModel()

    def get_dataframe(self) -> pd.DataFrame:
        return self._df

    def rowCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._df.index)

    def columnCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._df.columns)

    def data(self, index: QModelIndex, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        value = self._df.iat[index.row(), index.column()]
        if role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.EditRole):
            return "" if pd.isna(value) else str(value)
        return None

    def setData(self, index: QModelIndex, value, role=Qt.ItemDataRole.EditRole) -> bool:
        if not index.isValid() or role != Qt.ItemDataRole.EditRole or not self.editable:
            return False

        row, col = index.row(), index.column()
        col_dtype = self._df.dtypes.iloc[col]

        try:
            if value == "":
                casted = pd.NA
            elif pd.api.types.is_integer_dtype(col_dtype):
                casted = int(value)
            elif pd.api.types.is_float_dtype(col_dtype):
                casted = float(value)
            elif pd.api.types.is_bool_dtype(col_dtype):
                casted = str(value).strip().lower() in ("true", "1", "yes")
            else:
                casted = value
        except (ValueError, TypeError):
            # Reject invalid type conversion rather than corrupting the column
            return False

        self._df.iat[row, col] = casted
        self.dataChanged.emit(index, index, [Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.EditRole])
        self.data_edited.emit(row, col, casted)
        return True

    def flags(self, index: QModelIndex):
        if not index.isValid():
            return Qt.ItemFlag.NoItemFlags
        base = Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
        if self.editable:
            base |= Qt.ItemFlag.ItemIsEditable
        return base

    def headerData(self, section: int, orientation: Qt.Orientation, role=Qt.ItemDataRole.DisplayRole):
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        if orientation == Qt.Orientation.Horizontal:
            return str(self._df.columns[section])
        return str(self._df.index[section])

    def sort(self, column: int, order: Qt.SortOrder = Qt.SortOrder.AscendingOrder):
        if self._df.empty:
            return
        self.layoutAboutToBeChanged.emit()
        col_name = self._df.columns[column]
        ascending = order == Qt.SortOrder.AscendingOrder
        self._df.sort_values(by=col_name, ascending=ascending, inplace=True, kind="mergesort")
        self._df.reset_index(drop=True, inplace=True)
        self.layoutChanged.emit()

    def rename_column(self, col_index: int, new_name: str) -> bool:
        new_name = new_name.strip()
        if not new_name or col_index < 0 or col_index >= len(self._df.columns):
            return False

        old_name = str(self._df.columns[col_index])
        if new_name == old_name or new_name in self._df.columns:
            return False

        cols = list(self._df.columns)
        cols[col_index] = new_name
        self._df.columns = cols

        self.headerDataChanged.emit(Qt.Orientation.Horizontal, col_index, col_index)
        self.column_renamed.emit(old_name, new_name)
        return True