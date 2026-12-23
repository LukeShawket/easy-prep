"""Connecting to databases outside the app, and importing tables from them.

SQLite is always tested. For the others, give the address of a server that may be used:
EASY_PREP_TEST_POSTGRES and EASY_PREP_TEST_MYSQL, as user:password@host:port/database. The
user must be allowed to make schemas there. DuckDB's extensions are downloaded if needed.
"""

import os
import re
import socket
import sqlite3
import time
import unittest
from pathlib import Path
from unittest import mock

import duckdb
import keyring
from keyring.backend import KeyringBackend
from keyring.errors import NoKeyringError
from PyQt6.QtCore import Qt, QTimer

from models.db_connection import DbConnection, ImportRequest, TableSelection
from models.workspace import WorkSpace
from services.db_connector import ConnectionFailed, DbConnector
from services.password_store import PasswordStore
from tests.clicks import ClickTestCase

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
        DbConnector._load_extension(duckdb.connect(), name)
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
            self.assertEqual(window.picker.counter.text(), "Selected: 2 / 10")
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

    def test_the_source_can_not_be_changed(self):
        source = DbConnection("n", "sqlite", path=str(self.make_sqlite()))
        with duckdb.connect() as db, self.connector.attached_to(db, source) as name:
            for sql in (f"DELETE FROM {name}.t00", f"CREATE TABLE {name}.x (a INT)"):
                with self.assertRaisesRegex(duckdb.Error, "read-only"):
                    db.execute(sql)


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

        with mock.patch.object(DbConnector, "TIMEOUT", 2):
            self.in_window(act)

    def test_closing_the_window_while_it_connects(self):
        server = socket.create_server(("127.0.0.1", 0))
        self.addCleanup(server.close)
        port = server.getsockname()[1]
        self.connector.save(DbConnection("Slow", "postgres", "127.0.0.1", port, "d", "u"), "")
        with mock.patch.object(DbConnector, "TIMEOUT", 2):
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
        """Change the server, which the app itself can't."""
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
            self.assertFalse(set(schemas) & set(DbConnector._SYSTEM_SCHEMAS))
            self.choose(combo, "ep_one")
            self.tick(window, "t00", "seen")
            self.choose(combo, "ep_two")
            self.assertEqual(window.picker.counter.text(), "Selected: 2 / 10")
            self.tick(window, *(f"t{n:02}" for n in range(8)))
            self.assertEqual(window.picker.counter.text(), "Selected: 10 / 10")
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

    def test_into_one_local_schema(self):
        work_space = WorkSpace()
        work_space.create_temporary()
        self.addCleanup(work_space.cleanup)
        tables = (("ep_one", "t00"), ("ep_two", "t00"), ("ep_two", "gone"))
        request = ImportRequest(self.server, tables, "main")
        added, problems = work_space.import_live(self.connector, request, lambda: None)
        self.assertEqual(added, ["t00", "t00_2"])
        self.assertEqual(len(problems), 1)
        self.assertIn("ep_two.gone", problems[0])

    def test_always_read_only(self):
        with duckdb.connect() as db, self.connector.attached_to(db, self.server) as name:
            for sql in (
                f"DELETE FROM {name}.ep_one.t00",
                f"DROP TABLE {name}.ep_one.t00",
                f"CALL {self.KIND}_execute('{name}', 'DELETE FROM ep_one.t00')",
            ):
                with self.subTest(sql), self.assertRaisesRegex(duckdb.Error, "(?i)read.only"):
                    db.execute(sql)
            self.assertEqual(db.execute(f"SELECT n FROM {name}.ep_one.t00").fetchall(), [(0,)])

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
