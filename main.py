import os
import sys

from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import QApplication

from app import RetlikWindow
from models.brand import APP_ICON, APP_ID, APP_NAME, APP_VERSION


def main():
    if sys.platform == "win32":  # else the taskbar shows the icon of Python
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
    qt_app = QApplication(sys.argv)
    qt_app.setApplicationName(APP_NAME)
    qt_app.setApplicationDisplayName(APP_NAME)
    qt_app.setApplicationVersion(APP_VERSION)
    qt_app.setWindowIcon(QIcon(str(APP_ICON)))
    window = RetlikWindow()
    window.open()
    code = qt_app.exec()
    if not window.worker.wait(0):
        os._exit(code)  # a plugin that doesn't end would keep the app running unseen
    sys.exit(code)


if __name__ == "__main__":
    main()
