from PyQt6 import sip
from PyQt6.QtWidgets import (
    QApplication,
    QMainWindow,
    QWidget,
    QVBoxLayout,
    QStackedWidget,
    QSizeGrip,
    QStatusBar,
)
from PyQt6.QtCore import QEvent, Qt, pyqtSignal
from PyQt6.QtGui import QIcon

from models.brand import APP_ICON, APP_NAME
from views.dashboard_view import DashboardView
from views.home_view import HomeView
from views.log_bar import LogBar
from views.title_bar import CustomTitleBar


class MainWindow(QMainWindow):
    """The frameless main window: title bar, Home, dashboard and message bar."""

    paths_dropped = pyqtSignal(list)  # files and folders dragged in from outside

    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(QIcon(str(APP_ICON)))
        self.resize(1280, 820)
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint)
        self.setAcceptDrops(True)

        self._build_ui()

    def _build_ui(self):
        self._focused = None  # what had the focus before the window was locked
        central = QWidget()
        self.setCentralWidget(central)
        root_layout = QVBoxLayout(central)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        self.title_bar = CustomTitleBar(self)
        root_layout.addWidget(self.title_bar)

        self.stack = QStackedWidget()
        root_layout.addWidget(self.stack, 1)

        self.home_page = HomeView()
        self.dashboard_page = DashboardView()

        self.stack.addWidget(self.home_page)
        self.stack.addWidget(self.dashboard_page)

        self.status_bar = QStatusBar()
        self.setStatusBar(self.status_bar)
        self.log_bar = LogBar()
        self.status_bar.addWidget(self.log_bar, 1)
        # The status bar's corner resizes the window. This one does while the bar is hidden.
        self.corner_grip = QSizeGrip(self)
        self.corner_grip.hide()

    def set_locked(self, is_locked: bool):
        """Block the whole window during a slow task. Unlocking gives the focus back."""
        if is_locked:
            self._focused = QApplication.focusWidget()
        self.centralWidget().setEnabled(not is_locked)
        if not is_locked:
            if self._focused is not None and not sip.isdeleted(self._focused):
                self._focused.setFocus()
            self._focused = None

    def show_log_bar(self, is_shown: bool):
        self.status_bar.setVisible(is_shown)
        self.corner_grip.setVisible(not is_shown)
        self._place_corner_grip()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.Type.WindowStateChange:
            self.title_bar.show_maximized_state(self.isMaximized())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._place_corner_grip()

    def _place_corner_grip(self):
        size = self.corner_grip.sizeHint()
        self.corner_grip.setGeometry(
            self.width() - size.width(), self.height() - size.height(), size.width(), size.height()
        )
        self.corner_grip.raise_()

    # --- Drag and drop ---

    def dragEnterEvent(self, event):
        if self._local_paths(event):
            event.acceptProposedAction()
            self.home_page.set_dragging(True)

    def dragLeaveEvent(self, event):
        self.home_page.set_dragging(False)

    def dropEvent(self, event):
        self.home_page.set_dragging(False)
        event.acceptProposedAction()
        self.paths_dropped.emit(self._local_paths(event))

    @staticmethod
    def _local_paths(event) -> list[str]:
        return [url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()]
