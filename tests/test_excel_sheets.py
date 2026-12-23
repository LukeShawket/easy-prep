"""Excel sheets are only listed on import. Their rows are loaded when something needs them."""

import datetime as dt
import gc
from unittest import mock

import duckdb
import pandas as pd
from openpyxl import Workbook

from models.catalog import Relation
from services.table_importer import TableImporter
from tests.helpers import AppTestCase

ROWS = 1_200


class ExcelTestCase(AppTestCase):
    def make_book(self, name="book.xlsx", sheets=("orders", "stores", "refunds"), rows=ROWS):
        book = Workbook()
        book.remove(book.active)
        for number, title in enumerate(sheets):
            sheet = book.create_sheet(title)
            sheet.append(["id", "label", "price"])
            for i in range(rows):
                sheet.append([i, f"{title} {i}", i * 1.5 + number])
        path = self.folder / name
        book.save(path)
        return path

    def wait(self):
        self.wait_until(lambda: not self.window.log_bar.spinner.isVisible())

    @property
    def work_space(self):
        return self.controller.work_space

    @property
    def view(self):
        return self.window.dashboard_page.table_view

    def count(self, table: str) -> int:
        return self.work_space.db.execute(f"SELECT COUNT(*) FROM {table}").fetchall()[0][0]

    def relation(self, name: str) -> Relation:
        return Relation(self.work_space.db_name, "main", name)


class LazySheetsTest(ExcelTestCase):
    def setUp(self):
        super().setUp()
        self.path = self.make_book()
        with mock.patch.object(TableImporter, "create_table", side_effect=AssertionError):
            self.open(self.path)

    def test_import_reads_only_the_first_rows_of_the_open_sheet(self):
        self.assertEqual(self.work_space.pending_names(), ["orders", "stores", "refunds"])
        self.assertEqual(self.work_space.db.execute("SHOW TABLES").fetchall(), [])
        self.assertEqual(self.view.model.rowCount(), 100)
        self.assertIn(f"First 100 of about {ROWS:,}", self.view.rows_label.text())

    def test_switching_lets_the_preview_before_it_go(self):
        with mock.patch.object(TableImporter, "create_table", side_effect=AssertionError):
            for name in ("stores", "refunds", "orders"):
                self.controller.open_relation(self.relation(name))
                self.assertEqual(self.view.model.page.rows.iloc[0, 1], f"{name} 0")
                self.assertEqual(self.work_space._preview[0], name)
                gc.collect()
                labels = [
                    frame.iloc[0, 1]
                    for frame in gc.get_objects()
                    if type(frame) is pd.DataFrame and "label" in frame.columns and len(frame)
                ]
                self.assertEqual({*labels}, {f"{name} 0"})

    def test_a_query_loads_only_the_sheets_it_names(self):
        self.controller.run_sql_query("SELECT COUNT(*) AS n FROM Stores")
        self.wait()
        self.assertEqual(self.controller.sql_result.view.model.page.rows.iat[0, 0], ROWS)
        self.assertEqual(self.work_space.pending_names(), ["orders", "refunds"])

    def test_sql_about_the_whole_database_loads_everything(self):
        self.controller.run_sql_query("SHOW TABLES")
        self.wait()
        self.assertEqual(self.controller.sql_result.view.model.page.total_rows, 3)
        self.assertEqual(self.work_space.pending_names(), [])

    def test_filter_sort_and_pages_reach_every_row(self):
        data = self.controller.data
        data.filter_rows(f"id = {ROWS - 1}")
        self.assertEqual(self.view.model.page.total_rows, 1)
        self.controller.open_relation(self.relation("stores"))
        data.go_to_page(1)
        self.assertEqual(self.view.model.page.rows.iat[0, 0], 100)
        self.controller.open_relation(self.relation("refunds"))
        data.sort_rows(0)
        data.sort_rows(0)
        self.assertEqual(self.view.model.page.rows.iat[0, 0], ROWS - 1)

    def test_no_rows_are_skipped_if_pages_are_longer_than_the_preview(self):
        self.window.databases.page_rows = 500
        self.controller.data.go_to_page(1)
        page = self.view.model.page
        self.assertEqual((page.first_row, len(page.rows)), (0, 500))

    def test_editing_the_preview_changes_that_row(self):
        self.controller.data.edit_cell(self.view.model.page.row_ids[42], 1, "changed")
        rows = self.work_space.db.execute("SELECT id FROM orders WHERE label = 'changed'")
        self.assertEqual(rows.fetchall(), [(42,)])
        self.assertEqual(self.count("orders"), ROWS)

    def test_the_file_can_disappear_after_the_import(self):
        self.path.unlink()
        self.controller.run_sql_query("SELECT * FROM orders")
        self.wait()
        self.assertEqual(self.controller.sql_result.view.model.page.total_rows, ROWS)

    def test_saving_the_database_keeps_every_row(self):
        target = self.folder / "kept.duckdb"
        self.work_space.save_database_as(target)
        self.window.close()
        with duckdb.connect(str(target)) as db:
            for name in ("orders", "stores", "refunds"):
                self.assertEqual(
                    db.execute(f"SELECT COUNT(*) FROM {name}").fetchall(), [(ROWS,)]
                )

    def test_export_has_every_row(self):
        frames = [self.work_space.read_table(table) for table in self.work_space.tables()]
        self.assertEqual([len(frame) for frame in frames], [ROWS] * 3)

    def test_copies_of_the_file_are_deleted_once_loaded(self):
        folder = self.work_space.db_path.parent
        self.assertEqual(len(list(folder.glob("source_*"))), 1)
        self.work_space.load_sheets(["orders", "stores"])
        self.assertEqual(len(list(folder.glob("source_*"))), 1)
        self.controller.data.show_loaded()
        with mock.patch("views.confirm_dialog.ConfirmDialog.exec", return_value=True):
            self.controller.drop_table(self.relation("refunds"), "table")
        self.assertEqual(list(folder.glob("source_*")), [])
        self.assertEqual(self.work_space.pending_names(), [])

    def test_a_saved_database_gets_the_rows_at_once(self):
        target = self.folder / "kept.duckdb"
        duckdb.connect(str(target)).close()
        self.open(target)
        self.controller.import_files([str(self.path)])
        self.wait()
        self.assertEqual(self.work_space.pending_names(), [])
        self.assertEqual(self.count("refunds"), ROWS)

    def test_tools_get_every_row(self):
        self.controller.on_action_selected("Data Validation")
        self.controller.run_current_view()
        self.wait()
        self.assertEqual(self.controller.tool_result.state.runs[0].rows, f"{ROWS:,} checked")
        self.assertEqual(self.work_space.pending_names(), ["stores", "refunds"])

    def test_autocomplete_and_tree_know_the_sheets(self):
        self.assertEqual(
            {table.name for table in self.controller._schema.tables},
            {"orders", "stores", "refunds"},
        )
        names = [path[-1] for path, _ in self.window.dashboard_page.db_panel._walk() if len(path) == 3]
        self.assertCountEqual(names, ["orders", "stores", "refunds"])


