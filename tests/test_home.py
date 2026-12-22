"""The Home page, and starting an empty database from the title bar."""

import json
from datetime import datetime

from PyQt6.QtCore import QEvent, QPointF
from PyQt6.QtGui import QEnterEvent

from models.app_memory import AppMemory
from services.when import when_text
from tests.helpers import AppTestCase
from views.row_button import RowButton


class HomeTest(AppTestCase):
    def rows(self) -> list[RowButton]:
        layout = self.window.home_page._recent_rows
        return [layout.itemAt(i).widget() for i in range(layout.count())]

    def open_file(self):
        path = self.folder / "a.csv"
        path.write_text("a\n1\n")
        self.open(path)
        self.controller.go_home()
        return path

    def test_recent_rows_say_when_they_were_opened(self):
        path = self.open_file()
        self.assertTrue(self.rows()[0].trailing_label.text().startswith("Today "))
        self.assertIsNotNone(AppMemory().last_opened(str(path)))

    def test_lists_saved_by_an_older_version_still_work(self):
        path = self.folder / "memory.json"
        path.write_text(json.dumps({"recent_files": ["/x/a.csv"]}))
        memory = AppMemory(path)
        self.assertEqual((memory.recent_files, memory.last_opened("/x/a.csv")), (["/x/a.csv"], None))

    def test_when_text(self):
        now = datetime(2026, 1, 2, 9, 0)
        for time, text in (
            (datetime(2026, 1, 2, 8, 5), "Today 08:05"),
            (datetime(2026, 1, 1, 23, 59), "Yesterday 23:59"),
            (datetime(2025, 12, 5, 7, 0), "Dec 5, 2025"),
            (None, ""),
        ):
            self.assertEqual(when_text(time, now), text)

    def test_highlight_follows_the_mouse(self):
        self.open_file()
        row, point = self.rows()[0], QPointF(5, 5)
        for _ in range(3):
            row.enterEvent(QEnterEvent(point, point, point))
            self.assertTrue(row.is_highlighted())
            row.leaveEvent(QEvent(QEvent.Type.Leave))
            self.assertFalse(row.is_highlighted())
        row.enterEvent(QEnterEvent(point, point, point))
        self.controller.go_to_workspace()  # no leave event comes for a page that is hidden
        self.assertFalse(row.is_highlighted())

    def test_new_temp_database_is_always_a_new_one(self):
        action = self.window.title_bar.act_new_temp
        action.trigger()
        action.trigger()
        names = [work_space.db_name for _, work_space in self.window.databases.items()]
        self.assertEqual(names, ["default_db", "default_db_2"])
        self.assertTrue(self.controller.work_space.is_temp)
