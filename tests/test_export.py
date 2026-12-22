"""Exporting the selected table or the whole database."""

import json
from pathlib import Path
from unittest import mock

import duckdb
import pandas as pd

from models.export_request import ExportRequest
from services.export import Exporter
from tests.helpers import AppTestCase
from views.confirm_dialog import ConfirmDialog
from views.export_dialog import ExportDialog


class ExportTest(AppTestCase):
    def setUp(self):
        super().setUp()
        self.out = self.folder / "out"
        path = self.folder / "sales.csv"
        path.write_text("city,price\nParis,5\nRome,7\nOslo,9\n")
        self.open(path)
        self.db = self.controller.work_space.db
        self.db.execute("CREATE TABLE people AS SELECT 'Ann' AS name")
        self.db.execute("CREATE TABLE empty_one (a INT)")
        self.db.execute("CREATE SCHEMA hr; CREATE TABLE hr.people AS SELECT 1 AS id")
        self.db.execute("CREATE VIEW a_view AS SELECT 1")
        self.names = ["empty_one", "people", "sales", "hr.people"]

    def export(self, extension: str, whole=False, one_file=True, name="data", replace=True):
        """Fill in the real dialog and wait for the files."""

        def fill_in(dialog):
            self.dialog = dialog
            dialog.format_combo.setCurrentIndex(dialog.format_combo.findData(extension))
            if whole:
                dialog.radio_database.setChecked(True)
                wanted = dialog.radio_one_file if one_file else dialog.radio_many_files
                self.assertTrue(wanted.isEnabled())
                wanted.setChecked(True)
            dialog.name_input.setText(name)
            dialog.dest_input.setText(str(self.out))
            dialog.btn_export.click()
            return dialog.request is not None

        with (
            mock.patch.object(ExportDialog, "exec", fill_in),
            mock.patch.object(ConfirmDialog, "exec", return_value=replace) as self.asked,
            mock.patch("views.message_dialog.MessageDialog.show_message") as self.message,
        ):
            self.controller.open_export_dialog()
            self.wait_until(lambda: not self.window.log_bar.spinner.isVisible())

    def files(self) -> list[str]:
        return sorted(
            path.relative_to(self.out).as_posix() for path in self.out.rglob("*") if path.is_file()
        )

    def test_whole_database_as_one_workbook(self):
        self.export("xlsx", whole=True)
        self.assertEqual(self.files(), ["data.xlsx"])
        with pd.ExcelFile(self.out / "data.xlsx") as book:
            self.assertEqual(book.sheet_names, self.names)
            self.assertEqual(book.parse("sales")["price"].tolist(), [5, 7, 9])
            self.assertEqual(list(book.parse("empty_one").columns), ["a"])

    def test_whole_database_as_one_json(self):
        self.export("json", whole=True)
        data = json.loads((self.out / "data.json").read_text(encoding="utf-8"))
        self.assertEqual(list(data), self.names)
        self.assertEqual(data["people"], [{"name": "Ann"}])
        self.assertEqual(data["empty_one"], [])

    def test_whole_database_with_a_file_per_table(self):
        for extension in ("csv", "xlsx", "parquet", "json", "txt"):
            with self.subTest(extension):
                self.export(extension, whole=True, one_file=False, name=extension)
                expected = sorted(f"{extension}/{name}.{extension}" for name in self.names)
                found = [name for name in self.files() if name.startswith(f"{extension}/")]
                self.assertEqual(found, expected)
        sales = (self.out / "parquet" / "sales.parquet").as_posix()
        self.assertEqual(duckdb.execute(f"SELECT SUM(price) FROM '{sales}'").fetchall(), [(21,)])

    def test_selected_table_exports_its_filtered_rows(self):
        self.controller.data.filter_rows("price > 5")
        self.export("csv")
        self.assertIn("2 filtered rows", self.dialog.radio_table.text())
        self.assertEqual((self.out / "data.csv").read_text().split(), ["city,price", "Rome,7", "Oslo,9"])
        self.assertFalse(self.dialog.radio_many_files.isVisibleTo(self.dialog))

    def test_formats_for_a_single_table_cannot_hold_a_database(self):
        self.export("csv", whole=True, one_file=False)
        self.assertFalse(self.dialog.radio_one_file.isEnabled())
        self.assertEqual(self.dialog.name_label.text(), "New Folder Name")

    def test_database_can_be_exported_without_rows_on_screen(self):
        self.controller.data.filter_rows("price > 100")
        self.export("xlsx", whole=True)
        self.assertFalse(self.dialog.radio_table.isEnabled())
        self.assertEqual(self.files(), ["data.xlsx"])

    def test_existing_files_are_only_replaced_after_a_yes(self):
        self.out.mkdir()
        target = self.out / "data.csv"
        target.write_text("mine")
        self.export("csv", replace=False)
        self.assertEqual(target.read_text(), "mine")
        self.export("csv", replace=True)
        self.asked.assert_called_once()
        self.assertIn("Paris", target.read_text())

    def test_failure_keeps_the_old_file_and_tells_the_user(self):
        self.out.mkdir()
        target = self.out / "data.xlsx"
        target.write_text("mine")
        with mock.patch.object(Exporter, "MAX_SHEET_ROWS", 2):
            self.export("xlsx", whole=True)
        self.assertEqual((target.read_text(), self.files()), ("mine", ["data.xlsx"]))
        self.message.assert_called_once()
        self.assertIn("too big for an Excel sheet", self.window.log_bar.message.full_text())

    def test_bad_names_are_refused_in_the_dialog(self):
        for name in ("", "a/b", "..", "x?"):
            with self.subTest(name):
                self.export("csv", name=name)
                self.assertIsNone(self.dialog.request)
                self.assertFalse(self.dialog.error_label.isHidden())

    def test_values_that_excel_has_no_type_for(self):
        self.db.execute(
            "CREATE TABLE odd AS SELECT now() AS t, [1, 2] AS l, {'a': 1} AS s, chr(7) || 'x' AS c,"
            " DATE '2024-01-02' AS d, TIME '10:00' AS h, 1.5::DECIMAL(9, 2) AS n, uuid() AS u,"
            " 'ab'::BLOB AS b, INTERVAL 2 DAY AS i, NULL::VARCHAR AS e"
        )
        self.export("xlsx", whole=True)
        self.message.assert_not_called()
        row = pd.read_excel(self.out / "data.xlsx", sheet_name="odd").iloc[0]
        self.assertEqual((row["l"], row["c"]), ("[1, 2]", "x"))

    def test_sheet_names_fit_excel(self):
        long = "a" * 40
        names = Exporter.sheet_names([long, long + "b", "x/y[1]", "History", "Sales", "sales"])
        self.assertEqual(len({name.lower() for name in names}), 6)
        self.assertTrue(all(0 < len(name) <= 31 for name in names))
        self.assertEqual(names[2:], ["x_y_1_", "History_", "Sales", "sales_2"])

    def test_table_names_become_safe_file_names(self):
        request = ExportRequest("db", Path("out"), "csv", whole_database=True, one_file=False)
        paths = Exporter.target_paths(request, ["a/b", "a:b", "con", "../up"])
        self.assertEqual([p.name for p in paths], ["a_b.csv", "a_b_2.csv", "con_.csv", ".._up.csv"])
        self.assertTrue(all(p.parent == Path("out/db") for p in paths))
