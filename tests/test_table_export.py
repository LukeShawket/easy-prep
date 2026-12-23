"""Exporting one table from its menu in the database panel."""

import json
from unittest import mock

import duckdb
import pandas as pd
from PyQt6.QtWidgets import QMenu

from tests.helpers import AppTestCase
from views.confirm_dialog import ConfirmDialog
from views.export_dialog import TableExportDialog


class TableExportTest(AppTestCase):
    def setUp(self):
        super().setUp()
        self.out = self.folder / "it's out"
        self.csv = self.folder / "sales.csv"
        self.csv.write_text("city,price\nParis,5\nZürich,7\n", encoding="utf-8")
        self.open(self.csv)
        self.db = self.controller.work_space.db
        self.db.execute("CREATE TABLE people AS SELECT 'Ann' AS name, DATE '2026-01-02' AS born")
        self.db.execute("CREATE VIEW cheap AS SELECT * FROM sales WHERE price < 6")
        self.controller.refresh_catalog()
        self.panel = self.window.dashboard_page.db_panel

    def export(self, table: str, extension: str, folder=None, name=None, header=True):
        """Right-click a table in the tree, choose Export, and fill in the real dialog."""
        self.panel.tree.expandAll()
        item = next(i for path, i in self.panel._walk() if path[-1] == table and len(path) == 3)

        def choose(menu, *_):
            next(a for a in menu.actions() if a.text() == "Export...").trigger()

        def fill_in(dialog):
            self.dialog = dialog
            dialog.format_combo.setCurrentIndex(dialog.format_combo.findData(extension))
            dialog.chk_header.setChecked(header)
            if name:
                dialog.name_input.setText(name)
            dialog.dest_input.setText(str(folder or self.out))
            dialog.btn_export.click()
            return dialog.request is not None

        with (
            mock.patch.object(QMenu, "exec", choose),
            mock.patch.object(TableExportDialog, "exec", fill_in),
            mock.patch.object(ConfirmDialog, "exec", return_value=True) as self.asked,
            mock.patch("views.message_dialog.MessageDialog.show_message") as self.message,
        ):
            self.panel._show_menu(self.panel.tree.visualItemRect(item).center())
            self.wait_until(lambda: not self.window.log_bar.spinner.isVisible())

    def test_every_format_holds_only_that_table(self):
        readers = {
            "csv": pd.read_csv,
            "parquet": pd.read_parquet,
            "xlsx": pd.read_excel,
            "json": lambda path: pd.DataFrame(json.loads(path.read_text(encoding="utf-8"))),
        }
        before = self.db.execute("SHOW ALL TABLES").fetchall()
        for extension, read in readers.items():
            with self.subTest(extension):
                self.export("sales", extension)
                frame = read(self.out / f"sales.{extension}")
                self.assertEqual(frame["city"].tolist(), ["Paris", "Zürich"])
                self.assertEqual(frame["price"].tolist(), [5, 7])
        self.assertEqual(len(list(self.out.iterdir())), len(readers))  # nothing left behind
        self.assertEqual(self.db.execute("SHOW ALL TABLES").fetchall(), before)

    def test_the_open_table_stays_open(self):
        self.export("people", "csv", name="staff")
        self.assertEqual((self.out / "staff.csv").read_text().split(), ["name,born", "Ann,2026-01-02"])
        self.assertEqual(self.controller.work_space.current_sheet_name, "sales")

    def test_views_and_files_without_headers(self):
        self.export("cheap", "csv", header=False)
        self.assertEqual((self.out / "cheap.csv").read_text().split(), ["Paris,5"])

    def test_the_dialog_offers_the_four_formats(self):
        self.export("sales", "csv")
        combo = self.dialog.format_combo
        offered = {combo.itemData(i) for i in range(combo.count())}
        self.assertEqual(offered, {"csv", "parquet", "xlsx", "json"})
        self.assertEqual(self.dialog.scope_heading.text(), "Table: sales")

    def test_replacing_asks_and_an_original_is_refused(self):
        self.export("sales", "csv")
        self.export("sales", "csv")
        self.asked.assert_called_once()
        text = self.csv.read_text(encoding="utf-8")
        self.export("people", "csv", folder=self.folder, name="sales")
        self.assertIsNone(self.dialog.request)
        self.assertEqual(self.csv.read_text(encoding="utf-8"), text)

    def test_a_failure_leaves_the_old_file(self):
        self.db.execute("CREATE TABLE gone AS SELECT 1 AS a")
        self.db.execute("CREATE VIEW broken AS SELECT * FROM gone; DROP TABLE gone")
        self.out.mkdir()
        (self.out / "broken.csv").write_text("old")
        self.controller.refresh_catalog()
        self.export("broken", "csv")
        self.message.assert_called_once()
        self.assertEqual([p.name for p in self.out.iterdir()], ["broken.csv"])
        self.assertEqual((self.out / "broken.csv").read_text(), "old")

    def test_excel_sheets_are_exported_whole(self):
        book = self.folder / "book.xlsx"
        pd.DataFrame({"n": range(500)}).to_excel(book, index=False)
        self.open(book)
        name = self.controller.work_space.current_sheet_name
        self.assertTrue(self.controller.work_space.is_pending(name))
        self.export(name, "parquet")
        count = duckdb.sql(f"SELECT count(*), sum(n) FROM '{(self.out / name).as_posix().replace(chr(39), chr(39)*2)}.parquet'")
        self.assertEqual(count.fetchall(), [(500, 124750)])
        self.assertFalse(self.window.dashboard_page.table_view.model.page.is_preview)
