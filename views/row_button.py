from PyQt6.QtCore import Qt
from PyQt6.QtGui import QCursor
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QPushButton

from views.elided_label import ElidedLabel
from views.icons import IconLabel


class RowButton(QPushButton):
    """A whole row to click: an icon, a title, a dimmed detail that is cut to fit, and
    optionally a dimmed text at the right end."""

    HEIGHT = 36

    def __init__(self, icon: str, title: str, detail: str, tooltip: str, trailing: str = ""):
        super().__init__()
        self.setObjectName("RowButton")
        self.setFixedHeight(self.HEIGHT)
        self.setToolTip(tooltip)
        self.setAccessibleName(title)
        self.setAccessibleDescription(f"{detail} {trailing}".strip())

        title_label = QLabel(title)
        title_label.setObjectName("ItemTitle")
        title_label.setTextFormat(Qt.TextFormat.PlainText)
        detail_label = ElidedLabel(detail, Qt.TextElideMode.ElideMiddle)
        detail_label.setObjectName("MutedText")
        self.trailing_label = QLabel(trailing)
        self.trailing_label.setObjectName("MutedText")
        self.trailing_label.setVisible(bool(trailing))

        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 0, 10, 0)
        layout.setSpacing(10)
        layout.addWidget(IconLabel(icon))
        layout.addWidget(title_label)
        layout.addWidget(detail_label, 1)
        layout.addWidget(self.trailing_label)
        # The labels must not take the mouse from the row, or its highlight would flicker
        for label in self.findChildren(QLabel):
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    # --- Highlight ---
    # Set here instead of with :hover, which misses a row that appears under a mouse that
    # isn't moving, and stays on after a click that opened a dialog or left the page.

    def is_highlighted(self) -> bool:
        return bool(self.property("highlighted"))

    def _set_highlighted(self, is_on: bool):
        if is_on != self.is_highlighted():
            self.setProperty("highlighted", is_on)
            self.style().unpolish(self)
            self.style().polish(self)
            self.update()

    def enterEvent(self, event):
        super().enterEvent(event)
        self._set_highlighted(True)

    def leaveEvent(self, event):
        super().leaveEvent(event)
        self._set_highlighted(False)

    def mouseMoveEvent(self, event):
        super().mouseMoveEvent(event)
        self._set_highlighted(self.rect().contains(event.position().toPoint()))

    def showEvent(self, event):
        super().showEvent(event)
        self._follow_mouse()

    def moveEvent(self, event):
        super().moveEvent(event)
        self._follow_mouse()

    def hideEvent(self, event):
        super().hideEvent(event)
        self._set_highlighted(False)

    def _follow_mouse(self):
        """Check where the mouse is, after the row itself appeared or moved."""
        if self.isVisible():
            position = self.mapFromGlobal(QCursor.pos())
            self._set_highlighted(
                self.visibleRegion().contains(position) and self.window().isActiveWindow()
            )
