from collections.abc import Callable
from time import monotonic

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import QApplication

from models.usage import UsageLog


class UsageController:
    """Measures the time spent in each part of the app, and fills the report on Home.

    Time counts only while the app is the one in front.
    """

    SAVE_MS = 60_000
    LONGEST_STEP = 2 * SAVE_MS / 1000  # more means that the computer was asleep
    SQL_AREA = "SQL Editor"
    DATA_AREA = "Data View"
    SCHEMA_AREA = "Schema"

    def __init__(self, window, usage: UsageLog, get_tool_name: Callable[[], str | None]):
        self.win = window
        self.usage = usage
        self._get_tool_name = get_tool_name
        self._since = monotonic()
        self._area = self._current_area()
        self._is_in_front = self._app_is_in_front()
        usage.add_session()

        window.stack.currentChanged.connect(self.note_area)
        window.dashboard_page.center_stack.currentChanged.connect(self.note_area)
        QApplication.instance().applicationStateChanged.connect(self.note_area)
        self._timer = QTimer(window)
        self._timer.setInterval(self.SAVE_MS)
        self._timer.timeout.connect(self.save)
        self._timer.start()

    # --- Time ---

    def note_area(self, *_):
        """Book the time since the last call, and see which part of the app is open now."""
        now = monotonic()
        if self._is_in_front:
            self.usage.add_time(self._area, min(now - self._since, self.LONGEST_STEP))
        self._since = now
        self._area = self._current_area()
        self._is_in_front = self._app_is_in_front()

    def _current_area(self) -> str | None:
        dash = self.win.dashboard_page
        if self.win.stack.currentWidget() is not dash:
            return None
        if dash.is_sql_view():
            return self.SQL_AREA
        if dash.is_schema_view():
            return self.SCHEMA_AREA
        return self._get_tool_name() if dash.is_tool_view() else self.DATA_AREA

    @staticmethod
    def _app_is_in_front() -> bool:
        return QApplication.applicationState() == Qt.ApplicationState.ApplicationActive

    # --- Report and saving ---

    def show_report(self):
        self.note_area()
        self.win.home_page.usage_report.show_summary(self.usage.summary())

    def save(self):
        self.note_area()
        self.usage.save()

    def close(self):
        self._timer.stop()
        QApplication.instance().applicationStateChanged.disconnect(self.note_area)
        self.save()
