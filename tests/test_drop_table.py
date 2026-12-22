"""Dropping a table or view from the panel, always after a confirmation."""

from unittest import mock

from PyQt6.QtWidgets import QMenu

from models.catalog import Relation
from tests.helpers import AppTestCase
from views.confirm_dialog import ConfirmDialog


class DropTableTest(AppTestCase):
    def setUp(self):
        super().setUp()
        self.paths = []
        for name in ("people", "sales"):
            path = self.folder / f"{name}.csv"
            path.write_text(f"{name}_id\n1\n2\n")
            self.paths.append(str(path))
        self.controller.open_files(self.paths)
        self.wait_until(lambda: not self.window.log_bar.spinner.isVisible())
        self.work_space = self.controller.work_space
        self.panel = self.window.dashboard_page.db_panel
        self.page = lambda: self.window.dashboard_page.table_view.model.page

    def drop(self, name: str, answer: bool = True, action: str = "Drop Table..."):
        """Right-click a table in the tree and choose to drop it."""
        self.panel.tree.expandAll()
        item = next(item for path, item in self.panel._walk() if path[-1] == name and len(path) == 3)

        def choose(menu, *_):
            next(a for a in menu.actions() if a.text() == action).trigger()

        with (
            mock.patch.object(QMenu, "exec", choose),
            mock.patch.object(ConfirmDialog, "exec", return_value=answer) as asked,
            mock.patch("views.message_dialog.MessageDialog.show_message") as self.message,
        ):
            self.panel._show_menu(self.panel.tree.visualItemRect(item).center())
        asked.assert_called_once()

    def names(self) -> list[str]:
        return [path[2] for path, _ in self.panel._walk() if len(path) == 3]

    def test_cancel_changes_nothing(self):
        self.drop("sales", answer=False)
        self.assertCountEqual(self.names(), ["people", "sales"])

    def test_dropping_the_open_table_opens_another(self):
        self.assertEqual(self.work_space.current_sheet_name, "people")
        self.drop("people")
        self.assertEqual(self.names(), ["sales"])
        self.assertEqual(self.work_space.current_sheet_name, "sales")
        self.assertEqual(list(self.page().rows.columns), ["sales_id"])

    def test_dropping_another_table_keeps_the_open_one(self):
        self.controller.data.go_to_page(0)
        self.drop("sales")
        self.assertEqual((self.names(), self.work_space.current_sheet_name), (["people"], "people"))
        self.assertEqual(self.page().total_rows, 2)

    def test_dropping_everything_and_importing_again(self):
        self.drop("people")
        self.drop("sales")
        self.assertEqual((self.names(), self.page().total_rows), ([], 0))
        self.assertEqual(self.work_space.entries, {})
        self.controller.import_files(self.paths[:1])
        self.wait_until(lambda: not self.window.log_bar.spinner.isVisible())
        self.assertEqual((self.names(), self.page().total_rows), (["people"], 2))

    def test_views_and_names_that_need_quotes(self):
        self.work_space.db.execute('CREATE VIEW "My ""View" AS SELECT * FROM people')
        self.controller.refresh_catalog()
        self.drop('My "View', action="Drop View...")
        self.assertCountEqual(self.names(), ["people", "sales"])

    def test_only_the_table_of_that_schema_goes(self):
        db = self.work_space.db
        db.execute("CREATE SCHEMA hr; CREATE TABLE hr.people AS SELECT 1 AS a")
        with mock.patch.object(ConfirmDialog, "exec", return_value=True):
            self.controller.drop_table(Relation(self.work_space.db_name, "hr", "people"), "table")
        self.assertIn("people", self.work_space.entries)
        self.assertEqual(db.execute("SELECT COUNT(*) FROM people").fetchall(), [(2,)])

    def test_a_table_that_others_depend_on_stays(self):
        self.work_space.db.execute(
            "CREATE TABLE parent (id INT PRIMARY KEY); CREATE TABLE child (p INT REFERENCES parent(id))"
        )
        self.controller.refresh_catalog()
        self.drop("parent")
        self.message.assert_called_once()
        self.assertIn("parent", self.names())

    def test_a_view_of_the_dropped_table_does_not_break_the_app(self):
        self.work_space.db.execute("CREATE VIEW v AS SELECT * FROM people")
        self.controller.refresh_catalog()
        self.controller.open_relation(Relation(self.work_space.db_name, "main", "v"))
        self.drop("people")
        self.controller.open_relation(Relation(self.work_space.db_name, "main", "sales"))
        self.assertEqual(self.page().total_rows, 2)
