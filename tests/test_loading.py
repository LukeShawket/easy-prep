"""The loading animation runs while a slow task does, and the window stays responsive."""

import time
from unittest import mock

import duckdb
from PyQt6.QtCore import QTimer

from services.table_importer import TableImporter
from tests.helpers import AppTestCase, qt_app
from views.theme import theme_manager

SLOW_SQL = "SELECT COUNT(*) FROM range(3000000) a, range(300) b WHERE (a.range + b.range) % 7 = 1"
LONGEST_FREEZE = 0.5  # seconds that the window may not react


class LoadingTest(AppTestCase):
    def setUp(self):
        super().setUp()
        self.bar = self.window.log_bar
        self.small_file = self.folder / "small.csv"
        self.small_file.write_text("a,b\n1,2\n")

    def slow_down(self, seconds: float = 0.6):
        """Make importing a file take a while."""
        real = TableImporter.create_table

        def slow(*args):
            time.sleep(seconds)
            return real(*args)

        patch = mock.patch.object(TableImporter, "create_table", side_effect=slow)
        patch.start()
        self.addCleanup(patch.stop)

    def assert_idle(self):
        self.assertFalse(self.bar.spinner.isVisible())
        self.assertFalse(self.bar.spinner.is_turning())
        self.assertTrue(self.bar.icon.isVisible())
        self.assertTrue(self.window.centralWidget().isEnabled())

    def watch_until_idle(self) -> tuple[set[int], float]:
        """The positions the animation went through, and the longest time without a reaction."""
        angles, beats = set(), [time.monotonic()]
        timer = QTimer()
        timer.timeout.connect(
            lambda: (beats.append(time.monotonic()), angles.add(self.bar.spinner.angle))
        )
        timer.start(10)
        self.wait_until(lambda: not self.bar.spinner.isVisible())
        timer.stop()
        return angles, max((b - a for a, b in zip(beats, beats[1:])), default=0)

    def test_slow_file_shows_the_animation(self):
        self.assert_idle()
        self.slow_down()
        self.controller.parse_file(str(self.small_file))
        self.assertTrue(self.bar.spinner.isVisible())
        self.assertFalse(self.window.centralWidget().isEnabled())
        self.assertIn("Loading small.csv", self.bar.message.full_text())
        angles, freeze = self.watch_until_idle()
        self.assertGreater(len(angles), 5)
        self.assertLess(freeze, LONGEST_FREEZE)
        self.assert_idle()
        self.assertEqual(self.window.dashboard_page.table_view.model.rowCount(), 1)

    def test_large_file_loads_without_freezing(self):
        path = self.folder / "large.csv"
        duckdb.connect().execute(
            "COPY (SELECT range AS id, hash(range) AS h, 'some text ' || range AS label "
            f"FROM range(5000000)) TO '{path.as_posix()}'"
        )
        self.controller.parse_file(str(path))
        angles, freeze = self.watch_until_idle()
        self.assertGreater(len(angles), 1)
        self.assertLess(freeze, LONGEST_FREEZE)
        self.assert_idle()
        self.assertEqual(
            self.window.dashboard_page.table_view.model.page.total_rows, 5_000_000
        )

    def test_failed_load_ends_the_animation(self):
        with (
            mock.patch.object(TableImporter, "create_table", side_effect=MemoryError("full")),
            mock.patch("views.message_dialog.MessageDialog.show_message") as message,
        ):
            self.open(self.small_file)
        message.assert_called_once()
        self.assert_idle()
        self.assertTrue(self.bar.btn_copy.isVisible())

    def test_slow_query_shows_the_animation_and_gives_the_focus_back(self):
        self.open(self.small_file)
        dashboard = self.window.dashboard_page
        self.controller.open_sql_editor()
        editor = dashboard.sql_editor.editor
        self.window.activateWindow()
        editor.setFocus()
        qt_app.processEvents()
        self.controller.run_sql_query(SLOW_SQL)
        self.assertTrue(self.bar.spinner.isVisible())
        self.assertFalse(editor.isEnabled())
        angles, freeze = self.watch_until_idle()
        self.assertGreater(len(angles), 3)
        self.assertLess(freeze, LONGEST_FREEZE)
        self.assert_idle()
        self.assertTrue(editor.hasFocus())
        self.assertEqual(dashboard.sql_page.table_view.model.rowCount(), 1)

    def test_failed_query_ends_the_animation(self):
        self.open(self.small_file)
        self.controller.run_sql_query("SELECT nope FROM small")
        self.wait_until(lambda: not self.bar.spinner.isVisible())
        self.assert_idle()
        self.assertTrue(self.bar.message.full_text().startswith("SQL error: "))

    def test_quick_query_does_not_lock_the_window(self):
        self.open(self.small_file)
        with mock.patch.object(self.window, "set_locked", wraps=self.window.set_locked) as lock:
            self.controller.run_sql_query("SELECT 1")
            self.wait_until(lambda: not self.bar.spinner.isVisible())
        self.assertNotIn(mock.call(True), lock.call_args_list)

    def test_closing_during_a_query_stops_it(self):
        self.open(self.small_file)
        folder = self.controller.work_space.db_path.parent
        self.controller.run_sql_query(SLOW_SQL.replace("(300)", "(300000)"))
        start = time.monotonic()
        self.window.close()
        qt_app.processEvents()
        self.assertLess(time.monotonic() - start, 5)
        self.assertFalse(folder.exists())

    def test_closing_during_a_load_leaves_no_files(self):
        self.slow_down()
        self.controller.parse_file(str(self.small_file))
        self.wait_until(lambda: self.controller._opening.db_path is not None)
        folder = self.controller._opening.db_path.parent
        self.window.close()
        qt_app.processEvents()
        self.assertFalse(folder.exists())

    def test_animation_follows_the_theme(self):
        self.window.log_bar.set_busy(True)
        images = []
        for theme in ("dark", "light"):
            theme_manager.apply(theme)
            images.append(self.bar.spinner.grab().toImage())
        self.assertNotEqual(*images)
