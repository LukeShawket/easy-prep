from PyQt6.QtWidgets import QWidget, QHBoxLayout, QLabel, QPushButton, QFrame
from PyQt6.QtCore import Qt


class CustomTitleBar(QWidget):
    def __init__(self, parent_window):
        super().__init__(parent_window)
        self.win = parent_window
        self.setObjectName("HeaderBar")
        self.setFixedHeight(48)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 0, 8, 0)
        layout.setSpacing(4)

        # App title
        title = QLabel("Easy Prep")
        title.setObjectName("AppTitle")
        layout.addWidget(title)
        layout.addSpacing(12)

        # Primary / File actions (left side)
        self.btn_home = QPushButton("Home")
        self.btn_open = QPushButton("Open")
        self.btn_import = QPushButton("Import")
        self.btn_recent = QPushButton("Recent")

        # Workspace tools (middle-left)
        self.btn_undo = QPushButton("↶")
        self.btn_redo = QPushButton("↷")
        self.btn_undo.setToolTip("Undo")
        self.btn_redo.setToolTip("Redo")

        # Output / System actions (right side)
        self.btn_export = QPushButton("Export")
        self.btn_print = QPushButton("Print")
        self.btn_settings = QPushButton("Settings")

        for btn in (self.btn_home, self.btn_open, self.btn_import, self.btn_recent):
            layout.addWidget(btn)

        layout.addWidget(self._divider())

        for btn in (self.btn_undo, self.btn_redo):
            layout.addWidget(btn)

        layout.addStretch()

        for btn in (self.btn_export, self.btn_print, self.btn_settings):
            layout.addWidget(btn)

        layout.addSpacing(10)
        layout.addWidget(self._divider())
        layout.addSpacing(4)

        # Window controls
        self.btn_min = QPushButton("—")
        self.btn_max = QPushButton("□")
        self.btn_close = QPushButton("✕")

        for btn in (self.btn_min, self.btn_max):
            btn.setObjectName("WinControl")
            btn.setFixedSize(40, 32)
            layout.addWidget(btn)

        self.btn_close.setObjectName("WinClose")
        self.btn_close.setFixedSize(40, 32)
        layout.addWidget(self.btn_close)

        self.btn_min.clicked.connect(self.win.showMinimized)
        self.btn_max.clicked.connect(self.toggle_maximize)
        self.btn_close.clicked.connect(self.win.close)

        # Buttons that only make sense once a file/workspace is loaded
        self._workspace_buttons = (
            self.btn_home,
            self.btn_import,
            self.btn_undo,
            self.btn_redo,
            self.btn_export,
            self.btn_print,
        )
        self.set_workspace_mode(False)

    def _divider(self) -> QFrame:
        line = QFrame()
        line.setFrameShape(QFrame.Shape.VLine)
        line.setFixedHeight(20)
        line.setStyleSheet("color: #313244;")
        return line

    def set_workspace_mode(self, active: bool):
        for btn in self._workspace_buttons:
            btn.setVisible(active)

    def toggle_maximize(self):
        if self.win.isMaximized():
            self.win.showNormal()
            self.btn_max.setText("□")
        else:
            self.win.showMaximized()
            self.btn_max.setText("❐")

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            handle = self.win.windowHandle()
            if handle is not None:
                handle.startSystemMove()
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.toggle_maximize()
        super().mouseDoubleClickEvent(event)