class SheetTypesTest(ExcelTestCase):
    def load(self, rows: list[list]) -> tuple[list, list]:
        book = Workbook()
        for row in rows:
            book.active.append(row)
        path = self.folder / "types.xlsx"
        book.save(path)
        db = duckdb.connect()
        meta = {"path": str(path), "ext": ".xlsx", "sheet_name": "Sheet"}
        TableImporter.create_table(db, "t", meta)
        result = db.execute("SELECT * FROM t")
        return [(name, str(kind)) for name, kind, *_ in result.description], result.fetchall()

    def test_types(self):
        day = dt.datetime(2024, 1, 2)
        columns, rows = self.load(
            [["i", "f", "b", "d", "t", "s", "zip"], [1, 1, True, day, dt.time(3, 4), "x", "007"],
             [None, 2.5, False, None, None, 5, "012"]]
        )
        self.assertEqual(
            [kind for _, kind in columns],
            ["BIGINT", "DOUBLE", "BOOLEAN", "TIMESTAMP", "TIME", "VARCHAR", "VARCHAR"],
        )
        self.assertEqual(rows[0], (1, 1.0, True, day, dt.time(3, 4), "x", "007"))
        self.assertEqual(rows[1], (None, 2.5, False, None, None, "5", "012"))

    def test_types_come_from_all_rows_not_only_the_first_block(self):
        with mock.patch.object(TableImporter, "_BLOCK_ROWS", 2):
            columns, rows = self.load([["a"], [1], [2], [3], ["x"], [4.5, "wide"]])
        self.assertEqual(columns, [("a", "VARCHAR"), ("Unnamed: 1", "VARCHAR")])
        self.assertEqual([row[0] for row in rows], ["1", "2", "3", "x", "4.5"])

    def test_names_that_repeat_or_are_missing(self):
        columns, _ = self.load([["a", "A", None], [1, 2, 3]])
        self.assertEqual([name for name, _ in columns], ["a", "A.1", "Unnamed: 2"])


class ChoosingTest(ExcelTestCase):
    def setUp(self):
        super().setUp()
        from views.import_dialog import ImportDialog

        self.asked = []

        def choose(dialog):
            self.asked.append([item.label for item in dialog.items()])
            for row in range(dialog.check_list.list.count()):
                item = dialog.check_list.list.item(row)
                if self.unwanted in item.text():
                    item.setCheckState(item.checkState().Unchecked)
            return self.answer

        self.unwanted, self.answer = "nothing", True
        patch = mock.patch.object(ImportDialog, "exec", choose)
        patch.start()
        self.addCleanup(patch.stop)

    def test_a_workbook_asks_for_its_sheets(self):
        self.unwanted = "stores"
        self.open(self.make_book())
        self.assertEqual(
            self.asked, [["book.xlsx › orders", "book.xlsx › stores", "book.xlsx › refunds"]]
        )
        self.assertEqual(list(self.work_space.entries), ["orders", "refunds"])

    def test_one_table_does_not_ask(self):
        self.open(self.make_book(sheets=("only",)))
        path = self.folder / "a.csv"
        path.write_text("a\n1\n")
        self.controller.import_files([str(path)])
        self.wait()
        self.assertEqual(self.asked, [])
        self.assertEqual(list(self.work_space.entries), ["only", "a"])

    def test_several_files_ask_with_every_sheet(self):
        csv = self.folder / "a.csv"
        csv.write_text("a\n1\n")
        self.unwanted = "orders"
        self.controller.open_files([str(csv), str(self.make_book(sheets=("orders", "stores")))])
        self.wait()
        self.assertEqual(self.asked, [["a.csv", "book.xlsx › orders", "book.xlsx › stores"]])
        self.assertEqual(list(self.work_space.entries), ["a", "book__stores"])

    def test_cancel_imports_nothing(self):
        self.answer = False
        self.open(self.make_book())
        self.assertIsNone(self.work_space.db)
