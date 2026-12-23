"""CSV files as they come: uneven rows, other encodings, and values that don't fit."""

import tempfile
import unittest
from pathlib import Path

import duckdb

from models.log import WARNING
from services.table_importer import TableImporter
from tests.clicks import ClickTestCase

GOOD = "".join(f"{i},n{i}\n" for i in range(200))
LONG = "".join(f"{i},5\n" for i in range(30_000))


class CsvTest(unittest.TestCase):
    def read(self, content: str | bytes):
        """Import a file, and return its column names, rows and note."""
        with tempfile.TemporaryDirectory() as folder, duckdb.connect() as db:
            path = Path(folder) / "file.csv"
            data = content if isinstance(content, bytes) else content.encode()
            path.write_bytes(data)
            meta = {"path": str(path), "ext": ".csv", "sheet_name": None}
            note = TableImporter.create_table(db, "t", meta)
            self.assertEqual(path.read_bytes(), data)  # the file stays as it was
            self.assertEqual([file.name for file in Path(folder).iterdir()], ["file.csv"])
            result = db.execute("SELECT * FROM t")
            names = [column[0] for column in result.description]
            return names, result.fetchall(), note

    # --- Rows of different lengths ---

    def test_a_short_row(self):
        names, rows, note = self.read(f"id,name\n{GOOD}777\n{GOOD}")
        self.assertEqual((names, len(rows)), (["id", "name"], 401))
        self.assertEqual((rows[0], rows[200]), ((0, "n0"), (777, None)))
        self.assertIn("1 row has more or fewer values", note)

    def test_a_long_row_keeps_its_value(self):
        for copies in (1, 150):  # the row is among those DuckDB looks at first, or not
            with self.subTest(copies):
                names, rows, note = self.read(f"id,name\n{GOOD * copies}777,x,EXTRA\n{GOOD}")
                self.assertEqual(names, ["id", "name", "column2"])
                self.assertEqual(len(rows), 200 * copies + 201)
                self.assertIn((777, "x", "EXTRA"), rows)
                self.assertIn("1 row has", note)

    def test_a_header_shorter_than_the_rows(self):
        names, rows, note = self.read("id,name\n" + "".join(f"{i},a,b\n" for i in range(50)))
        self.assertEqual((names, len(rows)), (["id", "name", "column2"], 50))
        self.assertEqual(rows[0], (0, "a", "b"))
        self.assertIn("50 rows have", note)

    def test_commas_at_the_end_of_rows_add_no_column(self):
        names, rows, note = self.read("id,name\n1,a,\n2,b,\n")
        self.assertEqual((names, rows, note), (["id", "name"], [(1, "a"), (2, "b")], ""))

    def test_no_row_is_lost_in_a_small_file(self):
        names, rows, _ = self.read("a,b\n1\n1,2,3\n")
        self.assertEqual((names, rows), (["a", "b", "column2"], [(1, None, None), (1, 2, 3)]))

    def test_without_a_header(self):
        names, rows, _ = self.read("1,2\n3\n4,5,6\n")
        self.assertEqual(names, ["column0", "column1", "column2"])
        self.assertEqual(rows, [(1, 2, None), (3, None, None), (4, 5, 6)])

    def test_quotes_in_an_uneven_file(self):
        _, rows, _ = self.read(f'id,name\n1,"x\ny, ""z"""\n2,"Paris, FR"\n{GOOD}777\n')
        self.assertEqual(rows[:2], [(1, 'x\ny, "z"'), (2, "Paris, FR")])
        _, rows, _ = self.read(f'id,name\n{GOOD}777\n5,"never closed\n{GOOD}')
        self.assertEqual((len(rows), rows[201]), (402, (5, '"never closed')))

    def test_a_title_above_an_uneven_table(self):
        names, rows, note = self.read(f"My report\nid;name\n{GOOD.replace(',', ';')}777\n")
        self.assertEqual((names, len(rows)), (["id", "name"], 201))
        self.assertIn("1 line(s) above the table", note)

    # --- What worked before ---

    def test_files_that_need_no_help(self):
        for content, names, rows in (
            ("a,b\n1,x\n", ["a", "b"], [(1, "x")]),
            ("a;b\n1,5;2\n", ["a", "b"], [("1,5", 2)]),
            ("x\n1\n2\n", ["x"], [(1,), (2,)]),
            ("text\nhello, you\nbye\n", ["text"], [("hello, you",), ("bye",)]),
            ("text\nhi, you\nhi, me\nbye\n", ["text"], [("hi, you",), ("hi, me",), ("bye",)]),
            ('City, State\n"Rome"\nOslo\nLima\n', ["City, State"], [("Rome",), ("Oslo",), ("Lima",)]),
            ("zip,n\n01234,1\n", ["zip", "n"], [("01234", 1)]),
            ("a,b\n", ["a", "b"], []),
            ("", ["column0"], []),
        ):
            with self.subTest(content):
                self.assertEqual(self.read(content), (names, rows, ""))

    def test_a_title_is_left_out_and_said(self):
        names, rows, note = self.read(f"My report\nid,name\n{GOOD}")
        self.assertEqual((names, len(rows)), (["id", "name"], 200))
        self.assertIn("1 line(s) above the table", note)

    # --- Types and encodings ---

    def test_text_far_down_a_column_of_numbers(self):
        names, rows, _ = self.read(f"id,price\n{LONG}30000,N/A\n")
        self.assertEqual((names, len(rows)), (["id", "price"], 30_001))
        self.assertEqual((rows[0], rows[-1]), ((0, "5"), (30_000, "N/A")))

    def test_encodings(self):
        text = f"id,name\n{GOOD}777,café €\n"
        for encoding, note in (
            ("utf-8", ""), ("utf-8-sig", ""), ("utf-16", ""), ("cp1252", "Windows-1252")
        ):
            with self.subTest(encoding):
                names, rows, said = self.read(text.encode(encoding))
                self.assertEqual((names, rows[-1]), (["id", "name"], (777, "café €")))
                self.assertIn(note, said) if note else self.assertEqual(said, "")

    def test_one_damaged_letter_leaves_the_others(self):
        text = f"id,name\n{GOOD}1,éèü\n".encode() + b"2,\xff\n"
        _, rows, note = self.read(text)
        self.assertEqual(rows[-2:], [(1, "éèü"), (2, "\ufffd")])
        self.assertIn("damaged", note)

    def test_everything_at_once(self):
        text = f"id,name\n{LONG}777\nN/A,café,more\n"
        names, rows, _ = self.read(text.encode("cp1252"))
        self.assertEqual(names, ["id", "name", "column2"])
        self.assertEqual(rows[-2:], [("777", None, None), ("N/A", "café", "more")])


class CsvNotesTest(ClickTestCase):
    def test_the_user_is_told(self):
        self.csv.write_text(f"id,name\n{GOOD}777\n", encoding="utf-8")
        self.open(self.csv)
        self.assertEqual(self.table_names(), ["sales"])
        self.assertIn("sales.csv: 1 row has more or fewer values", self.message)
        self.assertEqual(self.window.logs.last.level, WARNING)
        self.controller.import_files([str(self.csv)])
        self.settle()
        self.assertIn("sales.csv: 1 row has", self.message)
