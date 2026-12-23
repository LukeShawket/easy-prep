from PyQt6.QtWidgets import QWidget, QFrame, QHBoxLayout, QLabel, QMenu, QPushButton
from PyQt6.QtCore import QSize, Qt
from PyQt6.QtGui import QAction, QIcon

from models.brand import APP_ICON, APP_NAME
from views.icons import IconButton


class WindowTitleBar(QWidget):
    """Replaces the native title bar: shows a title, drags and closes the window."""

    HEIGHT = 40

    def __init__(self, parent_window, title: str):
        super().__init__(parent_window)
        self.win = parent_window
        self.setObjectName("HeaderBar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setFixedHeight(self.HEIGHT)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 0, 8, 0)
        layout.setSpacing(4)

        layout.addWidget(self._make_title(title))

        self._add_controls(layout)

        self.btn_close = IconButton("x", "Close")
        self.btn_close.setObjectName("WinClose")
        self.btn_close.setFixedSize(40, 32)
        self.btn_close.setAutoDefault(False)
        self.btn_close.clicked.connect(self.win.close)
        layout.addWidget(self.btn_close)

    def _make_title(self, title: str) -> QLabel:
        label = QLabel(title)
        label.setObjectName("WindowTitle")
        return label

    def _add_controls(self, layout: QHBoxLayout):
        """Fill the space between the title and the close button."""
        layout.addStretch()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            handle = self.win.windowHandle()
            if handle is not None:
                handle.startSystemMove()
        super().mousePressEvent(event)


class CustomTitleBar(WindowTitleBar):
    """Main window title bar: the app's icon, and its main actions."""

    HEIGHT = 48
    ICON_SIZE = 28

    def __init__(self, parent_window):
        super().__init__(parent_window, APP_NAME)

    def _make_title(self, title: str) -> QLabel:
        label = QLabel()
        label.setObjectName("AppIcon")
        label.setPixmap(QIcon(str(APP_ICON)).pixmap(QSize(self.ICON_SIZE, self.ICON_SIZE), 3.0))
        label.setFixedSize(self.ICON_SIZE, self.ICON_SIZE)
        label.setScaledContents(True)
        label.setToolTip(title)
        label.setAccessibleName(title)
        return label

    def _add_controls(self, layout: QHBoxLayout):
        layout.addSpacing(12)

        # Everything the app does with files is on the left
        self.btn_home = IconButton("house", "Home")
        self.btn_back = IconButton("table-2", "Back to your data")
        self.btn_open = IconButton("folder-open", "Open a file, folder or database")
        (
            self.act_open_file,
            self.act_open_folder,
            self.act_new_temp,
            self.act_new_database,
        ) = self._add_menu(
            self.btn_open,
            "File or Database...",
            "Folder...",
            "New Empty Temp DB",
            "New Saved DB...",
        )
        self.btn_open.menu().insertSeparator(self.act_new_temp)
        self.btn_import = IconButton("import", "Import files or a folder into the current database")
        self.act_import_files, self.act_import_folder = self._add_menu(
            self.btn_import, "Files...", "Folder..."
        )
        self.btn_connect_db = IconButton(
            "plug", "Connect DB: use tables of PostgreSQL, MySQL, SQL Server and other servers"
        )
        self.btn_recent = IconButton("history", "Open the last file or database again")
        self.btn_export = IconButton("file-output", "Export data or logs")
        self.act_export_data, self.act_export_logs = self._add_menu(
            self.btn_export, "Data...", "Logs and Errors..."
        )
        self.btn_quick_export = IconButton("file-down", "")
        self.show_quick_export("visible")
        self.btn_print = IconButton("printer", "Print the table, result or SQL query on screen")
        self.btn_add_plugins = IconButton(
            "blocks", "Add plugins, or hide and remove the ones you have"
        )
        self.btn_settings = IconButton("settings", "Settings")

        actions = (
            self.btn_home,
            self.btn_back,
            self.btn_open,
            self.btn_import,
            self.btn_connect_db,
            self.btn_recent,
            self.btn_export,
            self.btn_quick_export,
            self.btn_print,
            self.btn_add_plugins,
        )
        for btn in (*actions, self.btn_settings):
            btn.setObjectName("BarButton")
            btn.setFixedSize(36, 32)
        for btn in actions:
            layout.addWidget(btn)
        layout.addStretch()
        layout.addWidget(self.btn_settings)

        layout.addSpacing(10)
        layout.addWidget(self._divider())
        layout.addSpacing(4)

        # Window controls
        self.btn_min = IconButton("minus", "Minimize")
        self.btn_max = IconButton("square", "Maximize")

        for btn in (self.btn_min, self.btn_max):
            btn.setObjectName("WinControl")
            btn.setFixedSize(40, 32)
            layout.addWidget(btn)

        self.btn_min.clicked.connect(self.win.showMinimized)
        self.btn_max.clicked.connect(self.toggle_maximize)

        # Buttons that only make sense once a file/workspace is loaded
        self._workspace_buttons = (
            self.btn_home,
            self.btn_import,
            self.btn_quick_export,
            self.btn_print,
        )
        self.set_workspace_mode(False)

    @staticmethod
    def _add_menu(button: QPushButton, *labels: str) -> list[QAction]:
        menu = QMenu(button)
        button.setMenu(menu)
        return [menu.addAction(label) for label in labels]

    def _divider(self) -> QFrame:
        line = QFrame()
        line.setObjectName("Divider")
        line.setFixedSize(1, 20)
        return line

    def set_workspace_mode(self, active: bool, can_go_back: bool = False):
        """Show the buttons for the workspace, or else for Home."""
        self.btn_back.setVisible(can_go_back and not active)
        for btn in self._workspace_buttons:
            btn.setVisible(active)
        self.act_export_data.setEnabled(active)  # logs can be exported from Home too

    def show_quick_export(self, rows: str):
        """Say what the quick export would write: "visible" or "all" rows."""
        self.btn_quick_export.set_icon(
            "file-down", f"Quick export: save the {rows} rows of this table as CSV in Downloads"
        )

    def hide_recent(self):
        """Take the Recent button away, once a file or database is open."""
        self.btn_recent.hide()

    def toggle_maximize(self):
        if self.win.isMaximized():
            self.win.showNormal()
        else:
            self.win.showMaximized()

    def show_maximized_state(self, is_maximized: bool):
        """Make the button match the window, however that was maximized or restored."""
        if is_maximized:
            self.btn_max.set_icon("copy", "Restore")
        else:
            self.btn_max.set_icon("square", "Maximize")

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.toggle_maximize()
        super().mouseDoubleClickEvent(event)
