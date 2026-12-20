from PyQt6.QtWidgets import (
    QMainWindow,
    QWidget,
    QVBoxLayout,
    QLabel,
    QStackedWidget,
    QStatusBar,
    QProgressBar,
)
from PyQt6.QtCore import Qt

from services.data_worker import DataWorker
from models.workspace import WorkSpace
from controllers.app_controller import AppController
from views.theme import DARK_THEME
from views.title_bar import CustomTitleBar
from views.home_view import HomeView
from views.dashboard_view import DashboardView


class EasyPrepWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Easy Prep")
        self.resize(1280, 820)
        self.setStyleSheet(DARK_THEME)
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint)

        # Core backend objects
        self.worker = DataWorker()
        self.work_space = WorkSpace()

        self._build_ui()

        # Hand UI orchestration off to the controller
        self.controller = AppController(self, self.work_space, self.worker)

    def _build_ui(self):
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
        self.status_label = QLabel("Ready")
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.hide()

        self.status_bar.addWidget(self.status_label, 1)
        self.status_bar.addPermanentWidget(self.progress)

    def update_status(self, text: str = "", animate: bool = False):
        if text:
            self.status_label.setText(text)
        self.progress.setVisible(animate)

    def closeEvent(self, event):
        self.work_space.cleanup()
        super().closeEvent(event)