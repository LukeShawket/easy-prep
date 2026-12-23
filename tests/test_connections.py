"""Connecting to databases outside the app: copying their tables, and using them live.

SQLite and DuckDB files are always tested. For the others, give the address of a server that
may be used: EASY_PREP_TEST_POSTGRES and EASY_PREP_TEST_MYSQL, as
user:password@host:port/database. The user must be allowed to make schemas and users there.
DuckDB's extensions are downloaded if needed.
"""

import importlib
import json
import os
import re
import socket
import sqlite3
import time
import unittest
from dataclasses import replace
from pathlib import Path
from unittest import mock

import duckdb
import keyring
from keyring.backend import KeyringBackend
from keyring.errors import NoKeyringError
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

from models.db_connection import DbConnection, ImportRequest, TableSelection, split_password
from models.db_engine import ATTACH, ENGINES
from models.workspace import WorkSpace
from services.db_connector import DbConnector
from services.driver_info import DriverInfo
from services.live_server import SYSTEM_SCHEMAS, AttachedServer, LiveServer, no_check, open_server
from services.password_store import PasswordStore
from services.server_driver import OdbcServerDriver, SqlAlchemyDriver, on_server
from services.server_errors import ConnectionFailed, PermissionDenied
from services.sql_completer import SQLCompleter
from services.sql_executor import SQLExecutor
from tests.clicks import ClickTestCase
from views.database_panel import NODE_ROLE
from views.password_dialog import PasswordDialog
from views.row_button import RowButton

EXTENSIONS = Path.home() / ".duckdb"  # before the tests get a home folder of their own
PASSWORD = "s3cret-pass"


class MemoryKeyring(KeyringBackend):
    priority = 1

    def __init__(self):
        self.saved = {}

    def set_password(self, service, name, password):
        self.saved[service, name] = password

    def get_password(self, service, name):
        return self.saved.get((service, name))

    def delete_password(self, service, name):
        del self.saved[service, name]


def has_extension(name: str) -> bool:
    try:
        AttachedServer.load_extension(duckdb.connect(), name)
    except ConnectionFailed:
        return False
    return True


class ConnectionsTestCase(ClickTestCase):
    def setUp(self):
        super().setUp()
        home = self.folder / "home"
        home.mkdir(exist_ok=True)
        if EXTENSIONS.exists():
            (home / ".duckdb").symlink_to(EXTENSIONS, target_is_directory=True)
        self.keyring = MemoryKeyring()
        old = keyring.get_keyring()
        keyring.set_keyring(self.keyring)
        self.addCleanup(keyring.set_keyring, old)
        self.connector = self.controller.connector

    def make_sqlite(self, tables: int = 3) -> Path:
        path = self.folder / "notes.db"
        with sqlite3.connect(path) as db:
            for number in range(tables):
                db.execute(f"CREATE TABLE t{number:02} (id INTEGER, word TEXT)")
                db.execute(f"INSERT INTO t{number:02} VALUES (1, 'a'), (2, 'b')")
            db.execute("CREATE VIEW firsts AS SELECT * FROM t00 WHERE id = 1")
        db.close()
        return path

    def in_window(self, act):
        self.in_dialog(lambda: self.click(self.bar.btn_connect_db), act)
        self.settle()

    def ready(self, window):
        self.wait_until(lambda: not window._is_busy)

    def tick(self, window, *names: str):
        self.tick_in(window.picker.list, *names)


class SelectionTest(unittest.TestCase):
    def test_limit_is_for_all_schemas_together(self):
        selection = TableSelection()
        selection.limit = 10
        for number in range(2):
            self.assertTrue(selection.pick(("a", f"t{number}")))
        for number in range(8):
            self.assertTrue(selection.pick(("b", f"t{number}")))
        self.assertTrue(selection.is_full)
        self.assertFalse(selection.pick(("a", "t9")))
        self.assertTrue(selection.pick(("a", "t0")))  # it is in there already
        selection.unpick(("b", "t0"))
        self.assertTrue(selection.pick(("a", "t9")))
        self.assertEqual(len(selection), 10)


