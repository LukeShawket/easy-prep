import pandas as pd
from PyQt6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QTableView,
    QLineEdit,
    QLabel,
    QHeaderView,
)
from PyQt6.QtCore import Qt

from views.table_model import PandasTableModel
from PyQt6.QtWidgets import QInputDialog


class DataTableView(QWidget):
    def __init__(self, editable: bool = True, parent=None):
        super().__init__(parent)
        self._source_df = pd.DataFrame()
        self.model = PandasTableModel(editable=editable)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        # Toolbar: quick search + row/col indicator
        toolbar = QHBoxLayout()
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Filter rows...")
        self.search_input.textChanged.connect(self._apply_filter)

        self.shape_label = QLabel("0 rows × 0 cols")
        self.shape_label.setStyleSheet("color: #94a3b8;")

        toolbar.addWidget(self.search_input, 1)
        toolbar.addWidget(self.shape_label)
        layout.addLayout(toolbar)

        # Table view
        self.table = QTableView()
        self.table.setModel(self.model)
        self.table.setAlternatingRowColors(True)
        self.table.setSortingEnabled(True)
        self.table.setSelectionBehavior(QTableView.SelectionBehavior.SelectItems)
        self.table.setSelectionMode(QTableView.SelectionMode.ExtendedSelection)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.table.horizontalHeader().setDefaultSectionSize(140)
        self.table.verticalHeader().setDefaultSectionSize(28)

        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header.setDefaultSectionSize(140)
        header.sectionDoubleClicked.connect(self._on_header_double_clicked)

        layout.addWidget(self.table, 1)

    def load_dataframe(self, df: pd.DataFrame):
        self._source_df = df
        self.search_input.clear()
        self.model.set_dataframe(df)
        self._update_shape_label(df)

    def _apply_filter(self, text: str):
        query = text.strip().lower()
        if not query or self._source_df.empty:
            self.model.set_dataframe(self._source_df)
            self._update_shape_label(self._source_df)
            return

        mask = self._source_df.astype(str).apply(
            lambda col: col.str.lower().str.contains(query, na=False)
        ).any(axis=1)
        filtered = self._source_df[mask].reset_index(drop=True)
        self.model.set_dataframe(filtered)
        self._update_shape_label(filtered)

    def _update_shape_label(self, df: pd.DataFrame):
        self.shape_label.setText(f"{len(df):,} rows × {len(df.columns)} cols")


    def _on_header_double_clicked(self, col_index: int):
        if not self.model.editable:
            return
        df = self.model.get_dataframe()
        if col_index < 0 or col_index >= len(df.columns):
            return

        old_name = str(df.columns[col_index])
        new_name, ok = QInputDialog.getText(
            self,
            "Rename Column",
            "New column name:",
            text=old_name,
        )
        if ok and new_name.strip():
            self.model.rename_column(col_index, new_name)