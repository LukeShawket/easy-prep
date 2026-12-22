"""Opening a file reads one page of rows into memory. The rest stays in DuckDB."""

import gc
from unittest import mock

import duckdb
import pandas as pd

from services.parser import Parser
from tests.helpers import AppTestCase

ROWS = 50_000


class LazyLoadingTest(AppTestCase):
    def make_file(self, name: str, options: str = ""):
        path = self.folder / name
        duckdb.connect().execute(
            f"COPY (SELECT range AS id, 'row ' || range AS label FROM range({ROWS})) "
            f"TO '{path.as_posix()}' {options}"
        )
        return path

    def assert_one_page_in_memory(self, page_rows: int = 100):
        page = self.window.dashboard_page.table_view.model.page
        self.assertEqual((len(page.rows), page.total_rows), (page_rows, ROWS))
        gc.collect()
        sizes = [len(thing) for thing in gc.get_objects() if type(thing) is pd.DataFrame]
        self.assertLessEqual(max(sizes), page_rows)

    def query(self, sql: str):
        return self.controller.work_space.db.execute(sql).fetchall()[0]

    def test_files_open_with_one_page(self):
        files = [
            self.make_file("a.csv"),
            self.make_file("b.parquet"),
            self.make_file("c.json"),
            self.make_file("d.txt", "(DELIMITER '|', HEADER)"),
        ]
        for path in files:
            with (
                self.subTest(path.suffix),
                mock.patch.object(Parser, "read_lines", side_effect=AssertionError),
                mock.patch.object(Parser, "read_sheet", side_effect=AssertionError),
            ):
                self.open(path)
                self.assert_one_page_in_memory()
                # Every row can be queried
                self.assertEqual(
                    self.query(f'SELECT COUNT(*), MAX(id) FROM "{path.stem}"'), (ROWS, ROWS - 1)
                )

    def test_excel_rows_are_let_go_after_import(self):
        path = self.folder / "book.xlsx"
        frame = pd.DataFrame({"id": range(ROWS), "label": "x"})
        frame.to_excel(path, index=False)
        del frame
        self.open(path)
        self.assert_one_page_in_memory()

    def test_database_opens_with_one_page(self):
        path = self.folder / "saved.duckdb"
        db = duckdb.connect(str(path))
        db.execute(f"CREATE TABLE big AS SELECT range AS id FROM range({ROWS})")
        db.close()
        self.open(path)
        self.assert_one_page_in_memory()

    def test_only_the_selected_table_is_read(self):
        for name in ("a.csv", "b.csv", "c.csv"):
            self.make_file(name)
        paths = [str(self.folder / name) for name in ("a.csv", "b.csv", "c.csv")]
        from services.grid_reader import GridReader

        with mock.patch.object(GridReader, "read_page", wraps=GridReader.read_page) as read:
            self.controller.open_files(paths)
            self.wait_until(lambda: not self.window.log_bar.spinner.isVisible())
        self.assertEqual({call.args[1].sheet for call in read.call_args_list}, {"a"})
        self.assertEqual(len(self.controller.work_space.entries), 3)
        self.assert_one_page_in_memory()

    def test_later_pages_and_filters_reach_every_row(self):
        self.open(self.make_file("a.csv"))
        data = self.controller.data
        data.go_to_page(ROWS // 100 - 1)
        self.assertEqual(data.view.model.page.rows.iloc[-1, 0], ROWS - 1)
        data.filter_rows(f"id = {ROWS - 5}")
        self.assertEqual(data.view.model.page.total_rows, 1)


class TextFileTest(AppTestCase):
    def read(self, content: bytes) -> tuple[list[str], list[tuple]]:
        path = self.folder / "note.txt"
        path.write_bytes(content)
        self.open(path)
        work_space = self.controller.work_space
        return (
            work_space.current_columns,
            work_space.db.execute("SELECT * FROM note").fetchall(),
        )

    def test_separated_text_becomes_columns(self):
        for content in (b"k|v\n1|2\n", b"k\tv\n1\t2\n", b"k v\n1 2\n", b"k;v\n1;2\n"):
            with self.subTest(content):
                self.assertEqual(self.read(content), (["k", "v"], [(1, 2)]))

    def test_other_text_keeps_its_lines(self):
        cases = {
            b"Hello there, a note.\nIt has \"lines\"\nand a, b, c.\n": 3,
            b"name\nAnn\nBob\n": 3,
            b"a,b\n1,2\n3,4,5\n6\n": 4,
            b"": 0,
        }
        for content, count in cases.items():
            with self.subTest(content):
                columns, rows = self.read(content)
                self.assertEqual((columns, len(rows)), (["text"], count))
                if rows:
                    self.assertEqual(rows[0][0], content.decode().splitlines()[0])

    def test_other_encodings_still_open(self):
        self.assertEqual(self.read("café\nbar\n".encode("latin-1"))[1], [("caf",), ("bar",)])