@unittest.skipUnless(has_extension("sqlite"), "DuckDB's SQLite extension can't be downloaded")
class ConnectionsWindowTest(ConnectionsTestCase):
    def add_sqlite(self, window, name: str = "Notes", tables: int = 3):
        self.click(window.btn_new)
        window.form.name.setText(name)
        self.choose(window.form.kind, "SQLite")
        window.form.path.setText(str(self.make_sqlite(tables)))
        self.click(window.btn_test)
        self.ready(window)
        self.assertIn("It works", window.status.text())
        self.click(window.btn_save)
        self.ready(window)

    def test_from_a_new_connection_to_tables_in_the_workspace(self):
        self.open_sales()

        def act(window):
            self.assertFalse(window.btn_import.isVisible())
            self.add_sqlite(window)
            self.click(window.btn_connect)
            self.ready(window)
            self.assertFalse(window.btn_import.isEnabled())
            self.tick(window, "t01", "firsts")
            self.assertTrue(window.mode_copy.isChecked())
            self.assertEqual(window.picker.counter.text(), "Selected: 2")
            self.click(window.btn_import)

        self.in_window(act)
        self.assertCountEqual(self.table_names(), ["sales", "t01", "firsts"])
        self.assertEqual(self.message, "Imported 2 table(s) from Notes")
        # Nothing of the source stays behind in the workspace
        db = self.controller.work_space.db
        self.assertEqual(db.execute("SHOW DATABASES").fetchall(), [("default_db",)])

        def again(window):  # the connection is still open, and tables get another name
            self.assertTrue(window.btn_disconnect.isVisible())
            self.tick(window, "t01")
            self.click(window.btn_import)

        self.in_window(again)
        self.assertIn("t01_2", self.table_names())

    def test_from_home_into_a_new_database(self):
        def act(window):
            self.add_sqlite(window)
            self.click(window.btn_connect)
            self.ready(window)
            self.tick(window, "t00")
            self.click(window.btn_import)

        self.in_window(act)
        self.assertIs(self.window.stack.currentWidget(), self.dash)
        self.assertEqual(self.table_names(), ["t00"])
        self.assertEqual(self.shown().total_rows, 2)

    def test_the_limit_in_the_window(self):
        def act(window):
            self.add_sqlite(window, tables=12)
            self.click(window.btn_connect)
            self.ready(window)
            picker = window.picker
            self.click(window.mode_live)
            window.picker.search.setText("t0")  # what is searched for stays pickable
            shown = [i.text() for i in picker._items() if not i.isHidden()]
            self.assertEqual(shown, [f"t{n:02}" for n in range(10)])
            self.tick(window, *shown)
            picker.search.clear()
            self.assertEqual(picker.counter.text(), "Selected: 10 / 10")
            self.assertTrue(picker.notice.isVisible())
            can_tick = {i.text(): bool(i.flags() & Qt.ItemFlag.ItemIsEnabled) for i in picker._items()}
            self.assertEqual([n for n, on in can_tick.items() if not on], ["firsts", "t10", "t11"])
            self.tick(window, "t03")
            self.assertFalse(picker.notice.isVisible())
            self.tick(window, "t11")
            self.assertEqual(len(picker.selection), 10)
            self.click(window.mode_copy)  # any number can be copied
            self.tick(window, "t10", "firsts")
            self.assertTrue(window.btn_import.isEnabled())
            self.click(window.mode_live)
            self.assertIn("Untick 2", picker.notice.text())
            self.assertFalse(window.btn_import.isEnabled())

        self.in_window(act)

    def test_edit_and_remove(self):
        def act(window):
            self.add_sqlite(window)
            self.click(window.btn_edit)
            window.form.name.setText("Other")
            self.click(window.btn_save)
            self.ready(window)
            self.assertEqual([c.name for c in self.connector.connections], ["Other"])
            self.in_dialog(
                lambda: self.click(window.btn_remove), lambda dialog: self.click(dialog.btn_ok)
            )
            self.ready(window)
            self.assertEqual(self.connector.connections, [])
            self.assertEqual(window.pages.currentIndex(), 0)

        self.in_window(act)
        self.assertEqual(DbConnector().connections, [])

    def test_the_form_says_what_is_missing(self):
        def act(window):
            self.add_sqlite(window)
            self.click(window.btn_new)
            self.click(window.btn_save)
            self.assertIn("name", window.status.text())
            window.form.name.setText("notes")
            self.click(window.btn_save)
            self.assertIn("already is", window.status.text())
            self.click(window.btn_test)  # which needs no name
            self.assertIn("host", window.status.text())
            words = [w.text().lower() for w in window.findChildren(type(window.status))]
            self.assertFalse([word for word in words if "permission" in word])

        self.in_window(act)

    def test_a_file_that_is_no_database(self):
        text = self.folder / "text.db"
        text.write_text("not a database, but long enough to look at " * 20)
        for path, reason in ((text, "not a database"), (self.folder / "gone.db", "no file")):
            with self.subTest(reason), self.assertRaisesRegex(ConnectionFailed, reason):
                self.connector.test(DbConnection("x", "sqlite", path=str(path)))


