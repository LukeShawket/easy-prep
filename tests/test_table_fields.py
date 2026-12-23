"""Plugins whose form asks for other tables, and what they can do with those."""

import re
import sqlite3
import sys
import unittest
from pathlib import Path
from unittest import mock

from models.db_connection import DbConnection
from services import plugin_loader
from services.plugin_process import PluginProcess
from services.plugin_runner import PluginRunner
from services.plugin_schema import PluginSchema, SchemaError
from tests.clicks import ClickTestCase
from tests.test_connections import ConnectionsTestCase, has_extension
from views.table_fields import TablesInput

README = Path(__file__).resolve().parent.parent / "README.md"
STACK = """
import pandas as pd

class Stack:
    b_name = title = "Stack"
    input_schema = [{"id": "more", "type": "multiselect", "label": "More", "options": "tables"}]

    def start_app(self, df=None, db=None):
        return pd.DataFrame({"name": list(self.tables), "rows": [len(t) for t in self.tables.values()]})
"""


def example() -> str:
    """The plugin in the README, so that what it promises is what works."""
    return next(
        code
        for code in re.findall(r"```python\n(.*?)```", README.read_text(encoding="utf-8"), re.S)
        if "class AddFromTable" in code
    )


class TableFieldsTestCase(ClickTestCase):
    def setUp(self):
        super().setUp()
        self.apps = self.folder / "table_apps"
        self.apps.mkdir()
        for patch in (
            mock.patch.object(plugin_loader, "APPS_DIR", self.apps),
            mock.patch.object(sys, "path", [str(self.folder), *sys.path]),
            mock.patch.dict(sys.modules),
        ):
            patch.start()
            self.addCleanup(patch.stop)
        self.controller.apps = []
        for name, code in (("add_from", example()), ("stack", STACK)):
            path = self.apps / f"{name}.py"
            path.write_text(code, encoding="utf-8")
            self.controller.apps.append(plugin_loader.load_plugin(path))
        self.controller._show_actions()
        self.open_sales()
        db = self.controller.work_space.db
        db.execute("CREATE TABLE places AS SELECT * FROM (VALUES ('Rome', 'Italy'), ('Oslo', 'Norway')) t(town, land)")
        db.execute("CREATE SCHEMA hr")
        db.execute("CREATE TABLE hr.people AS SELECT 1 AS id, 'Ann' AS name")
        db.execute("CREATE VIEW cheap AS SELECT * FROM sales WHERE price < 10")
        self.controller.refresh_catalog()

    def pick(self, field_id: str, database: str, schema: str, *tables: str):
        """Go through the dropdowns for the database and schema, to one or more tables."""
        field = self.field(field_id)
        self.choose(field.database, database)
        self.choose(field.schema, schema)
        if isinstance(field, TablesInput):
            self.tick_in(field.input.list, *tables)
        else:
            self.choose(field.input, *tables)

    def offered(self, field_id: str) -> list[str]:
        return [option.value for option in self.field(field_id).field.options]


