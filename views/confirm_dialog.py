from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QHBoxLayout, QLabel

from views.frameless_dialog import FramelessDialog
from views.icons import IconButton


class ConfirmDialog(FramelessDialog):
    """Asks before something that can't simply be undone. Cancel is the default."""

    def __init__(self, title: str, message: str, ok_text: str, icon: str = "check", parent=None):
        super().__init__(title, parent)
        self.setFixedWidth(440)

        label = QLabel(message)
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setWordWrap(True)
        self.body.addWidget(label)

        self.btn_cancel = IconButton("x", "Close without changing anything", "Cancel")
        self.btn_cancel.setDefault(True)
        self.btn_cancel.clicked.connect(self.reject)
        self.btn_ok = IconButton(icon, title, ok_text, primary=True)
        self.btn_ok.setObjectName("DangerButton")
        self.btn_ok.setAutoDefault(False)
        self.btn_ok.clicked.connect(self.accept)
        buttons = QHBoxLayout()
        buttons.addStretch()
        buttons.addWidget(self.btn_cancel)
        buttons.addWidget(self.btn_ok)
        self.body.addSpacing(6)
        self.body.addLayout(buttons)
        self.btn_cancel.setFocus()

    @classmethod
    def ask(cls, parent, title: str, message: str, ok_text: str, icon: str = "check") -> bool:
        return bool(cls(title, message, ok_text, icon, parent).exec())