@unittest.skipUnless(has_extension("sqlite"), "DuckDB's SQLite extension can't be downloaded")
class LiveTablesTest(ConnectionsTestCase):
    """The servers in the database panel, and tables that stay where they are."""

    def setUp(self):
        super().setUp()
        self.path = self.make_sqlite()
        self.source = DbConnection("Notes", "sqlite", path=str(self.path))
        self.connector.save(self.source)

    def on_source(self, sql: str) -> list:
        with sqlite3.connect(self.path) as db:
            rows = db.execute(sql).fetchall()
        db.close()
        return rows

    def nodes(self) -> list[str]:
        """What is at the top of the tree."""
        root = self.dash.db_panel.tree.invisibleRootItem()
        return [root.child(i).text(0) for i in range(root.childCount())]

    def add_live(self, *names: str):
        def act(window):
            self.click(window.mode_live)
            self.assertFalse(window.target.isVisible())
            self.tick(window, *names)
            self.click(window.btn_import)

        def start():
            self.tree_click("Notes")
            self.settle()

        self.in_dialog(start, act)
        self.settle()

    def test_a_click_in_the_panel_connects_and_offers_the_tables(self):
        self.open_sales()
        self.assertEqual(self.nodes(), ["default_db", "Servers"])
        self.add_live("t00", "firsts")
        self.assertEqual(self.shown().total_rows, 2)  # the first that was picked
        self.assertCountEqual(self.table_names(), ["sales"])  # nothing was copied
        self.assertEqual(self.tree_item("Notes").childCount(), 2)
        QTest.qWait(QApplication.doubleClickInterval() + 20)  # not a part of the click above
        self.tree_click("firsts", double=True)
        self.settle()
        self.assertEqual(self.shown().total_rows, 1)
        self.on_source("INSERT INTO t00 VALUES (3, 'c')")
        self.tree_menu("t00", "Open Data")
        self.settle()
        self.assertEqual(self.shown().total_rows, 3)

    def test_from_home_there_is_an_empty_database_above_the_server(self):
        self.controller.go_home()
        rows = [w for w in self.window.home_page.findChildren(RowButton) if w.isVisible()]
        self.in_dialog(
            lambda: (self.click(rows[0]), self.settle()), lambda window: self.click(window.btn_close)
        )
        self.settle()
        self.assertIs(self.window.stack.currentWidget(), self.dash)
        self.assertEqual(self.nodes(), ["default_db", "Servers"])
        self.assertTrue(self.controller.work_space.is_temp)
        self.controller.import_files([str(self.csv)])
        self.settle()
        self.assertEqual(self.table_names(), ["sales"])
        self.assertEqual(len(self.window.databases.items()), 1)

    def test_live_tables_in_every_view(self):
        self.open_sales()
        self.add_live("t00")
        self.assertFalse(self.shown().can_edit)
        self.controller.data.filter_rows("id = 2")
        self.settle()
        self.assertEqual(self.shown().total_rows, 1)
        self.open_tab("Schema")
        schema = self.shown(self.dash.schema_page.table_view).rows
        self.assertEqual(schema["Column"].tolist(), ["id", "word"])
        self.open_tab("SQL Editor")
        self.assertIn('"notes_live"."main"."t00"', self.dash.sql_editor.get_sql())
        self.run_sql(
            "SELECT s.city, t.word FROM sales s JOIN notes_live.main.t00 t USING (id) ORDER BY id"
        )
        rows = self.shown(self.dash.sql_page.table_view).rows
        self.assertEqual(rows.values.tolist(), [["Rome", "a"], ["Oslo", "b"]])
        self.choose_tool("Data Validation")
        self.assertEqual(len(self.run_tool()), 2)
        names = [i.insert_text for i in SQLCompleter.suggest("SELECT * FROM t0", 16, self.controller._schema).items]
        self.assertIn("notes_live.main.t00", names)

    def test_changes_go_to_the_server(self):
        self.open_sales()
        self.add_live("t00", "t01")
        self.run_sql("DELETE FROM notes_live.main.t00 WHERE id = 1")
        self.assertEqual(self.on_source("SELECT * FROM t00"), [(2, "b")])
        self.assertEqual(self.shown().total_rows, 1)  # the data view knows of it
        self.run_sql("DROP TABLE notes_live.main.t01")
        self.assertEqual(self.tree_item("Notes").childCount(), 1)

    def test_a_table_and_a_result_can_be_saved_there(self):
        self.open_sales()
        self.add_live("t00")

        def save(dialog):
            dialog.name_input.setText("Sales Copy")
            self.assertEqual(dialog.target.server.name, "Notes")
            self.click(self.button(dialog, "Save Sheet"))

        self.in_dialog(lambda: self.tree_menu("sales", "Copy to Server..."), save)
        self.settle()
        self.assertEqual(self.on_source("SELECT count(*) FROM sales_copy"), [(250,)])
        self.assertEqual(self.tree_item("Notes").childCount(), 2)
        self.run_sql("SELECT 42 AS answer")

        def save_result(dialog):
            self.choose(dialog.schema_combo, "Notes: main")
            dialog.name_input.setText("sales_copy")
            self.click(self.button(dialog, "Save Sheet"))
            self.assertIn("already exists on Notes", dialog.error_label.text())
            dialog.name_input.setText("answers")
            self.click(self.button(dialog, "Save Sheet"))

        self.in_dialog(lambda: self.click(self.dash.btn_save), save_result)
        self.settle()
        self.assertEqual(self.on_source("SELECT answer FROM answers"), [(42,)])

    def test_a_source_that_is_read_only(self):
        self.open_sales()
        with mock.patch("services.live_server.os.access", return_value=False):
            self.add_live("t00")
        self.assertIn("read-only", self.tree_item("Notes").data(0, NODE_ROLE).detail)
        self.run_sql("DELETE FROM notes_live.main.t00")
        self.assertIn('can only read from "Notes"', self.message)
        self.assertEqual(len(self.on_source("SELECT * FROM t00")), 2)
        self.assertEqual([t.server for t in self.controller._save_targets()], [None])

    def test_the_most_that_can_be_live(self):
        server = self.connector.connect(self.source)
        server.tables = [server.tables[0]._replace(name=f"x{n}") for n in range(12)]
        with mock.patch.object(type(server), "_columns", return_value=[]):
            server.add_live([("main", f"x{n}") for n in range(10)])
            server.add_live([("main", "x3")])  # it is in there already
            with self.assertRaisesRegex(ConnectionFailed, "At most 10"):
                server.add_live([("main", "x11")])
        self.assertEqual(server.room, 0)

    def test_removing_and_disconnecting(self):
        self.open_sales()
        self.add_live("t00", "t01")
        self.tree_menu("t00", "Remove from List")
        self.assertEqual(self.tree_item("Notes").childCount(), 1)
        self.tree_menu("t01", "Copy into Local Database")
        self.settle()
        self.assertIn("t01", self.table_names())
        self.tree_menu("Notes", "Disconnect")
        self.assertEqual(self.connector.servers, [])
        self.assertEqual(self.tree_item("Notes").childCount(), 0)
        self.assertEqual([n for n in self.controller.work_space.entries if "live" in n], [])
        self.assertEqual(len(self.on_source("SELECT * FROM t00")), 2)

    def test_a_transaction_of_the_user_survives(self):
        self.open_sales()
        self.add_live("t00")
        self.run_sql("BEGIN; CREATE TABLE precious (a INT)")
        self.run_sql("SELECT * FROM notes_live.main.t00")
        self.assertIn("transaction is still open", self.message)
        self.run_sql("COMMIT")
        self.assertIn("precious", self.table_names())
        self.run_sql("BEGIN; SELECT * FROM notes_live.main.t00")
        self.assertIn("COMMIT by itself", self.message)
        self.run_sql("USE notes_live; SELECT * FROM notes_live.main.t00")
        self.run_sql("SELECT count(*) FROM sales")
        self.assertEqual(self.shown(self.dash.sql_page.table_view).rows.iat[0, 0], 250)

    def test_a_server_that_is_gone_leaves_the_rest_alone(self):
        self.open_sales()
        self.add_live("t00")
        self.connector.server(self.source).db.close()
        self.tree_menu("t00", "Open Data")
        self.settle()
        self.assertIn("Could not open", self.message)
        self.controller.refresh_catalog()
        self.tree_menu("sales", "Open Data")
        self.assertEqual(self.shown().total_rows, 250)

    def test_a_password_is_asked_for_if_it_was_not_remembered(self):
        shop = DbConnection("Shop", "postgres", "127.0.0.1", 1, "d", "u", remember=False)
        self.connector.save(shop)
        self.open_sales()

        def act(dialog):
            self.assertIsInstance(dialog, PasswordDialog)
            dialog.password.setText(PASSWORD)
            self.click(dialog.btn_connect)

        with (
            mock.patch.object(self.connector, "connect", side_effect=ConnectionFailed("no")) as connect,
            mock.patch("controllers.app_controller.MessageDialog.show_message") as message,
        ):
            self.in_dialog(lambda: self.tree_click("Shop"), act)
            self.settle()
        connect.assert_called_once_with(shop, PASSWORD)
        message.assert_called_once()

    def test_a_duckdb_file(self):
        path = self.folder / "other.duckdb"
        with duckdb.connect(str(path)) as db:
            db.execute("CREATE TABLE t AS SELECT 5 AS five")
        server = open_server(DbConnection("Other", "duckdb", path=str(path)), "other_live", "")
        self.addCleanup(server.close)
        server.add_live([("main", "t")])
        with duckdb.connect() as db:
            for _ in range(2):
                with server.attached_to(db):
                    db.execute("INSERT INTO other_live.main.t VALUES (6)")
                self.assertEqual(server.db.execute("DESCRIBE other_live.main.t").fetchall()[0][0], "five")


