"""Small charts that follow the theme. They draw one series, in the accent color."""

from PyQt6.QtCore import QEvent, QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QSizePolicy, QToolTip, QWidget

from views.theme import theme_manager

ROUNDING = 4


def _nice_top(value: int) -> int:
    """The end of an axis: the next round number that halves into whole ones."""
    step = 1
    while True:
        for factor in (2, 4, 6, 8, 10):
            if factor * step >= value:
                return factor * step
        step *= 10


class _Chart(QWidget):
    """Draws itself again when the theme changes, and has a tooltip for each mark."""

    def __init__(self, name: str):
        super().__init__()
        self.setAccessibleName(name)
        self.setMouseTracking(True)
        self._hovered = -1
        theme_manager.changed.connect(self.update)

    def _mark_at(self, position: QPointF) -> int:
        """Index of the mark at a position, or -1."""
        raise NotImplementedError

    def _mark_tip(self, index: int) -> str:
        raise NotImplementedError

    def _describe(self, tips: list[str]):
        self.setAccessibleDescription("; ".join(tips))
        self._hovered = -1
        self.update()

    def _draw_bar(self, painter: QPainter, index: int, bar: QRectF, base: QRectF):
        """A bar with rounded corners, except in `base`: the part where it starts."""
        colors = theme_manager.colors
        path = QPainterPath()
        path.setFillRule(Qt.FillRule.WindingFill)  # else the overlap would be a hole
        path.addRoundedRect(bar, ROUNDING, ROUNDING)
        path.addRect(base)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(colors.accent_soft if index == self._hovered else colors.accent))
        painter.drawPath(path)

    def event(self, event):
        if event.type() == QEvent.Type.ToolTip:
            index = self._mark_at(QPointF(event.pos()))
            if index >= 0:
                QToolTip.showText(event.globalPos(), self._mark_tip(index), self)
            else:
                QToolTip.hideText()
            return True
        return super().event(event)

    def mouseMoveEvent(self, event):
        super().mouseMoveEvent(event)
        self._hover(self._mark_at(event.position()))

    def leaveEvent(self, event):
        super().leaveEvent(event)
        self._hover(-1)

    def _hover(self, index: int):
        if index != self._hovered:
            self._hovered = index
            self.update()


class BarList(_Chart):
    """Horizontal bars to compare a few named amounts."""

    ROW = 32  # a line of text with its bar below
    BAR = 8

    def __init__(self, name: str):
        super().__init__(name)
        self._rows: list[tuple[str, float, str]] = []

    def set_rows(self, rows: list[tuple[str, float, str]]):
        """Each row is a name, an amount, and the amount as text."""
        self._rows = rows
        self.setFixedHeight(self.ROW * max(1, len(rows)))
        self._describe([self._mark_tip(i) for i in range(len(rows))])

    def _mark_at(self, position: QPointF) -> int:
        index = int(position.y() // self.ROW)
        return index if 0 <= index < len(self._rows) else -1

    def _mark_tip(self, index: int) -> str:
        name, _, text = self._rows[index]
        return f"{name}: {text}"

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        colors, metrics = theme_manager.colors, painter.fontMetrics()
        largest = max((amount for _, amount, _ in self._rows), default=0)
        for index, (name, amount, text) in enumerate(self._rows):
            top = index * self.ROW
            line = QRectF(0, top, self.width(), self.ROW - self.BAR - 6)
            value_width = metrics.horizontalAdvance(text) + 10
            painter.setPen(QColor(colors.text))
            painter.drawText(
                line,
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                metrics.elidedText(
                    name, Qt.TextElideMode.ElideRight, int(line.width() - value_width)
                ),
            )
            painter.setPen(QColor(colors.muted))
            painter.drawText(
                line, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, text
            )
            if largest > 0:
                width = max(3.0, self.width() * amount / largest)
                bar = QRectF(0, line.bottom(), width, self.BAR)
                base = bar.adjusted(0, 0, -min(ROUNDING, width / 2), 0)
                self._draw_bar(painter, index, bar, base)


class ColumnChart(_Chart):
    """Vertical bars for a count per day."""

    LABELS = 18  # height of the line below the columns
    MAX_WIDTH = 24
    GAP = 3

    def __init__(self, name: str):
        super().__init__(name)
        self._columns: list[tuple[str, int, str]] = []
        self.setMinimumHeight(96)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set_columns(self, columns: list[tuple[str, int, str]]):
        """Each column is its label, which is shown for the first and last, a count and a tip."""
        self._columns = columns
        self._describe([tip for _, _, tip in columns])

    def _plot(self) -> QRectF:
        """Where the columns go, right of the numbers of the axis."""
        left = self.fontMetrics().horizontalAdvance(f"{self._top():,}") + 8
        return QRectF(left, 8, self.width() - left, self.height() - self.LABELS - 10)

    def _top(self) -> int:
        return _nice_top(max((count for _, count, _ in self._columns), default=0))

    def _mark_at(self, position: QPointF) -> int:
        plot = self._plot()
        if not self._columns or not plot.left() <= position.x() < plot.right():
            return -1
        return int((position.x() - plot.left()) * len(self._columns) / plot.width())

    def _mark_tip(self, index: int) -> str:
        return self._columns[index][2]

    def paintEvent(self, event):
        if not self._columns:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        colors, plot, top = theme_manager.colors, self._plot(), self._top()

        for value in (0, top // 2, top):
            y = round(plot.bottom() - plot.height() * value / top) + 0.5
            painter.setPen(QPen(QColor(colors.border), 1))
            painter.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))
            painter.setPen(QColor(colors.muted))
            painter.drawText(
                QRectF(0, y - 10, plot.left() - 8, 20),
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                f"{value:,}",
            )

        slot = plot.width() / len(self._columns)
        width = min(self.MAX_WIDTH, slot - self.GAP)
        for index, (_, count, _) in enumerate(self._columns):
            if not count:
                continue
            height = max(3.0, plot.height() * count / top)
            left = plot.left() + index * slot + (slot - width) / 2
            bar = QRectF(left, plot.bottom() - height, width, height)
            base = bar.adjusted(0, min(ROUNDING, height / 2), 0, 0)
            self._draw_bar(painter, index, bar, base)

        painter.setPen(QColor(colors.muted))
        line = QRectF(plot.left(), plot.bottom() + 4, plot.width(), self.LABELS)
        painter.drawText(line, Qt.AlignmentFlag.AlignLeft, self._columns[0][0])
        painter.drawText(line, Qt.AlignmentFlag.AlignRight, self._columns[-1][0])
