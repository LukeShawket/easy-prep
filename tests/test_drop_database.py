"""Dropping a database from the panel, always after a confirmation."""

import os
from unittest import mock

from PyQt6.QtWidgets import QMenu

from models.workspace import WorkSpace
from services.database_files import DatabaseFiles
from tests.helpers import AppTestCase
from views.confirm_dialog import ConfirmDialog


class DropDatabaseTest(AppTestCase):
    def setUp(self):
        super().setUp()
        self.csv = self.folder / "sales.csv"
        self.csv.write_text("a\n1\n")
        self.saved = self.folder / "kept.duckdb"
        work_space = WorkSpace()
        work_space.create_database(self.saved)
        work_space.db.execute("CREATE TABLE t AS SELECT 1 AS a")
        work_space.cleanup()
        # Stands in for the recycle bin, so tests don't fill the user's own
        patch = mock.patch.object(DatabaseFiles, "move_to_trash", side_effect=os.remove)
        self.trash = patch.start()
        self.addCleanup(patch.stop)

    def drop(self, row: int, answer: bool = True):
        """Right-click a database in the tree and choose Drop DB."""
        panel = self.window.dashboard_page.db_panel
        item = panel.tree.topLevelItem(row)

        def choose(menu, *_):
            next(a for a in menu.actions() if a.text() == "Drop DB...").trigger()

        with (
            mock.patch.object(QMenu, "exec", choose),
            mock.patch.object(ConfirmDialog, "exec", return_value=answer) as asked,
            mock.patch("views.message_dialog.MessageDialog.show_message") as self.message,
        ):
            panel._show_menu(panel.tree.visualItemRect(item).center())
        asked.assert_called_once()

    def names(self) -> list[str]:
        tree = self.window.dashboard_page.db_panel.tree
        return [tree.topLevelItem(row).text(0) for row in range(tree.topLevelItemCount())]

    def test_cancel_changes_nothing(self):
        self.open(self.saved)
        self.drop(0, answer=False)
        self.assertEqual(self.names(), ["kept"])
        self.assertTrue(self.saved.exists())
        self.assertEqual(self.controller.work_space.db.execute("SELECT a FROM t").fetchall(), [(1,)])

    def test_dropping_the_active_one_switches_to_another(self):
        self.open(self.csv)
        self.open(self.saved)
        self.drop(1)
        self.assertEqual(self.names(), ["default_db"])
        self.assertFalse(self.saved.exists())
        self.assertNotIn(str(self.saved), self.controller.memory.recent_files)
        self.assertEqual(self.window.dashboard_page.table_view.model.rowCount(), 1)

    def test_dropping_another_one_keeps_the_active_one(self):
        self.open(self.csv)
        folder = self.controller.work_space.db_path.parent
        self.open(self.saved)
        self.drop(0)
        self.assertEqual((self.names(), self.controller.work_space.db_name), (["kept"], "kept"))
        self.assertFalse(folder.exists())
        self.assertTrue(self.csv.exists())  # what was imported is not touched
        self.trash.assert_not_called()

    def test_dropping_the_last_one_goes_home(self):
        self.open(self.csv)
        self.controller.open_sql_editor()
        self.drop(0)
        self.assertEqual(self.window.stack.currentIndex(), 0)
        self.assertFalse(self.window.title_bar.btn_back.isVisible())
        self.open(self.csv)
        self.assertEqual(self.names(), ["default_db"])
        self.assertEqual(self.window.dashboard_page.sql_editor.text(), "")

    def test_a_failure_keeps_the_database_open(self):
        self.open(self.saved)
        self.trash.side_effect = OSError("in use")
        self.drop(0)
        self.message.assert_called_once()
        self.assertEqual(self.names(), ["kept"])
        self.assertEqual(self.controller.work_space.db.execute("SELECT a FROM t").fetchall(), [(1,)])
