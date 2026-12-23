from PyQt6.QtCore import QTimer, pyqtSignal
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QWidget

from models.log import ERROR, INFO, WARNING, LogEntry
from views.elided_label import ElidedLabel
from views.icons import IconButton, IconLabel
from views.spinner import Spinner


class LogBar(QWidget):
    """Shows the last log entry at the bottom of the window. Errors can be copied."""

    copy_requested = pyqtSignal()
    cancel_requested = pyqtSignal()

    ICONS = {
        INFO: ("info", "muted"),
        WARNING: ("triangle-alert", "warning"),
        ERROR: ("circle-x", "error"),
    }
    COPY_TIP = "Copy this error with its details"
    COPIED_MS = 1500  # how long the button confirms it

    def __init__(self):
        super().__init__()
        self.setObjectName("LogBar")
        self.setFixedHeight(28)  # the same with and without the copy button
        self.icon = IconLabel("info")
        self.message = ElidedLabel()
        self.message.setObjectName("LogMessage")
        self.time = QLabel()
        self.time.setObjectName("MutedText")

        self.spinner = Spinner()  # takes the icon's place during slow tasks
        self.spinner.hide()

        self.btn_copy = IconButton("copy", self.COPY_TIP)
        self.btn_copy.setObjectName("BarButton")
        self.btn_copy.setFixedSize(28, 22)
        self.btn_copy.clicked.connect(lambda: self.copy_requested.emit())
        self.btn_copy.hide()

        self.btn_cancel = IconButton("x", "Stop what is running", "Cancel")
        self.btn_cancel.setObjectName("BarButton")
        self.btn_cancel.setFixedHeight(22)
        self.btn_cancel.clicked.connect(lambda: self.cancel_requested.emit())
        self.btn_cancel.hide()

        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 2, 4, 2)
        layout.setSpacing(8)
        layout.addWidget(self.spinner)
        layout.addWidget(self.icon)
        layout.addWidget(self.message, 1)
        layout.addWidget(self.time)
        layout.addWidget(self.btn_copy)
        layout.addWidget(self.btn_cancel)

        self._copied_timer = QTimer(self)
        self._copied_timer.setSingleShot(True)
        self._copied_timer.setInterval(self.COPIED_MS)
        self._copied_timer.timeout.connect(self._reset_copy_button)

    def show_entry(self, entry: LogEntry):
        self.icon.set_icon(*self.ICONS[entry.level])
        self.message.setProperty("level", entry.level)
        self.message.style().unpolish(self.message)
        self.message.style().polish(self.message)
        self.message.set_full_text(entry.message)
        self.time.setText(f"{entry.time:%H:%M:%S}")
        self._reset_copy_button()
        self.btn_copy.setVisible(entry.is_error)

    def set_busy(self, is_busy: bool):
        self.icon.setVisible(not is_busy)
        self.spinner.setVisible(is_busy)

    def show_cancel(self, is_shown: bool):
        self.btn_cancel.setVisible(is_shown)

    def confirm_copy(self):
        self.btn_copy.set_icon("check", "Copied")
        self._copied_timer.start()

    def _reset_copy_button(self):
        self._copied_timer.stop()
        self.btn_copy.set_icon("copy", self.COPY_TIP)
