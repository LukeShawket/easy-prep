"""Schemas of a database: in the tree, for new tables, and out of the way for imports."""

from unittest import mock

import duckdb

from models.catalog import Relation
from tests.clicks import ClickTestCase
from views.database_panel import NODE_ROLE


class SchemasTest(ClickTestCase):
    def setUp(self):
        super().setUp()
        self.open_sales()
        self.work_space = self.controller.work_space
        self.name = self.work_space.db_name

    def paths(self, kind: str) -> list[tuple]:
        return [p for p, item in self.dash.db_panel._walk() if item.data(0, NODE_ROLE).kind == kind]

    def new_schema(self, node: str, kind: str, name: str):
        def fill_in(dialog):
            dialog.name_input.setText(name)
            self.click(self.button(dialog, "Create"))

        self.in_dialog(lambda: self.tree_menu(node, "New Schema...", kind=kind), fill_in)

    def save(self, name: str, schema: str | None = None):
        """Save what is on screen, in the schema that is offered first or in another one."""

        def fill_in(dialog):
            self.assertEqual(dialog.target.schema, "main")
            dialog.name_input.setText(name)
            if schema:
                self.choose(dialog.schema_combo, schema)
            self.click(self.button(dialog, "Save Sheet"))

        self.in_dialog(lambda: self.click(self.dash.btn_save), fill_in)
        self.settle()

    def test_tree_has_database_schema_and_folders(self):
        self.assertEqual(self.paths("table"), [(self.name, "main", "Tables", "sales")])
        self.assertEqual(self.paths("schema"), [(self.name, "main")])

    def test_new_schema_from_the_database_and_from_a_schema(self):
        self.new_schema(self.name, "database", "hr")
        self.new_schema("hr", "schema", "Old Stuff")
        self.assertEqual(self.work_space.schemas(), ["main", "Old Stuff", "hr"])
        self.assertIn((self.name, "hr"), self.paths("schema"))
        self.assertEqual(self.message, "Created schema Old Stuff")

    def test_names_that_can_not_be_used(self):
        self.new_schema(self.name, "database", "hr")
        for name in ("HR", "main", "a;b", "information_schema", "temp", self.name.upper()):
            with self.subTest(name):
                self.assertTrue(self.work_space.schema_name_error(name))
        self.assertEqual(self.work_space.schema_name_error("fine"), "")

    def test_save_goes_to_main_or_the_chosen_schema(self):
        self.new_schema(self.name, "database", "hr")
        self.run_sql('SELECT * FROM "sales" LIMIT 5')
        self.save("some")
        self.save("some", "hr")  # the same name is free there
        self.assertCountEqual(
            [(path[1], path[3]) for path in self.paths("table")],
            [("main", "sales"), ("main", "some"), ("hr", "some")],
        )
        self.assertIn('already exists in "hr"', self.work_space.saved_name_error("some", "hr"))

        self.controller.open_relation(Relation(self.name, "hr", "some"))
        self.assertEqual(self.shown().total_rows, 5)
        self.save("copy", "hr")  # from the data view, which then shows it
        self.assertEqual(self.work_space.current_sheet_name, "hr.copy")

    def test_save_the_result_of_a_tool_in_a_schema(self):
        self.new_schema(self.name, "database", "hr")
        self.choose_tool("Data Validation")
        self.run_tool()
        self.save("checked", "hr")
        self.assertIn(Relation(self.name, "hr", "checked"), self.work_space.tables())

    def test_imports_go_to_main_without_a_question(self):
        other = self.folder / "other.csv"
        other.write_text("a\n1\n")
        self.new_schema(self.name, "database", "hr")
        self.work_space.db.execute("USE hr")  # as the user's SQL may do
        with mock.patch("views.frameless_dialog.FramelessDialog.exec", side_effect=AssertionError):
            self.controller.import_files([str(other)])
            self.settle()
        self.assertIn((self.name, "main", "Tables", "other"), self.paths("table"))

    def test_a_saved_database_with_schemas(self):
        path = self.folder / "shop.duckdb"
        with duckdb.connect(str(path)) as db:
            db.execute("CREATE SCHEMA hr; CREATE TABLE hr.people AS SELECT 1 AS id")
        self.open(path)
        self.assertEqual(self.paths("table"), [("shop", "hr", "Tables", "people")])
        self.assertEqual(self.controller.work_space.current_sheet_name, "hr.people")

    def test_temporary_tables_are_listed_apart(self):
        self.run_sql("CREATE TEMP TABLE scratch AS SELECT 1 AS a")
        self.assertIn((self.name, "temp", "Tables", "scratch"), self.paths("table"))

    def test_the_tree_stays_as_the_user_left_it(self):
        self.new_schema(self.name, "database", "hr")
        self.tree_item("main", "schema").setExpanded(False)
        self.controller.refresh_catalog()
        self.assertFalse(self.tree_item("main", "schema").isExpanded())
        self.assertTrue(self.tree_item("hr", "schema").isExpanded())
