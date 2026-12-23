"""Every item of the right-click menus."""

from unittest import mock

from PyQt6.QtCore import QItemSelectionModel
from PyQt6.QtWidgets import QApplication

from services.table_changer import COLUMN_TYPES
from tests.clicks import ClickTestCase

SAVE_FILE = "controllers.app_controller.QFileDialog.getSaveFileName"


class DatabaseMenuTest(ClickTestCase):
    def setUp(self):
        super().setUp()
        self.open_sales()
        self.name = self.controller.work_space.db_name

    def db_menu(self, *labels):
        self.tree_menu(self.name, *labels, kind="database")

    def test_info(self):
        self.db_menu("DB Info")
        self.assertEqual(self.message, f"Database info: {self.name}")
        self.assertGreater(len(self.shown(self.dash.schema_page.table_view).rows), 0)

    def test_save(self):
        target = self.folder / "kept.duckdb"
        self.controller.DATABASES_DIR = self.folder / "databases"
        with mock.patch(SAVE_FILE, return_value=self.file_dialog(target)):
            self.db_menu("Save DB")
            self.settle()
        self.assertTrue(target.exists())

    def test_rename(self):
        def fill_in(dialog):
            dialog.name_input.setText("shop")
            self.click(self.button(dialog, "Rename"))

        self.in_dialog(lambda: self.db_menu("Rename"), fill_in)
        self.assertEqual(self.controller.work_space.db_name, "shop")
        self.tree_item("shop", "database")

    def test_create(self):
        def fill_in(dialog):
            dialog.name_input.setText("fresh")
            self.click(self.button(dialog, "Create"))

        self.controller.DATABASES_DIR = self.folder / "databases"
        self.in_dialog(lambda: self.db_menu("Create New DB"), fill_in)
        self.assertEqual(self.controller.work_space.db_name, "fresh")
        self.assertTrue((self.folder / "databases" / "fresh.duckdb").exists())

    def test_switch(self):
        first = self.controller.work_space
        self.controller.open_temp_database()
        self.db_menu("Switch to This DB")
        self.settle()
        self.assertIs(self.controller.work_space, first)

    def test_drop(self):
        self.in_dialog(
            lambda: self.db_menu("Drop DB..."),
            lambda dialog: self.click(self.button(dialog, "Cancel")),
        )
        self.assertEqual(self.table_names(), ["sales"])
        self.in_dialog(
            lambda: self.db_menu("Drop DB..."),
            lambda dialog: self.click(self.button(dialog, "Drop DB")),
        )
        self.assertIsNone(self.controller.work_space.db)
        self.assertTrue(self.csv.exists())


class TableMenuTest(ClickTestCase):
    def setUp(self):
        super().setUp()
        self.open_sales()
        db = self.controller.work_space.db
        db.execute("CREATE TABLE other AS SELECT 7 AS seven")
        db.execute("CREATE VIEW cheap AS SELECT * FROM sales WHERE price < 10")
        self.controller.refresh_catalog()

    def test_open_data(self):
        self.tree_menu("other", "Open Data")
        self.assertEqual(list(self.shown().rows.columns), ["seven"])

    def test_query(self):
        self.tree_menu("other", "Query in SQL Editor")
        self.assertTrue(self.dash.is_sql_view())
        self.assertIn('"other"', self.dash.sql_editor.get_sql())

    def test_schema_of_a_table_and_a_view(self):
        schema = self.dash.schema_page.table_view
        self.tree_menu("other", "Table Schema")
        self.assertEqual(self.message, "Schema: other")
        self.assertEqual(len(self.shown(schema).rows), 1)
        self.tree_menu("cheap", "View Schema")
        self.assertEqual(self.message, "Schema: cheap")
        self.assertEqual(len(self.shown(schema).rows), 3)

    def test_export(self):
        def export(dialog):
            self.choose(dialog.format_combo, "JSON (.json)")
            dialog.dest_input.setText(str(self.folder))
            self.click(self.button(dialog, "Export"))

        self.in_dialog(lambda: self.tree_menu("other", "Export..."), export)
        self.settle()
        self.assertIn('"seven"', (self.folder / "other.json").read_text())

    def test_copy_name_and_statement(self):
        self.tree_menu("other", "Copy Name")
        self.assertEqual(QApplication.clipboard().text(), "other")
        self.tree_menu("other", "Copy CREATE Statement")
        self.assertIn("CREATE TABLE", QApplication.clipboard().text())

    def test_refresh(self):
        self.controller.work_space.db.execute("CREATE TABLE late (a INTEGER)")
        self.tree_menu("other", "Refresh")
        self.tree_item("late")

    def test_drop_a_table_and_a_view(self):
        self.in_dialog(
            lambda: self.tree_menu("cheap", "Drop View..."),
            lambda dialog: self.click(self.button(dialog, "Drop View")),
        )
        self.in_dialog(
            lambda: self.tree_menu("other", "Drop Table..."),
            lambda dialog: self.click(self.button(dialog, "Drop Table")),
        )
        self.assertEqual(self.table_names(), ["sales"])