class TableFieldsTest(TableFieldsTestCase):
    def test_the_example_in_the_readme(self):
        self.choose_tool("Add From Another Table")
        self.assertCountEqual(self.offered("other"), ["sales", "places", "hr.people", "cheap"])
        self.assertNotEqual(self.field("other").value(), "sales")  # that one is open already
        self.pick("other", "default_db", "hr", "people")
        self.assertEqual(self.offered("other_key"), ["id", "name"])
        self.pick("other", "default_db", "main", "places")
        self.assertEqual(self.offered("other_key"), ["town", "land"])
        self.assertEqual(self.offered("key"), ["id", "city", "price"])
        self.choose(self.field("key").input, "city")
        rows = self.run_tool()
        self.assertEqual(rows["land"].iloc[:2].tolist(), ["Italy", "Norway"])
        self.assertTrue(rows["land"].isna().iloc[2])

    def test_several_tables(self):
        self.choose_tool("Stack")
        self.pick("more", "default_db", "main", "places", "cheap")
        self.pick("more", "default_db", "hr", "people")
        self.assertIn("places", self.field("more").summary.full_text())
        self.assertEqual(
            sorted(self.run_tool().values.tolist()), [["cheap", 4], ["hr.people", 1], ["places", 2]]
        )

    def test_tables_of_another_open_database(self):
        first = self.window.databases.items()[0][0]
        self.controller.open_temp_database()
        self.controller.work_space.db.execute("CREATE TABLE sales AS SELECT 1 AS id")
        self.controller.select_database(first)
        self.choose_tool("Stack")
        self.pick("more", "default_db", "main", "sales")
        self.pick("more", "default_db_2", "main", "sales")
        self.choose(self.field("more").database, "default_db")
        self.tick_in(self.field("more").input.list, "sales")  # untick only this one
        self.tick_in(self.field("more").input.list, "sales")
        self.assertEqual(
            sorted(self.run_tool().values.tolist()), [["default_db_2.main.sales", 1], ["sales", 250]]
        )

    def test_a_large_table_goes_to_the_process_too(self):
        self.controller.work_space.db.execute("CREATE TABLE big AS SELECT range AS id FROM range(60000)")
        self.controller.refresh_catalog()
        self.choose_tool("Stack")
        self.pick("more", "default_db", "main", "big", "places")
        run = PluginProcess.run
        with mock.patch.object(PluginProcess, "run", autospec=True, side_effect=run) as started:
            rows = self.run_tool()
        started.assert_called_once()
        self.assertEqual(sorted(rows.values.tolist()), [["big", 60000], ["places", 2]])

    def test_the_form_follows_the_tables_and_keeps_what_is_filled_in(self):
        self.choose_tool("Add From Another Table")
        self.pick("other", "default_db", "main", "places")
        self.choose(self.field("other_key").input, "land")
        self.controller.work_space.db.execute("CREATE TABLE fresh (a INT)")
        self.controller.refresh_catalog()
        self.assertIn("fresh", self.offered("other"))
        self.assertEqual((self.field("other").value(), self.field("other_key").value()), ("places", "land"))

    def test_reloading_after_a_table_is_gone(self):
        self.choose_tool("Stack")
        self.pick("more", "default_db", "main", "places")
        self.run_tool()
        self.controller.work_space.db.execute("DROP TABLE places")
        self.controller.refresh_catalog()
        self.controller.tool_result.reload()
        self.settle()
        self.assertIn('"places" is no longer there', self.message)

    def test_an_excel_sheet_that_is_not_loaded_yet(self):
        import pandas as pd

        path = self.folder / "book.xlsx"
        pd.DataFrame({"n": range(300)}).to_excel(path, index=False)
        self.controller.import_files([str(path)])
        self.settle()
        name = next(n for n in self.controller.work_space.pending_names())
        self.choose_tool("Stack")
        self.pick("more", "default_db", "main", name)
        self.assertEqual(self.run_tool().values.tolist(), [[name, 300]])

    def test_plugins_without_such_a_field_keep_their_own_attribute(self):
        class Old:
            input_schema = []
            tables = "mine"

        plugin = Old()
        PluginSchema.pass_values(plugin, {}, None)
        self.assertEqual(plugin.tables, "mine")
        self.assertIsNone(PluginSchema.picked_tables(plugin, {}))
        self.assertFalse(PluginRunner.uses_database(self.controller.apps[0]))

    def test_mistakes_in_a_form_are_explained(self):
        for fields, reason in (
            ([{"id": "a", "type": "text", "options": "tables"}], "select or multiselect"),
            ([{"id": "a", "type": "select", "options": "columns", "table": "b"}], "takes its columns"),
            ([{"id": "a", "type": "select", "options": "table"}], '"tables"'),
        ):
            with self.subTest(reason), self.assertRaisesRegex(SchemaError, reason):
                PluginSchema.read(type("P", (), {"input_schema": fields})())


@unittest.skipUnless(has_extension("sqlite"), "DuckDB's SQLite extension can't be downloaded")
class LiveTableFieldsTest(TableFieldsTestCase, ConnectionsTestCase):
    def test_a_live_table_with_the_rows_it_has_now(self):
        path = self.make_sqlite()
        source = DbConnection("Notes", "sqlite", path=str(path))
        self.controller.connector.save(source)
        self.controller.connector.connect(source).add_live([("main", "t00")])
        self.controller.refresh_catalog()
        self.choose_tool("Add From Another Table")
        self.pick("other", "Notes", "main", "t00")
        self.assertEqual(self.offered("other_key"), ["id", "word"])
        with sqlite3.connect(path) as db:
            db.execute("INSERT INTO t00 VALUES (3, 'new')")
        db.close()
        self.assertEqual(self.run_tool()["word"].iloc[:3].tolist(), ["a", "b", "new"])
        self.choose_tool("Stack")  # from two databases at once
        self.pick("more", "Notes", "main", "t00")
        self.pick("more", "default_db", "hr", "people")
        self.assertEqual(
            sorted(self.run_tool().values.tolist()), [["hr.people", 1], ["notes_live.main.t00", 3]]
        )
