import os
import sys
from PyQt6.QtWidgets import QApplication
from app import EasyPrepWindow


def main():
    qt_app = QApplication(sys.argv)
    window = EasyPrepWindow()
    window.open()
    code = qt_app.exec()
    if not window.worker.wait(0):
        os._exit(code)  # a plugin that doesn't end would keep the app running unseen
    sys.exit(code)


if __name__ == "__main__":
    main()