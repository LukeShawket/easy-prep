"""Tables whose header row was read as data, or the other way around."""

import datetime
import unittest
from unittest import mock

import pandas as pd

from models.header_choice import DEMOTE, KEEP, PROMOTE, guess
from tests.clicks import ClickTestCase
from views.header_dialog import HeaderDialog


class HeaderTest(ClickTestCase):
    def setUp(self):
        super().setUp()
        self.open_sales()

    def make(self, sql: str):
        self.controller.work_space.db.execute(f"CREATE TABLE t AS {sql}")
        self.controller.refresh_catalog()

    def answer(self, choice: str, table: str = "t", check=lambda dialog: None):
        def act(dialog):
            check(dialog)
            self.click(dialog.buttons[choice])
            self.preview = [
                dialog.table.horizontalHeaderItem(i).text() for i in range(dialog.table.columnCount())
            ]
            self.click(dialog.btn_ok)

        self.in_dialog(lambda: self.tree_menu(table, "Header Row..."), act)
        self.settle()

    def table(self, name: str = "t"):
        found = self.controller.work_space.db.execute(f'SELECT * FROM "{name}"')
        return [column[0] for column in found.description], found.fetchall()

    def test_names_that_were_read_as_data(self):
        self.make(
            "SELECT * FROM (VALUES ('id', 'day', 'zip', 'id', NULL), ('1', '2026-01-02', '01234', 'x', 'a'), "
            "('2', NULL, '55555', 'y', 'b')) v(column0, column1, column2, column3, column4)"
        )
        before = self.table()
        self.answer(PROMOTE, check=lambda d: self.assertEqual(d.choice, PROMOTE))  # as the names are made up
        names = ["id", "day", "zip", "id_2", "column4"]
        day = datetime.date(2026, 1, 2)
        after = (names, [(1, day, "01234", "x", "a"), (2, None, "55555", "y", "b")])
        self.assertEqual((self.preview, self.table()), (names, after))
        self.assertEqual(self.shown().total_rows, 2)
        self.assertEqual(self.tree_item("t").childCount(), 6)  # the tree has the new names
        self.click(self.dash.btn_undo)
        self.settle()
        self.assertEqual(self.table(), before)
        self.click(self.dash.btn_redo)
        self.settle()
        self.assertEqual(self.table(), after)

    def test_data_that_was_read_as_names(self):
        self.make("""SELECT range + 2 AS "1", 'c' || range AS "O'Hara", 2.5 AS "x" FROM range(3000)""")
        self.answer(DEMOTE, check=lambda d: self.assertEqual(d.choice, KEEP))
        names, rows = self.table()
        self.assertEqual((names, self.preview), (["column_1", "column_2", "column_3"],) * 2)
        self.assertEqual(rows[:2], [(1, "O'Hara", "x"), (2, "c0", "2.5")])
        self.assertEqual([row[0] for row in rows], list(range(1, 3002)))
        self.answer(PROMOTE)  # and back
        names, rows = self.table()
        self.assertEqual((names, len(rows)), (["1", "O'Hara", "x"], 3000))
        self.assertEqual((rows[0][1], float(rows[0][2])), ("c0", 2.5))

    def test_a_filter_and_deleted_rows(self):
        self.make("SELECT * FROM (VALUES ('junk', 'x'), ('name', 'n'), ('a', '1')) v(column0, column1)")
        self.controller.work_space.db.execute("DELETE FROM t WHERE column0 = 'junk'")
        self.tree_menu("t", "Open Data")
        self.controller.data.filter_rows("column0 = 'a'")
        self.answer(PROMOTE)
        self.assertEqual(self.table(), (["name", "n"], [("a", 1)]))
        self.assertEqual(self.shown().total_rows, 1)

    def test_confirming_or_cancelling_changes_nothing(self):
        before = self.table("sales")
        self.answer(KEEP, "sales")
        self.in_dialog(lambda: self.tree_menu("sales", "Header Row..."), lambda dialog: dialog.reject())
        self.assertEqual(self.table("sales"), before)
        self.assertEqual(self.controller.data.state.history.undo_label, "")

    def test_what_can_not_be(self):
        self.make("SELECT 1 AS column0 WHERE false")

        def check(dialog):
            self.assertFalse(dialog.buttons[PROMOTE].isEnabled())
            self.assertFalse(dialog.buttons[DEMOTE].isEnabled())

        self.answer(KEEP, check=check)
        self.controller.work_space.db.execute("CREATE TABLE keyed (a INTEGER PRIMARY KEY)")
        self.controller.refresh_catalog()
        self.tree_menu("keyed", "Header Row...")
        self.assertIn("can't be changed", self.message)
        self.controller.work_space.db.execute("CREATE VIEW v AS SELECT 1 AS a")
        self.controller.refresh_catalog()
        with self.assertRaisesRegex(AssertionError, "Header Row"):
            self.tree_menu("v", "Header Row...")

    def bring_in(self, *paths) -> list[tuple[str, str]]:
        """Import files, and confirm every question. Returns those, with the suggested answers."""
        asked = []

        def confirm(dialog):
            asked.append((dialog.table_name, dialog.choice))
            return True

        with mock.patch.object(HeaderDialog, "exec", confirm):
            self.controller.import_files([str(path) for path in paths])
            self.settle()
        return asked

    def write(self, name: str, text: str):
        path = self.folder / name
        path.write_text(text, encoding="utf-8")
        return path

    def test_importing_asks_only_if_it_is_not_sure(self):
        for text, expected in (
            ("id,city\n1,Rome\n2,Oslo\n", None),
            ("name,town\nAnn,Rome\nBob,Oslo\n", None),
            ("product,2024,2025\na,1,2\nb,3,4\n", None),
            ("1,Rome\n2,Oslo\n3,Bern\n", None),  # surely no header
            ("Rome,Italy\nRome,Italy\nOslo,Norway\nRome,Italy\n", DEMOTE),
        ):
            with self.subTest(text):
                path = self.write("some.csv", text)
                asked = self.bring_in(path)
                self.assertEqual([choice for _, choice in asked], [expected] if expected else [])
        name = asked[0][0]
        names, rows = self.table(name)
        self.assertEqual((names, len(rows), rows[0]), (["column_1", "column_2"], 4, ("Rome", "Italy")))
        self.assertEqual(self.controller.work_space.current_sheet_name, "sales")  # still open

    def test_many_unsure_files_are_not_asked_about_one_by_one(self):
        paths = [self.write(f"f{n}.csv", "Rome,x\nRome,x\nOslo,y\n") for n in range(6)]
        self.assertEqual(self.bring_in(*paths), [])
        self.assertIn("header row of 6 tables", self.message)

    def test_an_excel_sheet_without_a_header(self):
        path = self.folder / "book.xlsx"
        pd.DataFrame([[n, f"n{n}"] for n in range(1, 301)]).to_excel(path, index=False, header=False)
        ((name, choice),) = self.bring_in(path)
        self.assertEqual(choice, DEMOTE)
        names, rows = self.table(name)
        self.assertEqual((names, len(rows), rows[0]), (["column_1", "column_2"], 300, (1, "n1")))


class GuessTest(unittest.TestCase):
    def test_guess(self):
        made_up = ["column0", "column1"]
        for names, first, repeated, expected in (
            (made_up, ["name", "town"], set(), PROMOTE),
            (made_up, ["name", "5"], set(), None),
            (made_up, ["name", None], set(), None),
            (["1", "Rome"], [], set(), DEMOTE),
            (["a@b.com", "Ann"], [], set(), DEMOTE),
            (["2026-01-02", "Ann"], [], set(), DEMOTE),
            (["name", "2026-01-01 00:00:00", "2026-02-01 00:00:00"], [], set(), None),
            (["name", "q1", "Address 2"], [], set(), None),
            (["id", "town"], ["1", "x"], {"town"}, DEMOTE),
        ):
            with self.subTest(names):
                self.assertEqual(guess(names, first, repeated), expected)
