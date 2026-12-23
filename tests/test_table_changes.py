"""Changing types and dropping columns and rows from the menu of the data table."""

from unittest import mock

from PyQt6.QtCore import QItemSelectionModel, QPoint
from PyQt6.QtWidgets import QMenu

from models.catalog import Relation
from tests.helpers import AppTestCase
from views.confirm_dialog import ConfirmDialog


class TableChangesTest(AppTestCase):
    def setUp(self):
        super().setUp()
        path = self.folder / "items.csv"
        path.write_text("id,code,price\n1,10,1.5\n2,x,2.0\n3,30,3.0\n4,,4.7\n")
        self.open(path)
        self.data = self.controller.data
        self.view = self.data.view
        self.db = self.controller.work_space.db

    def rows(self, sql: str = "SELECT * FROM items") -> list[tuple]:
        return self.db.execute(sql).fetchall()

    def types(self) -> dict[str, str]:
        return {name: kind for name, kind, *_ in self.db.execute("DESCRIBE items").fetchall()}

    def choose(self, show_menu, position: QPoint, *labels: str):
        def pick(menu, *_):
            for label in labels:
                self.labels = [a.text() for a in menu.actions()]
                action = next(a for a in menu.actions() if a.text() == label)
                menu = action.menu() or menu
            action.trigger()

        with mock.patch.object(QMenu, "exec", pick):
            show_menu(position)

    def cell(self, row: int, column: int) -> QPoint:
        return self.view.table.visualRect(self.view.model.index(row, column)).center()

    def test_change_type_from_the_header(self):
        header = self.view.table.horizontalHeader()
        place = QPoint(header.sectionViewportPosition(0) + 5, 5)
        self.choose(self.view._show_column_menu, place, 'Change Type of "id"', "Text")
        self.assertEqual(self.types()["id"], "VARCHAR")
        self.data.undo()
        self.assertEqual(self.types()["id"], "BIGINT")
        self.data.redo()
        self.assertEqual(self.types()["id"], "VARCHAR")

    def test_values_that_do_not_fit_are_only_emptied_after_a_yes(self):
        before = self.rows()
        with mock.patch.object(ConfirmDialog, "ask", return_value=False) as ask:
            self.data.change_type(1, "integer")
        self.assertIn('1 value doesn\'t fit the type "Whole number", such as "x"', ask.call_args.args[2])
        self.assertEqual(self.rows(), before)
        with mock.patch.object(ConfirmDialog, "ask", return_value=True):
            self.data.change_type(1, "integer")
        self.assertEqual([row[1] for row in self.rows()], [10, None, 30, None])
        self.data.undo()
        self.assertEqual(self.rows(), before)

    def test_decimals_are_not_rounded_silently(self):
        with mock.patch.object(ConfirmDialog, "ask", return_value=False) as ask:
            self.data.change_type(2, "integer")
        self.assertIn("2 values don't fit", ask.call_args.args[2])

    def test_drop_column_keeps_the_sorting_of_others(self):
        self.data.sort_rows(2)
        self.data.sort_rows(2)
        place = self.cell(0, 1)
        self.choose(self.view._show_cell_menu, place, 'Drop Column "code"')
        self.assertEqual(self.view.model.column_names(), ["id", "price"])
        self.assertEqual(self.view.model.page.rows.iat[0, 0], 4)
        self.data.undo()
        self.assertEqual(self.view.model.column_names(), ["id", "code", "price"])

    def test_drop_rows(self):
        self.choose(self.view._show_cell_menu, self.cell(1, 0), "Drop Row")
        self.assertEqual([row[0] for row in self.rows()], [1, 3, 4])
        self.view.table.clearSelection()
        selection = self.view.table.selectionModel()
        for row in (0, 2):
            selection.select(self.view.model.index(row, 1), QItemSelectionModel.SelectionFlag.Select)
        self.choose(self.view._show_cell_menu, self.cell(0, 1), "Drop 2 Rows")
        self.assertEqual([row[0] for row in self.rows()], [3])
        self.data.undo()
        self.data.undo()
        self.assertEqual([row[0] for row in self.rows()], [1, 2, 3, 4])

    def test_undo_goes_back_through_edits_and_drops(self):
        before = self.rows()
        ids = self.view.model.page.row_ids
        self.data.edit_cell(ids[2], 1, "edited")
        self.data.drop_rows([ids[0]])
        self.data.edit_cell(self.view.model.page.row_ids[0], 1, "again")
        self.data.rename_column(1, "label")
        self.data.drop_column(2)
        after = self.rows()
        for _ in range(5):
            self.data.undo()
        self.assertEqual(self.rows(), before)
        for _ in range(5):
            self.data.redo()
        self.assertEqual(self.rows(), after)

    def test_drop_works_on_the_rows_a_filter_shows(self):
        self.data.filter_rows("price > 2")
        self.choose(self.view._show_row_menu, QPoint(3, 5), "Drop Row")
        self.assertEqual([row[0] for row in self.rows()], [1, 2, 4])
        self.assertEqual(self.view.model.page.total_rows, 1)

    def test_a_table_with_a_key_keeps_it_and_warns(self):
        self.db.execute("CREATE TABLE keyed (id INT PRIMARY KEY, a TEXT, b TEXT)")
        self.db.execute("INSERT INTO keyed VALUES (1, 'x', 'y'), (2, 'x', 'y')")
        self.controller.refresh_catalog()
        self.controller.open_relation(self.controller.work_space.tables()[1])
        with mock.patch.object(ConfirmDialog, "ask", return_value=True) as ask:
            self.data.drop_column(1)
            self.data.drop_rows([0])
        self.assertIn("can't be undone", ask.call_args.args[2])
        self.assertEqual(self.rows("SELECT * FROM keyed"), [(2, "y")])
        self.assertEqual(self.rows("SELECT COUNT(*) FROM duckdb_constraints() "
                                   "WHERE constraint_type = 'PRIMARY KEY'"), [(1,)])
        self.assertEqual(self.data.state.history.undo_label, "")

    def test_the_last_column_stays(self):
        for _ in range(3):
            self.data.drop_column(0)
        self.assertEqual(len(self.view.model.column_names()), 1)
        self.assertIn("at least one column", self.window.log_bar.message.full_text())

    def test_views_have_no_menu(self):
        self.controller.work_space.db.execute("CREATE VIEW seen AS SELECT 1 AS a")
        self.controller.open_relation(Relation(self.controller.work_space.db_name, "main", "seen"))
        with mock.patch.object(QMenu, "exec", side_effect=AssertionError):
            self.view._show_cell_menu(self.cell(0, 0))

    def test_backups_are_removed(self):
        self.data.drop_rows([0])
        folder = self.controller.work_space._backups._folder
        self.assertTrue(folder.exists())
        self.assertEqual(self.rows("SELECT COUNT(*) FROM duckdb_databases() WHERE NOT internal"), [(1,)])
        self.window.close()
        self.assertFalse(folder.exists())
