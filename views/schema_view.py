from PyQt6.QtWidgets import QVBoxLayout, QWidget

from views.elided_label import ElidedLabel
from views.table_view import DataTableView


class SchemaView(QWidget):
    """What is known about a table or database, such as the types of its columns."""

    HINT = "Open a table to see its columns here."

    def __init__(self):
        super().__init__()
        self.title = ElidedLabel(self.HINT)
        self.title.setObjectName("DropTitle")
        self.table_view = DataTableView(for_results=True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.setSpacing(8)
        layout.addWidget(self.title)
        layout.addWidget(self.table_view, 1)

    def set_title(self, title: str):
        self.title.set_full_text(title or self.HINT)
