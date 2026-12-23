"""How the window opens when the app starts."""

from models.app_memory import AppMemory
from models.settings import AppSettings
from tests.helpers import AppTestCase, qt_app
from views.settings_window import SettingsWindow


class StartupTest(AppTestCase):
    def restart(self):
        from app import EasyPrepWindow

        window = EasyPrepWindow()
        self.addCleanup(window.close)
        window.open()
        qt_app.processEvents()
        return window

    def test_it_is_windowed_unless_chosen(self):
        self.assertFalse(self.restart().isMaximized())

    def test_maximized_is_remembered_and_can_be_restored(self):
        dialog = SettingsWindow(("dark",), "dark", self.window.memory.settings, self.window)
        dialog.settings_changed.connect(self.controller.change_settings)
        dialog.start_window.setCurrentIndex(dialog.start_window.findData("maximized"))
        self.assertEqual(AppMemory().settings.start_window, "maximized")
        self.assertFalse(self.window.isMaximized())  # it is about the next start

        window = self.restart()
        self.assertTrue(window.isMaximized())
        button = window.title_bar.btn_max
        self.assertEqual(button.toolTip(), "Restore")
        button.click()
        qt_app.processEvents()
        self.assertFalse(window.isMaximized())
        self.assertEqual((button.toolTip(), window.width()), ("Maximize", 1280))

    def test_an_unknown_value_is_ignored(self):
        settings = AppSettings.from_saved({"start_window": "sideways", "page_rows": 50})
        self.assertEqual((settings.start_window, settings.page_rows), ("windowed", 50))
