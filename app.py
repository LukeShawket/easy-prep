from controllers.app_controller import AppController
from models.app_memory import AppMemory
from models.log import LogModel
from models.usage import UsageLog
from models.workspace_list import WorkSpaceList
from services.data_worker import DataWorker
from views.main_window import MainWindow
from views.theme import theme_manager


class EasyPrepWindow(MainWindow):
    """The app: its window, put together with everything behind it."""

    def __init__(self):
        self.worker = DataWorker()
        self.databases = WorkSpaceList()
        self.memory = AppMemory()
        self.logs = LogModel()

        self.databases.page_rows = self.memory.settings.page_rows
        theme_manager.editor_font_size = self.memory.settings.editor_font_size
        theme_manager.apply(self.memory.get_theme())
        super().__init__()

        # Hand UI orchestration off to the controller
        self.controller = AppController(
            self, self.databases, self.worker, self.memory, self.logs, UsageLog()
        )

    def open(self):
        """Show the window the way the user wants it to start."""
        if self.memory.settings.start_window == "maximized":
            free, frame = self.screen().availableGeometry(), self.geometry()
            frame.moveCenter(free.center())  # where restoring it puts the window
            self.move(max(frame.x(), free.x()), max(frame.y(), free.y()))
            self.showMaximized()
        else:
            self.show()

    def closeEvent(self, event):
        self.controller.close()
        super().closeEvent(event)
