from datetime import date

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QScrollArea, QVBoxLayout, QWidget

from models.usage import EXPORT, IMPORT, SQL, TOOL, UsageSummary
from services.when import duration_text
from views.charts import BarList, ColumnChart
from views.elided_label import ElidedLabel
from views.icons import IconLabel


class _Tile(QWidget):
    """A number with what it counts below it, and how many failed."""

    def __init__(self, label: str):
        super().__init__()
        self.setObjectName("FormContainer")
        self.value = QLabel("0")
        self.value.setObjectName("TileValue")
        caption = QLabel(label)
        caption.setObjectName("MutedText")
        self.failed = QLabel()
        self.failed.setObjectName("MutedText")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        for widget in (self.value, caption, self.failed):
            layout.addWidget(widget)

    def set_counts(self, done: int, failed: int):
        self.value.setText(f"{done:,}")
        self.failed.setText(f"{failed:,} failed" if failed else "")


class UsageReport(QWidget):
    """Charts of how the app was used lately, or a hint while there is nothing to show."""

    MAX_AREAS = 4
    TILES = {
        SQL: "SQL queries",
        TOOL: "Tools run",
        IMPORT: "Files imported",
        EXPORT: "Tables exported",
    }

    def __init__(self):
        super().__init__()
        self.setObjectName("FormContainer")
        body = QVBoxLayout(self)
        body.setContentsMargins(10, 0, 0, 6)
        self.placeholder = self._build_placeholder()
        self.report = self._build_report()
        self.report.hide()
        body.addWidget(self.placeholder, 1)
        body.addWidget(self.report, 1)

    def _build_placeholder(self) -> QWidget:
        placeholder = QWidget()
        placeholder.setObjectName("FormContainer")
        icon = IconLabel("sigma", size=28)
        icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        text = QLabel(
            "Import a file, run a query or use a tool, and your usage will be charted here.\n"
            "It is recorded on this computer only."
        )
        text.setObjectName("MutedText")
        text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        text.setWordWrap(True)
        layout = QVBoxLayout(placeholder)
        layout.setSpacing(8)
        layout.addStretch()
        layout.addWidget(icon)
        layout.addWidget(text)
        layout.addStretch()
        return placeholder

    def _build_report(self) -> QScrollArea:
        page = QWidget()
        page.setObjectName("FormContainer")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 10, 0)
        layout.setSpacing(10)

        tiles = QHBoxLayout()
        self.tiles = {kind: _Tile(label) for kind, label in self.TILES.items()}
        for tile in self.tiles.values():
            tiles.addWidget(tile, 1)
        layout.addLayout(tiles)

        self.area_chart = BarList("Time spent")
        self.day_chart = ColumnChart("Runs per day")
        charts = QHBoxLayout()
        charts.setSpacing(24)
        charts.addLayout(self._titled("Time spent", self.area_chart, is_tall=False), 1)
        charts.addLayout(self._titled("Runs per day", self.day_chart, is_tall=True), 1)
        layout.addLayout(charts, 1)

        self.notes = ElidedLabel()
        self.notes.setObjectName("MutedText")
        layout.addWidget(self.notes)

        scroll = QScrollArea()
        scroll.setObjectName("FormScroll")
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(page)
        return scroll

    @staticmethod
    def _titled(title: str, chart: QWidget, is_tall: bool) -> QVBoxLayout:
        """A chart below its title. A tall one takes all the height there is."""
        label = QLabel(title)
        label.setObjectName("ItemTitle")
        column = QVBoxLayout()
        column.setSpacing(4)
        column.addWidget(label)
        column.addWidget(chart, 1 if is_tall else 0)
        if not is_tall:
            column.addStretch()
        return column

    # --- Public API ---

    def show_summary(self, summary: UsageSummary):
        self.placeholder.setVisible(not summary.has_enough)
        self.report.setVisible(summary.has_enough)
        if not summary.has_enough:
            return
        for kind, tile in self.tiles.items():
            tile.set_counts(summary.done.get(kind, 0), summary.failed.get(kind, 0))
        self.area_chart.set_rows(
            [
                (name, seconds, duration_text(seconds))
                for name, seconds in summary.area_seconds[: self.MAX_AREAS]
            ]
        )
        self.day_chart.set_columns(
            [
                (self._day_label(day), count, f"{day:%b} {day.day}: {count:,} runs")
                for day, count in summary.runs_per_day
            ]
        )
        self.notes.set_full_text(" • ".join(self._notes(summary)))

    @staticmethod
    def _day_label(day: date) -> str:
        return "Today" if day == date.today() else f"{day:%b} {day.day}"

    @staticmethod
    def _notes(summary: UsageSummary) -> list[str]:
        notes = [f"Last {summary.days} days"]
        if summary.success_rate is not None:
            notes.append(f"{summary.success_rate:.0%} succeeded")
        if summary.average_session >= 1:
            notes.append(f"Average session {duration_text(summary.average_session)}")
        if summary.top_table:
            notes.append(f"Top table: {summary.top_table}")
        if summary.top_format:
            notes.append(f"Top format: {summary.top_format.upper()}")
        return notes
