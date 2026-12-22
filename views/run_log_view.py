from PyQt6.QtCore import QAbstractTableModel, QModelIndex, Qt
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import QHeaderView, QTableView

from models.run_log import FAILED, RunEntry
from views.theme import theme_manager


class _RunLogModel(QAbstractTableModel):
    HEADERS = ("Execution Time", "Status", "Time Duration", "Rows Checked/Affected", "Message")

    def __init__(self):
        super().__init__()
        self.entries: list[RunEntry] = []

    def set_entries(self, entries: list[RunEntry]):
        self.beginResetModel()
        self.entries = list(entries)
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.entries)

    def columnCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.HEADERS)

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if role == Qt.ItemDataRole.DisplayRole and orientation == Qt.Orientation.Horizontal:
            return self.HEADERS[section]
        return None

    def data(self, index: QModelIndex, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        entry = self.entries[index.row()]
        if role == Qt.ItemDataRole.DisplayRole:
            return (
                f"{entry.time:%Y-%m-%d %H:%M:%S}",
                entry.status,
                entry.duration_text,
                entry.rows or "—",
                " ".join(entry.message.split()),
            )[index.column()]
        if role == Qt.ItemDataRole.ToolTipRole and index.column() == 4:
            return entry.message
        if role == Qt.ItemDataRole.ForegroundRole and index.column() == 1:
            return QColor(getattr(theme_manager.colors, "error" if entry.status == FAILED else "active"))
        return None


class RunLogView(QTableView):
    """What was run, newest first."""

    WIDTHS = (160, 90, 120, 180)

    def __init__(self):
        super().__init__()
        self.log = _RunLogModel()
        self.setModel(self.log)
        self.setAlternatingRowColors(True)
        self.setSelectionBehavior(QTableView.SelectionBehavior.SelectRows)
        self.setWordWrap(False)
        self.verticalHeader().hide()
        self.verticalHeader().setDefaultSectionSize(28)
        header = self.horizontalHeader()
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header.setStretchLastSection(True)
        for column, width in enumerate(self.WIDTHS):
            self.setColumnWidth(column, width)
        theme_manager.changed.connect(self.viewport().update)

    def set_entries(self, entries: list[RunEntry]):
        self.log.set_entries(entries)
        self.scrollToTop()
