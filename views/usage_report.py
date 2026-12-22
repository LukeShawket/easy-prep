from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QLabel, QVBoxLayout, QWidget

from views.icons import IconLabel


class UsageReport(QWidget):
    """Placeholder for a summary of how the app is used. Its contents aren't decided yet.

    Add the real widgets to `body`, and hide `placeholder`.
    """

    def __init__(self):
        super().__init__()
        self.setObjectName("FormContainer")
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(10, 0, 10, 10)

        self.placeholder = QWidget()
        self.placeholder.setObjectName("FormContainer")
        icon = IconLabel("sigma", size=28)
        icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        text = QLabel("Your usage summary will appear here.")
        text.setObjectName("MutedText")
        text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout = QVBoxLayout(self.placeholder)
        layout.setSpacing(8)
        layout.addStretch()
        layout.addWidget(icon)
        layout.addWidget(text)
        layout.addStretch()
        self.body.addWidget(self.placeholder, 1)