class EnginesTest(ConnectionsTestCase):
    def test_every_kind_has_a_form(self):
        def act(window):
            self.click(window.btn_new)
            form = window.form
            for kind, engine in ENGINES.items():
                with self.subTest(kind):
                    self.choose(form.kind, engine.label)
                    shown = [f for f, (_, widget) in form._rows.items() if widget.isVisible()]
                    self.assertCountEqual(shown, engine.fields)
                    self.assertEqual(form.remember.isVisible(), "password" in engine.fields)
                    self.assertTrue(form.error())

        self.in_window(act)

    def test_a_missing_driver_is_explained_instead_of_crashing(self):
        def act(window):
            self.click(window.btn_new)
            form = window.form
            for kind in ("mssql", "oracle", "snowflake", "informix", "odbc", "uri"):
                self.choose(form.kind, ENGINES[kind].label)
                self.assertTrue(form.driver_hint.isVisible(), kind)
                self.click(form.btn_copy)
                self.assertIn("-m pip install", QApplication.clipboard().text())
            self.choose(form.kind, "PostgreSQL")
            self.assertFalse(form.driver_hint.isVisible())

        with mock.patch.object(DriverInfo, "has_module", return_value=False):
            self.in_window(act)
            for kind, engine in ENGINES.items():
                if engine.access != ATTACH:
                    with self.assertRaisesRegex(ConnectionFailed, "isn't installed"):
                        self.connector.test(DbConnection("x", kind, "h", 1, "d", "u"), "")

    @unittest.skipUnless(DriverInfo.has_module("sqlalchemy"), "SQLAlchemy isn't installed")
    def test_addresses_of_the_drivers(self):
        driver = SqlAlchemyDriver.__new__(SqlAlchemyDriver)
        driver._sa = importlib.import_module("sqlalchemy")
        for connection, address in (
            (
                DbConnection("x", "oracle", "h", 1521, "FREE", "u"),
                "oracle+oracledb://u:p%40ss@h:1521?service_name=FREE",
            ),
            (
                DbConnection("x", "snowflake", "acc", 0, "D", "u", options="warehouse=W; role=R"),
                "snowflake://u:p%40ss@acc/D?role=R&warehouse=W",
            ),
            (DbConnection("x", "mssql", "h", 1433, "D", "u"), "mssql+pymssql://u:p%40ss@h:1433/D"),
        ):
            with mock.patch.object(DriverInfo, "sql_server_driver", return_value=""):
                url = driver._url(connection, "p@ss")
            self.assertEqual(url.render_as_string(hide_password=False), address)
        informix = DbConnection("x", "informix", "h", 9088, "D", "u", options="server=ol")
        self.assertEqual(
            OdbcServerDriver._text(informix, "p}w"),
            "DRIVER={IBM INFORMIX ODBC DRIVER};HOST=h;SERVICE=9088;DATABASE=D;PROTOCOL=onsoctcp;"
            "SERVER=ol;UID=u;PWD={p}}w}",
        )

    def test_statements_for_the_server(self):
        quote = lambda name: name if name.islower() else f"[{name}]"  # noqa: E731
        for sql, there in (
            ('DELETE FROM "a_live"."dbo"."My Table"', "DELETE FROM dbo.[My Table]"),
            ("UPDATE a_live .dbo.t SET x = 'a_live.b' -- a_live.c", "UPDATE dbo.t SET x = 'a_live.b' -- a_live.c"),
            ("INSERT INTO A_LIVE.dbo.t SELECT a_live.dbo.s.b FROM a_live.dbo.s", "INSERT INTO dbo.t SELECT dbo.s.b FROM dbo.s"),
        ):  # fmt: skip
            self.assertEqual(on_server(sql, "a_live", quote), there)