class GridMenuTest(ClickTestCase):
    def setUp(self):
        super().setUp()
        self.open_sales()
        self.table = self.dash.table_view.table

    def cell_menu(self, row: int, column: int, *labels):
        spot = self.table.visualRect(self.table.model().index(row, column)).center()
        self.in_menu(lambda: self.right_click(self.table, spot), *labels)
        self.settle()

    def test_every_column_type(self):
        """price has whole numbers, which fit each type or are asked about first."""
        db = self.controller.work_space.db
        expected = {
            "text": "VARCHAR",
            "integer": "BIGINT",
            "decimal": "DOUBLE",
            "date": "DATE",
            "datetime": "TIMESTAMP",
            "boolean": "BOOLEAN",
        }
        self.assertEqual({t.id for t in COLUMN_TYPES}, set(expected))
        for column_type in COLUMN_TYPES:
            with self.subTest(column_type.label), mock.patch(
                "controllers.data_controller.ConfirmDialog.ask", return_value=True
            ):
                self.cell_menu(0, 2, 'Change Type of "price"', column_type.label)
                types = dict(
                    db.execute(
                        "SELECT column_name, data_type FROM duckdb_columns() "
                        "WHERE table_name = 'sales'"
                    ).fetchall()
                )
                self.assertEqual(types["price"], expected[column_type.id])
                if self.dash.btn_undo.isEnabled():  # back to numbers
                    self.click(self.dash.btn_undo)
                    self.settle()

    def test_drop_a_column_from_the_header(self):
        header = self.table.horizontalHeader()
        self.in_menu(
            lambda: self.right_click(header, self.header_spot(header, 1)), 'Drop Column "city"'
        )
        self.settle()
        self.assertEqual(list(self.shown().rows.columns), ["id", "price"])

    def test_drop_a_row_from_its_number(self):
        header = self.table.verticalHeader()
        self.in_menu(lambda: self.right_click(header, self.header_spot(header, 1)), "Drop Row")
        self.settle()
        self.assertEqual(self.shown().total_rows, 249)
        self.assertNotIn(2, list(self.shown().rows["id"]))

    def test_drop_selected_rows(self):
        select = self.table.selectionModel()
        for row in (0, 1, 2):
            select.select(self.table.model().index(row, 0), QItemSelectionModel.SelectionFlag.Select)
        self.cell_menu(1, 0, "Drop 3 Rows")
        self.assertEqual(self.shown().total_rows, 247)

    def result_menu(self, *labels):
        table = self.dash.sql_page.table_view.table
        spot = table.visualRect(table.model().index(0, 0)).center()
        self.in_menu(lambda: self.right_click(table, spot), *labels)

    def test_menu_of_a_result(self):
        self.run_sql('SELECT count(*) AS n FROM "sales"')
        self.wait_until(self.dash.sql_page.pages.isVisible)
        titles = []
        self.in_dialog(
            lambda: self.result_menu("Export..."),
            lambda dialog: titles.append(dialog.radio_table.text()),
        )
        self.assertIn("SQL result", titles[0])
        self.in_dialog(
            lambda: self.result_menu("Print..."),
            lambda dialog: titles.append(dialog.document.toPlainText()),
        )
        self.assertIn("250", titles[1])

        self.controller.work_space.db.execute("DELETE FROM sales WHERE id > 100")
        self.result_menu("Reload")
        self.settle()
        self.assertEqual(self.shown(self.dash.sql_page.table_view).rows.iloc[0, 0], 100)
