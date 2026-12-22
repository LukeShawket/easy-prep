from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QHBoxLayout, QLabel

from views.frameless_dialog import FramelessDialog
from views.icons import IconButton


class MessageDialog(FramelessDialog):
    """Short message with an OK button."""

    def __init__(self, title: str, message: str, parent=None):
        super().__init__(title, parent)
        self.setFixedWidth(400)

        label = QLabel(message)
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setWordWrap(True)
        self.body.addWidget(label)

        buttons = QHBoxLayout()
        buttons.addStretch()
        ok = IconButton("check", "Close this message", "OK", primary=True)
        ok.setDefault(True)
        ok.clicked.connect(self.accept)
        buttons.addWidget(ok)
        self.body.addLayout(buttons)

    @classmethod
    def show_message(cls, parent, title: str, message: str):
        cls(title, message, parent=parent).exec()
