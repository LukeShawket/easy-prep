"""Starts the real app without a window on screen, and without the user's own settings."""

import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication  # noqa: E402

qt_app = QApplication.instance() or QApplication([])


class AppTestCase(unittest.TestCase):
    TIMEOUT = 60  # seconds, before a task that never ends fails the test

    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

        # The app keeps its memory in the home folder
        for name in ("HOME", "USERPROFILE"):
            old = os.environ.get(name)
            self.addCleanup(self._restore, name, old)
            os.environ[name] = str(self.folder / "home")

        from app import EasyPrepWindow

        # The window that asks what to import: everything, unless a test says otherwise
        patch = mock.patch("views.import_dialog.ImportDialog.exec", return_value=True)
        self.import_dialog = patch.start()
        self.addCleanup(patch.stop)

        self.window = EasyPrepWindow()
        self.window.show()
        self.addCleanup(self.window.close)
        self.controller = self.window.controller

    @staticmethod
    def _restore(name: str, value: str | None):
        if value is None:
            os.environ.pop(name, None)
        else:
            os.environ[name] = value

    def wait_until(self, condition):
        """Let the window work until something is true."""
        end = time.monotonic() + self.TIMEOUT
        while not condition():
            if time.monotonic() > end:
                self.fail("Timed out")
            qt_app.processEvents()
            time.sleep(0.002)

    def open(self, path: Path):
        self.controller.parse_file(str(path))
        self.wait_until(lambda: not self.window.log_bar.spinner.isVisible())
        qt_app.processEvents()