class PasswordTest(ConnectionsTestCase):
    def test_passwords_only_go_to_the_system(self):
        connection = DbConnection("Shop", "postgres", "localhost", 5432, "shop", "me")
        self.assertTrue(self.connector.save(connection, PASSWORD))
        self.assertEqual(list(self.keyring.saved.values()), [PASSWORD])
        for path in (self.folder / "home" / ".easyprep").rglob("*"):
            self.assertNotIn(PASSWORD.encode(), path.read_bytes() if path.is_file() else b"")
        self.assertEqual(DbConnector().connections, [connection])
        self.connector.save(connection)  # without a new one, it stays
        self.assertEqual(self.connector.passwords.get(connection.id), PASSWORD)
        self.connector.remove(connection)
        self.assertEqual(self.keyring.saved, {})

    def test_without_a_password_store_it_is_kept_in_memory(self):
        with mock.patch.object(MemoryKeyring, "set_password", side_effect=NoKeyringError):
            store = PasswordStore()
            self.assertFalse(store.save("a", PASSWORD))
        self.assertEqual(store.get("a"), PASSWORD)
        self.assertEqual(PasswordStore().get("a"), "")

    def test_a_password_that_is_not_to_be_remembered(self):
        connection = DbConnection("Shop", "postgres", "localhost", 5432, "shop", "me", remember=False)
        self.connector.save(connection, PASSWORD)
        self.assertEqual(self.keyring.saved, {})
        self.assertFalse(self.connector.needs_password(connection))  # until the app closes
        later = DbConnector()
        self.assertTrue(later.needs_password(later.connections[0]))
        self.connector.save(replace(connection, remember=True))
        self.assertEqual(list(self.keyring.saved.values()), [PASSWORD])
        self.connector.save(connection)
        self.assertEqual(self.keyring.saved, {})
        self.assertEqual(self.connector.passwords.get(connection.id), PASSWORD)

    def test_passwords_of_the_app_under_its_old_name(self):
        self.keyring.saved["Easy Prep", "a"] = PASSWORD
        self.assertEqual(PasswordStore().get("a"), PASSWORD)
        PasswordStore().delete("a")
        self.assertEqual(self.keyring.saved, {})

    def test_passwords_in_addresses_never_reach_the_file(self):
        for url, rest in (
            (f"trino://me:{PASSWORD}@host/db?a=1", "trino://me@host/db?a=1"),
            (f"DRIVER={{X}};SERVER=a;PWD={PASSWORD};UID=me", "DRIVER={X};SERVER=a;UID=me"),
            ("DSN=a;Password={a;b}}c}", "DSN=a"),
            ("sqlite:////tmp/a.db", "sqlite:////tmp/a.db"),
        ):
            with self.subTest(url):
                found, password = split_password(url)
                self.assertEqual(found, rest)
                self.assertEqual(password, {"DSN=a": "a;b}c", "sqlite:////tmp/a.db": ""}.get(rest, PASSWORD))
                self.assertFalse(DbConnection("x", "uri", url=found).has_visible_secret)
        for connection in (
            DbConnection("x", "uri", url=f"mssql://h/d?password={PASSWORD}"),
            DbConnection("x", "uri", url=f"mssql+pyodbc:///?odbc_connect=UID%3Dme%3BPWD%3D{PASSWORD}"),
            DbConnection("x", "mssql", "h", 1, "d", options=f"PWD={PASSWORD}"),
        ):
            with self.assertRaisesRegex(ConnectionFailed, "field for it"):
                self.connector.save(connection)
        self.assertFalse(self.connector.path.exists())

    def test_connections_of_older_versions(self):
        path = self.folder / "c.json"
        saved = {
            "name": "Shop", "kind": "postgres", "host": "h", "port": 1, "database": "d",
            "user": "u", "path": "", "id": "1",
        }  # fmt: skip
        path.write_text(json.dumps({"connections": [saved]}))
        (connection,) = DbConnector(path).connections
        self.assertEqual((connection.name, connection.remember), ("Shop", True))

    def test_damaged_file(self):
        path = self.folder / "c.json"
        for text in ("", "[]", '{"connections": 5}', '{"connections": [1, {"id": "x"}]}'):
            path.write_text(text)
            self.assertEqual(DbConnector(path).connections, [])


