from collections.abc import Callable
from pathlib import Path

from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QApplication, QFileDialog

from models.log import ERROR, INFO, WARNING, LogModel
from models.settings import AppSettings
from services.log_exporter import LogExporter
from views.log_bar import LogBar


class LogController:
    """Records what happens, and shows the last of it in the bar at the bottom."""

    BUSY_DELAY_MS = 300  # quick tasks don't make a hidden bar flash

    def __init__(
        self,
        window,
        model: LogModel,
        settings: AppSettings,
        check_target: Callable[[str], None],
    ):
        """check_target raises ValueError for a file that must not be written to."""
        self._check_target = check_target
        self.win = window
        self.model = model
        self.bar: LogBar = window.log_bar
        self._settings = settings
        self._cancel: Callable[[], None] | None = None  # stops the running task
        self._is_slow = False  # a task has been running for a while
        self._busy_timer = QTimer(self.bar)
        self._busy_timer.setSingleShot(True)
        self._busy_timer.setInterval(self.BUSY_DELAY_MS)
        self._busy_timer.timeout.connect(lambda: self._set_slow(True))
        self.bar.copy_requested.connect(self.copy_last)
        self.bar.cancel_requested.connect(self._on_cancel)
        window.title_bar.act_export_logs.triggered.connect(self.open_export_dialog)
        self.info("Ready")

    def info(self, message: str):
        self._add(INFO, message)

    def warning(self, message: str):
        """Something the user has to do first, or that had no effect."""
        self._add(WARNING, message)

    def error(self, message: str, error: BaseException | None = None):
        self._add(ERROR, message, error)

    def _add(self, level: str, message: str, error: BaseException | None = None):
        self.bar.show_entry(self.model.add(level, message, error))
        self._update_visibility()

    # --- Showing and hiding the bar ---

    def apply_settings(self, settings: AppSettings):
        self._settings = settings
        self._update_visibility()

    def _update_visibility(self):
        shows_error = self.model.last.is_error and self._settings.log_bar_on_error
        self.win.show_log_bar(self._settings.show_log_bar or shows_error or self._is_slow)

    def _set_slow(self, is_slow: bool):
        self._is_slow = is_slow
        self.bar.show_cancel(is_slow and self._cancel is not None)
        self._update_visibility()

    # --- Slow tasks ---

    def start_task(self, message: str, cancel: Callable[[], None] | None = None):
        """Show that a task is running. If it can be stopped, `cancel` does that."""
        self._cancel = cancel
        self.info(message)
        self.bar.set_busy(True)
        self._busy_timer.start()

    def end_task(self):
        self.bar.set_busy(False)
        self._busy_timer.stop()
        self._cancel = None
        self._set_slow(False)

    def _on_cancel(self):
        if self._cancel is not None:
            self.info("Cancelling...")
            self._cancel()

    # --- Copy and export ---

    def copy_last(self):
        QApplication.clipboard().setText(self.model.last.as_text())
        self.bar.confirm_copy()

    def open_export_dialog(self):
        path, _ = QFileDialog.getSaveFileName(
            self.win,
            "Export Logs and Errors",
            str(Path.home() / "Downloads" / "easy_prep_log.txt"),
            "Text File (*.txt);;JSON File (*.json)",
        )
        if not path:
            return
        try:
            self._check_target(path)
            LogExporter.export(self.model.entries, path)
        except (OSError, ValueError) as e:
            self.error(f"Could not export the logs: {e}", e)
        else:
            self.info(f"Exported the logs to {Path(path).name}")
