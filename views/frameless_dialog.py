from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QDialog, QFrame, QVBoxLayout

from views.title_bar import WindowTitleBar


class FramelessDialog(QDialog):
    """Dialog with the app's own title bar in place of the native one.

    Subclasses put their widgets in `self.body`.
    """

    def __init__(self, title: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)

        frame = QFrame()
        frame.setObjectName("DialogFrame")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(frame)

        layout = QVBoxLayout(frame)
        layout.setContentsMargins(1, 1, 1, 1)  # keeps the border visible
        layout.setSpacing(0)
        layout.addWidget(WindowTitleBar(self, title))

        self.body = QVBoxLayout()
        self.body.setContentsMargins(18, 16, 18, 16)
        self.body.setSpacing(10)
        layout.addLayout(self.body)