@unittest.skipUnless(has_extension("postgres"), "DuckDB's extension can't be downloaded")
class SlowServerTest(ConnectionsTestCase):
    def test_a_server_that_never_answers_does_not_freeze_the_window(self):
        server = socket.create_server(("127.0.0.1", 0))
        self.addCleanup(server.close)
        port = server.getsockname()[1]
        self.connector.save(DbConnection("Slow", "postgres", "127.0.0.1", port, "d", "u"), PASSWORD)

        def act(window):
            beats = [time.monotonic()]
            timer = QTimer()
            timer.timeout.connect(lambda: beats.append(time.monotonic()))
            timer.start(10)
            self.click(window.btn_connect)
            self.assertTrue(window.spinner.isVisible())
            self.ready(window)
            timer.stop()
            self.assertLess(max(b - a for a, b in zip(beats, beats[1:])), 0.5)
            self.assertIn("timeout", window.status.text())
            self.assertNotIn(PASSWORD, window.status.text())
            self.assertTrue(window.btn_connect.isVisible())

        with mock.patch.object(AttachedServer, "TIMEOUT", 2):
            self.in_window(act)

    def test_closing_the_window_while_it_connects(self):
        server = socket.create_server(("127.0.0.1", 0))
        self.addCleanup(server.close)
        port = server.getsockname()[1]
        self.connector.save(DbConnection("Slow", "postgres", "127.0.0.1", port, "d", "u"), "")
        with mock.patch.object(AttachedServer, "TIMEOUT", 2):
            self.in_window(lambda w: (self.click(w.btn_connect), self.click(w.btn_close)))
            self.controller.worker.wait(20_000)
            self.settle()


