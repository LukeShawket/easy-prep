import re
import zipfile
from collections.abc import Iterator
from datetime import date, datetime, time, timedelta
from itertools import islice
from pathlib import Path

import pandas as pd
from openpyxl.cell.text import Text
from openpyxl.reader.excel import ExcelReader as _OpenpyxlReader
from openpyxl.worksheet._read_only import ReadOnlyWorksheet
from openpyxl.xml.constants import SHARED_STRINGS, SHEET_MAIN_NS
from openpyxl.xml.functions import iterparse

# Cells that count as empty, the same ones as in pandas, and Excel's own error values
_EMPTY_TEXTS = frozenset(
    ("", " ", "#N/A", "#N/A N/A", "#NA", "-1.#IND", "-1.#QNAN", "-NaN", "-nan", "1.#IND")
    + ("1.#QNAN", "<NA>", "N/A", "NA", "NULL", "NaN", "None", "n/a", "nan", "null")
    + ("#DIV/0!", "#REF!", "#VALUE!", "#NAME?", "#NUM!", "#NULL!")
)
_MAX_BIGINT = 2**63


class _TextTable:
    """The texts of a workbook, which its cells refer to by number.

    A text is read when a cell first needs it. They are stored in the order they were
    first used, so the first rows of a sheet need only the start of a long list.
    """

    _TAG = f"{{{SHEET_MAIN_NS}}}si"

    def __init__(self, source):
        self._nodes = iterparse(source)
        self._texts: list[str] = []

    def __getitem__(self, index: int) -> str:
        while len(self._texts) <= index:
            node = next((node for _, node in self._nodes if node.tag == self._TAG), None)
            if node is None:
                raise IndexError("the file refers to a text that it doesn't have")
            self._texts.append(Text.from_tree(node).content.replace("x005F_", ""))
            node.clear()
        return self._texts[index]


class _LazyWorkbookReader(_OpenpyxlReader):
    """Opens a workbook without reading its cells or texts."""

    def read_strings(self):
        part = self.package.find(SHARED_STRINGS)
        if part is not None:
            self.shared_strings = _TextTable(self.archive.open(part.PartName[1:]))

    def read_worksheets(self):
        for sheet, rel in self.parser.find_sheets():
            if rel.target in self.valid_files and "chartsheet" not in rel.Type:
                self.wb._sheets.append(
                    _LazyWorksheet(self.wb, sheet.name, rel.target, self.shared_strings)
                )


class _LazyWorksheet(ReadOnlyWorksheet):
    """A sheet that doesn't look through all its rows to find out how many there are."""

    _HEAD_BYTES = 16_384  # the size is stated before the rows, if it is at all
    _LAST_ROW = re.compile(rb"<(?:\w+:)?dimension\s[^>]*?ref=[\"'][A-Z]+\d+:[A-Z]+(\d+)[\"']")

    def _get_size(self):
        with self._get_source() as source:
            found = self._LAST_ROW.search(source.read(self._HEAD_BYTES))
        self.stated_last_row = int(found[1]) if found else None


class ExcelBook:
    """An Excel file, of which only the rows that are asked for are read.

    Use it in a `with` block. Old .xls files can't be read row by row, but
    only the sheet that is asked for is opened.
    """

    def __init__(self, path: str | Path):
        self._book = self._old_book = None
        try:
            if zipfile.is_zipfile(path):
                reader = _LazyWorkbookReader(str(path), read_only=True, data_only=True)
                try:
                    reader.read()
                except BaseException:
                    reader.archive.close()
                    raise
                self._book = reader.wb
                self._sheets = {sheet.title: sheet for sheet in reader.wb.worksheets}
                self.sheet_names = list(self._sheets)
            else:
                self._old_book = pd.ExcelFile(path, engine="xlrd")
                self.sheet_names = [str(name) for name in self._old_book.sheet_names]
        except Exception as e:  # a damaged file can fail in any way
            raise ValueError("this is not a readable Excel file") from e

    def __enter__(self) -> "ExcelBook":
        return self

    def __exit__(self, *_):
        for book in (self._book, self._old_book):
            if book is not None:
                book.close()

    def sheet(self, name: str) -> "ExcelSheet":
        if self._book is not None:
            sheet = self._sheets[name]
            return ExcelSheet(sheet.iter_rows(values_only=True), sheet.stated_last_row)
        frame = self._old_book.parse(name, header=None, dtype=object, keep_default_na=False)
        return ExcelSheet(frame.itertuples(index=False, name=None), len(frame))


