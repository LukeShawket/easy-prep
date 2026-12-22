from PyQt6.QtCore import QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QPainter, QPen
from PyQt6.QtWidgets import QWidget

from views.theme import theme_manager


class Spinner(QWidget):
    """A turning ring that shows that something is being worked on. Turns while visible."""

    SIZE = 16
    LINE = 2
    FRAME_MS = 33
    STEP = 12  # degrees per frame, so a turn takes a second
    ARC = 100  # degrees of the ring that are lit

    def __init__(self):
        super().__init__()
        self.setFixedSize(self.SIZE, self.SIZE)
        self.setAccessibleName("Working")
        self.angle = 0
        self._timer = QTimer(self)
        self._timer.setInterval(self.FRAME_MS)
        self._timer.timeout.connect(self._turn)

    def is_turning(self) -> bool:
        return self._timer.isActive()

    def showEvent(self, event):
        super().showEvent(event)
        self._timer.start()

    def hideEvent(self, event):
        super().hideEvent(event)
        self._timer.stop()

    def _turn(self):
        self.angle = (self.angle + self.STEP) % 360
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        edge = self.LINE / 2 + 0.5
        ring = QRectF(self.rect()).adjusted(edge, edge, -edge, -edge)
        colors = theme_manager.colors
        painter.setPen(QPen(QColor(colors.border_strong), self.LINE))
        painter.drawEllipse(ring)
        lit = QPen(QColor(colors.accent), self.LINE)
        lit.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(lit)
        # Qt counts in sixteenths of a degree, counterclockwise
        painter.drawArc(ring, -self.angle * 16, -self.ARC * 16)
