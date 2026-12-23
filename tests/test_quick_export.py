"""The button that saves what is on screen without asking anything."""

import pandas as pd

from models.settings import AppSettings
from tests.clicks import ClickTestCase


class QuickExportTest(ClickTestCase):
    def setUp(self):
        super().setUp()
        self.downloads = self.folder / "Downloads"
        self.controller.START_DIR = self.downloads

    def export(self) -> pd.DataFrame:
        before = set(self.downloads.glob("*"))
        self.click(self.bar.btn_quick_export)
        self.settle()
        (path,) = set(self.downloads.glob("*")) - before
        self.assertIn(str(path), self.message)
        self.name = path.name
        return pd.read_csv(path)

    def export_all(self):
        """Switch to all rows, in the settings window."""
        self.in_dialog(
            lambda: self.click(self.bar.btn_settings),
            lambda window: self.choose(window.quick_export_rows, "All rows"),
        )

    def test_the_page_with_its_filter_and_sorting(self):
        self.open_sales()
        self.assertEqual(len(self.export()), 100)
        self.assertIn("the visible 100 rows", self.message)
        self.click(self.dash.table_view.btn_next)
        self.click(self.dash.table_view.btn_next)
        found = self.export()
        self.assertEqual((self.name, len(found), found["id"][0]), ("sales (2).csv", 50, 201))
        self.controller.data.filter_rows("city = 'Rome'")
        self.controller.data.sort_rows(0)
        self.controller.data.sort_rows(0)
        found = self.export()
        self.assertEqual((len(found), found["id"][0]), (84, 250))

    def test_all_rows(self):
        self.open_sales()
        self.assertIn("visible", self.bar.btn_quick_export.toolTip())
        self.export_all()
        self.assertIn("all rows", self.bar.btn_quick_export.toolTip())
        self.assertEqual(len(self.export()), 250)
        self.controller.data.filter_rows("city <> 'Paris'")
        self.assertEqual(len(self.export()), 167)
        self.assertEqual(type(self.window.memory)().settings.quick_export_rows, "all")  # saved

    def test_results(self):
        self.open_sales()
        self.run_sql("SELECT id * 2 AS double, DATE '2026-01-02' AS day FROM sales")
        found = self.export()
        self.assertEqual((self.name, len(found), found["double"][0]), ("SQL result.csv", 100, 2))
        self.assertEqual(found["day"][0], "2026-01-02")
        self.choose_tool("Data Validation")
        self.assertEqual(list(self.export().columns), ["id", "city", "price"])  # no result yet
        self.run_tool()
        self.assertEqual(list(self.export()["Column"]), ["id", "city", "price"])

    def test_an_excel_sheet_that_is_not_loaded(self):
        path = self.folder / "book.xlsx"
        pd.DataFrame({"n": range(300)}).to_excel(path, index=False)
        self.open(path)
        self.assertEqual(len(self.export()), 100)
        self.assertTrue(self.controller.work_space.pending_names())  # that needed no more rows
        self.export_all()
        self.assertEqual(len(self.export()), 300)

    def test_nothing_to_export(self):
        self.assertFalse(self.bar.btn_quick_export.isVisible())  # on Home
        self.controller.open_temp_database()
        self.click(self.bar.btn_quick_export)
        self.assertIn("Nothing to export", self.message)
        self.assertFalse(self.downloads.exists())

    def test_a_damaged_setting(self):
        self.assertEqual(AppSettings.from_saved({"quick_export_rows": "some"}).quick_export_rows, "visible")