class ExcelSheet:
    """The rows of one sheet, read once from top to bottom. The first row has the names."""

    def __init__(self, rows: Iterator[tuple], last_row: int | None):
        """last_row is what the file claims, which can be missing or wrong."""
        self._rows = self._clean_rows(rows)
        self._header = next(self._rows, None)
        self.width = len(self._header or ())  # grows if later rows have more cells
        self.row_estimate = None if last_row is None else max(0, last_row - 1)

    @property
    def is_empty(self) -> bool:
        return self._header is None

    def __iter__(self) -> Iterator[list]:
        """The rows below the names. Empty cells at the end of a row are left out."""
        for row in self._rows:
            self.width = max(self.width, len(row))
            yield row

    def head(self, count: int) -> pd.DataFrame:
        """The first rows, as they are in the file. None of the others are read."""
        rows = list(islice(self, count))
        width = self.width
        padded = [[*row, *[None] * (width - len(row))] for row in rows]
        return pd.DataFrame(padded, columns=self.names(), dtype=object)

    def names(self) -> list[str]:
        """A name for every column seen so far, without repeating any."""
        names, taken = [], set()
        header = [*(self._header or ()), *[None] * self.width][: self.width]
        for position, value in enumerate(header):
            base = f"Unnamed: {position}" if value is None else str(value)
            name, number = base, 1
            while name.lower() in taken:
                name = f"{base}.{number}"
                number += 1
            taken.add(name.lower())
            names.append(name)
        return names

    @classmethod
    def _clean_rows(cls, rows) -> Iterator[list]:
        """Rows without the empty ones that follow the last row with something in it."""
        blank = 0
        for cells in rows:
            row = [cls._clean(value) for value in cells]
            while row and row[-1] is None:
                row.pop()
            if not row:
                blank += 1
                continue
            for _ in range(blank):
                yield []
            blank = 0
            yield row

    @staticmethod
    def _clean(value):
        if isinstance(value, str):
            return None if value in _EMPTY_TEXTS else value
        if isinstance(value, float):
            if value != value:
                return None
            # Excel has no whole numbers: 3 is stored as 3.0
            return int(value) if value.is_integer() and abs(value) < _MAX_BIGINT else value
        if value is pd.NaT:
            return None
        return value


class ColumnKinds:
    """Finds the SQL type of a column whose cells are collected as text."""

    _NUMBER = r"[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?"
    _WHOLE = r"[+-]?\d{1,18}"
    # Texts that would lose digits as a number, such as the ZIP code 01234 or a long id
    _CODE = r"[+-]?(0\d.*|\d{19,})"

    def __init__(self):
        self.kinds: set[type] = set()

    def text(self, value) -> str | None:
        """The text to store for a cell."""
        if value is None:
            return None
        kind = type(value)
        if kind is int and abs(value) >= _MAX_BIGINT:
            kind, value = float, float(value)
        self.kinds.add(kind)
        if kind is timedelta:
            return f"{value.total_seconds()} seconds"
        return str(value)

    def sql_type(self, db, table: str, column: str) -> str:
        """The type that every text of the column can be cast to without a loss."""
        kinds = self.kinds
        if not kinds:
            return "VARCHAR"
        if kinds <= {int}:
            return "BIGINT"
        if kinds <= {int, float}:
            return "DOUBLE"
        for kind, name in ((bool, "BOOLEAN"), (time, "TIME"), (timedelta, "INTERVAL")):
            if kinds == {kind}:
                return name
        if kinds <= {datetime, date, pd.Timestamp}:
            return "TIMESTAMP"
        if kinds <= {str, int, float}:
            return self.type_of_texts(db, table, column, float not in kinds)
        return "VARCHAR"

    @classmethod
    def type_of_texts(cls, db, table: str, column: str, can_be_whole: bool = True) -> str:
        """Numbers and true/false that were typed as text get their own type."""
        numbers, whole, codes, booleans = db.execute(
            f"SELECT bool_and(regexp_full_match({column}, '{cls._NUMBER}')),"
            f" bool_and(regexp_full_match({column}, '{cls._WHOLE}')),"
            f" bool_or(regexp_full_match({column}, '{cls._CODE}')),"
            f" bool_and(lower({column}) IN ('true', 'false')) FROM {table}"
        ).fetchall()[0]
        if numbers and not codes:
            return "BIGINT" if whole and can_be_whole else "DOUBLE"
        return "BOOLEAN" if booleans else "VARCHAR"

