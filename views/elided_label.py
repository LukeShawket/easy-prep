from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QLabel, QSizePolicy


class ElidedLabel(QLabel):
    """One line of text that is cut to the space there is. A tooltip has all of it."""

    def __init__(self, text: str = "", mode=Qt.TextElideMode.ElideRight):
        super().__init__()
        self._mode = mode
        self._full_text = ""
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.set_full_text(text)

    def full_text(self) -> str:
        return self._full_text

    def set_full_text(self, text: str):
        self._full_text = text
        self.setAccessibleName(text)
        self._elide()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._elide()

    def _elide(self):
        line = " ".join(self._full_text.split())
        shown = self.fontMetrics().elidedText(line, self._mode, self.width())
        self.setText(shown)
        self.setToolTip(self._full_text if shown != line else "")