class ServerTests:
    """The same for every kind of server. It gets the schemas ep_one and ep_two."""

    KIND = VARIABLE = ""

    def setUp(self):
        super().setUp()
        parts = re.fullmatch(r"(.+?):(.*)@(.+):(\d+)/(.+)", os.environ[self.VARIABLE]).groups()
        user, self.password, host, port, database = parts
        self.server = DbConnection("Server", self.KIND, host, int(port), database, user)
        self.connector.save(self.server, self.password)
        self.drop_schemas()
        self.addCleanup(self.drop_schemas)
        for schema, count in (("ep_one", 3), ("ep_two", 12)):
            self.on_server(f"CREATE SCHEMA {schema}")
            for number in range(count):
                self.on_server(
                    f"CREATE TABLE {schema}.t{number:02} AS SELECT {number} AS n, '{schema}' AS s"
                )
        self.on_server("CREATE VIEW ep_one.seen AS SELECT * FROM ep_one.t01")

    def drop_schemas(self):
        cascade = " CASCADE" if self.KIND == "postgres" else ""
        for schema in ("ep_one", "ep_two"):
            self.on_server(f"DROP SCHEMA IF EXISTS {schema}{cascade}")

    def on_server(self, sql: str):
        """Run a statement in the server's own SQL."""
        s = self.server
        with duckdb.connect() as db:
            db.execute(f"LOAD {self.KIND}")
            db.execute(
                f"CREATE SECRET s (TYPE {self.KIND}, HOST '{s.host}', PORT {s.port}, "
                f"USER '{s.user}', PASSWORD '{self.password}', DATABASE '{s.database}')"
            )
            db.execute(f"ATTACH '' AS server (TYPE {self.KIND}, SECRET s)")
            db.execute(f"CALL {self.KIND}_execute('server', ?)", [sql])

    def test_pick_across_schemas_and_import(self):
        self.open_sales()

        def act(window):
            self.click(window.btn_connect)
            self.ready(window)
            combo = window.picker.schema_combo
            schemas = [combo.itemText(i).lower() for i in range(combo.count())]
            self.assertLessEqual({"ep_one", "ep_two"}, set(schemas))
            self.assertFalse(set(schemas) & set(SYSTEM_SCHEMAS))
            self.choose(combo, "ep_one")
            self.tick(window, "t00", "seen")
            self.choose(combo, "ep_two")
            self.assertEqual(window.picker.counter.text(), "Selected: 2")
            self.tick(window, *(f"t{n:02}" for n in range(8)))
            self.assertEqual(window.picker.counter.text(), "Selected: 10")
            self.choose(combo, "ep_one")
            ticked = [
                i.text() for i in window.picker._items() if i.checkState() == Qt.CheckState.Checked
            ]
            self.assertCountEqual(ticked, ["t00", "seen"])
            self.click(window.btn_import)

        self.in_window(act)
        work_space = self.controller.work_space
        self.assertEqual(work_space.schemas(), ["main", "ep_one", "ep_two"])
        self.assertEqual(len(work_space.tables()), 11)
        self.assertEqual(
            work_space.db.execute("SELECT n, s FROM ep_two.t07").fetchall(), [(7, "ep_two")]
        )

    def connect(self, connection=None, password=None) -> LiveServer:
        server = open_server(
            connection or self.server, "srv_live", self.password if password is None else password
        )
        self.addCleanup(server.close)
        return server

    def test_into_one_local_schema(self):
        work_space = WorkSpace()
        work_space.create_temporary()
        self.addCleanup(work_space.cleanup)
        tables = (("ep_one", "t00"), ("ep_two", "t00"), ("ep_two", "gone"))
        request = ImportRequest(self.server, tables, "main")
        added, problems = work_space.import_live(self.connect(), request, no_check)
        self.assertEqual(added, ["t00", "t00_2"])
        self.assertEqual(len(problems), 1)
        self.assertIn("ep_two.gone", problems[0])

    def test_an_account_that_may_write(self):
        self.check_writing(self.connect())

    def test_the_same_through_a_python_driver(self):
        driver = {"postgres": "postgresql+psycopg2", "mysql": "mysql+pymysql"}[self.KIND]
        s = self.server
        connection = DbConnection(
            "Url", "uri", url=f"{driver}://{s.user}@{s.host}:{s.port}/{s.database}"
        )
        try:
            server = self.connect(connection)
        except ConnectionFailed as e:
            self.skipTest(str(e))
        self.check_writing(server)

    def check_writing(self, server: LiveServer):
        self.assertTrue(server.can_write)
        with duckdb.connect() as db:
            db.execute(
                "CREATE TABLE mine AS SELECT 7::INTEGER AS id, 'é' AS word, sum(3) AS total, "
                "1.25::DECIMAL(9,2) AS price, TIMESTAMP '2026-01-02 03:04:05' AS at"
            )
            server.save(db, "mine", "ep_one", "saved")
            with self.assertRaises(ConnectionFailed):  # it never replaces a table
                server.save(db, "mine", "ep_one", "saved")
            server.reload()
            server.add_live([("ep_one", "saved")])
            sql = (
                "INSERT INTO srv_live.ep_one.saved SELECT 8, 'b', 1, 2, NULL;"
                "UPDATE \"srv_live\".\"ep_one\".\"saved\" SET word = 'srv_live.x' WHERE id = 7;"
                "SELECT id, word, total::INT AS total, price FROM srv_live.ep_one.saved ORDER BY id"
            )
            with server.attached_to(db, sql):
                run_there = lambda statement: server.run_there(db, statement, no_check)  # noqa: E731
                outcome = SQLExecutor.execute(db, sql, run_elsewhere=run_there)
            self.assertEqual(outcome.affected, 2)
            self.assertEqual(outcome.frame["word"].tolist(), ["srv_live.x", "b"])
            self.assertEqual(outcome.frame["total"].tolist(), [3, 1])
            self.assertEqual(db.execute("SHOW DATABASES").fetchall(), [("memory",)])

    def make_reader(self) -> DbConnection:
        password = "reader-pass"
        if self.KIND == "postgres":
            self.on_server("DROP ROLE IF EXISTS ep_reader")
            self.on_server(f"CREATE ROLE ep_reader LOGIN PASSWORD '{password}'")
            self.on_server("GRANT USAGE ON SCHEMA ep_one TO ep_reader")
            self.on_server("GRANT SELECT ON ALL TABLES IN SCHEMA ep_one TO ep_reader")
            self.addCleanup(self.on_server, "DROP ROLE ep_reader")
            self.addCleanup(self.on_server, "REVOKE ALL ON ALL TABLES IN SCHEMA ep_one FROM ep_reader")
            self.addCleanup(self.on_server, "REVOKE ALL ON SCHEMA ep_one FROM ep_reader")
        else:
            self.on_server("DROP USER IF EXISTS ep_reader")
            self.on_server(f"CREATE USER ep_reader IDENTIFIED BY '{password}'")
            self.on_server("GRANT SELECT ON ep_one.* TO ep_reader")
            self.addCleanup(self.on_server, "DROP USER ep_reader")
        database = self.server.database if self.KIND == "postgres" else "ep_one"
        return replace(self.server, id="reader", user="ep_reader", database=database)

    def test_an_account_that_may_only_read(self):
        server = self.connect(self.make_reader(), "reader-pass")
        self.assertFalse(server.can_write)
        self.assertEqual(server.schemas, [])
        with duckdb.connect() as db:
            db.execute("CREATE TABLE mine AS SELECT 1 AS a")
            with self.assertRaisesRegex(PermissionDenied, "can only read"):
                server.save(db, "mine", "ep_one", "saved")
            for sql in ("DELETE FROM srv_live.ep_one.t00", "DROP TABLE srv_live.ep_one.t00"):
                with self.subTest(sql), self.assertRaisesRegex(PermissionDenied, "can only read"):
                    with server.attached_to(db):
                        db.execute(sql)
            with server.attached_to(db):
                self.assertEqual(
                    db.execute("SELECT n FROM srv_live.ep_one.t00").fetchall(), [(0,)]
                )

    def test_a_wrong_password_is_not_shown(self):
        with self.assertRaises(ConnectionFailed) as caught:
            self.connector.test(self.server, PASSWORD)
        self.assertNotIn(PASSWORD, str(caught.exception))
        self.assertTrue(caught.exception.__suppress_context__)  # nor in the log


@unittest.skipUnless(os.environ.get("EASY_PREP_TEST_POSTGRES"), "no PostgreSQL server given")
class PostgresTest(ServerTests, ConnectionsTestCase):
    KIND, VARIABLE = "postgres", "EASY_PREP_TEST_POSTGRES"


@unittest.skipUnless(os.environ.get("EASY_PREP_TEST_MYSQL"), "no MySQL server given")
class MysqlTest(ServerTests, ConnectionsTestCase):
    KIND, VARIABLE = "mysql", "EASY_PREP_TEST_MYSQL"
