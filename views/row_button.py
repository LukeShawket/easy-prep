from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QPushButton

from views.elided_label import ElidedLabel
from views.icons import IconLabel


class RowButton(QPushButton):
    """A whole row to click: an icon, a title, and a dimmed detail that is cut to fit."""

    HEIGHT = 36

    def __init__(self, icon: str, title: str, detail: str, tooltip: str):
        super().__init__()
        self.setObjectName("RowButton")
        self.setFixedHeight(self.HEIGHT)
        self.setToolTip(tooltip)
        self.setAccessibleName(title)
        self.setAccessibleDescription(detail)

        title_label = QLabel(title)
        title_label.setObjectName("ItemTitle")
        title_label.setTextFormat(Qt.TextFormat.PlainText)
        detail_label = ElidedLabel(detail, Qt.TextElideMode.ElideMiddle)
        detail_label.setObjectName("MutedText")

        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 0, 10, 0)
        layout.setSpacing(10)
        layout.addWidget(IconLabel(icon))
        layout.addWidget(title_label)
        layout.addWidget(detail_label, 1)
