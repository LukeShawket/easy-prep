"""Finds out what is unusual about a CSV file, and writes a tidy copy that DuckDB can read."""

import codecs
import csv
from collections.abc import Callable, Iterator
from itertools import chain, islice
from pathlib import Path
from typing import NamedTuple

_BLOCK = 1 << 20


class CsvEncoding(NamedTuple):
    name: str
    note: str = ""  # what the user should know about it


class CsvLayout(NamedTuple):
    """How the rows of a file are written."""

    delimiter: str
    quoting: int
    title_rows: int  # above the first row of the table


class TidyCsv(NamedTuple):
    """What was written to a tidy copy."""

    has_header: bool
    note: str


class CsvFiles:
    """Works on files as a stream, so their rows never fill the memory. Changes no original."""

    UTF8 = CsvEncoding("utf-8-sig")
    DELIMITERS = ",;\t|"
    SAMPLE_ROWS = 1000
    MAX_TITLE_ROWS = 20
    CHECK_EVERY = 10_000  # rows, before looking whether to stop

    # --- Encoding ---

    @classmethod
    def encoding(cls, path: Path) -> CsvEncoding:
        with open(path, "rb") as file:
            if file.read(2) in (codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE):
                return CsvEncoding("utf-16")
        try:
            with open(path, encoding="utf-8", newline="") as file:
                while file.read(_BLOCK):
                    pass
            return cls.UTF8
        except UnicodeDecodeError:
            pass

        # A few damaged letters in a UTF-8 file, or a file in another encoding?
        good = bad = 0
        with open(path, encoding="utf-8", errors="replace", newline="") as file:
            while block := file.read(_BLOCK):
                wrong = block.count("\ufffd")
                bad += wrong
                good += sum(not char.isascii() for char in block) - wrong
        if good > bad:
            return CsvEncoding("utf-8-sig", "some letters in it are damaged and were replaced")
        return CsvEncoding(
            "cp1252", "it isn't in UTF-8, so it was read as Windows-1252. Check any special letters"
        )

    @classmethod
    def write_utf8(
        cls, source: Path, target: Path, encoding: CsvEncoding, is_stopped: Callable[[], bool]
    ):
        with (
            open(source, encoding=encoding.name, errors="replace", newline="") as old,
            open(target, "w", encoding="utf-8", newline="") as new,
        ):
            while block := old.read(_BLOCK):
                cls._check(is_stopped)
                new.write(block)

    # --- Rows of different lengths ---

    @classmethod
    def first_rows(cls, path: Path, count: int, delimiter: str) -> list[list[str]]:
        """The first lines of a file, simply split at a delimiter."""
        with open(path, encoding="utf-8-sig", errors="replace", newline="") as file:
            return [line.rstrip("\r\n").split(delimiter) for line in islice(file, count)]

    @classmethod
    def uneven_layout(cls, path: Path) -> CsvLayout | None:
        """The layout of a UTF-8 file, if it is a table in spite of rows of different lengths.

        None if it is not, such as a single column of text that has commas in it.
        """
        best, most = None, 0
        for delimiter in cls.DELIMITERS:
            quoting = csv.QUOTE_MINIMAL
            try:
                rows = cls._sample(path, delimiter, quoting)
            except csv.Error:
                quoting = csv.QUOTE_NONE
                rows = cls._sample(path, delimiter, quoting)
            widths = [len(row) for row in rows]
            start = next((i for i, width in enumerate(widths) if width > 1), None)
            if start is None or start > cls.MAX_TITLE_ROWS:
                continue
            below = widths[start + 1 :]
            split = sum(width > 1 for width in below)
            if start == 0:
                is_table = split * 2 >= len(below)
            else:  # text above it has to be told from text that merely has a comma somewhere
                is_table = below and below.count(widths[start]) >= 0.9 * len(below)
            if is_table and split > most:
                best, most = CsvLayout(delimiter, quoting, start), split
        return best

    @classmethod
    def _sample(cls, path: Path, delimiter: str, quoting: int) -> list[list[str]]:
        with open(path, encoding="utf-8-sig", newline="") as file:
            reader = csv.reader(file, delimiter=delimiter, quoting=quoting, strict=True)
            return list(islice(filter(None, reader), cls.SAMPLE_ROWS))

    @classmethod
    def write_even(
        cls, source: Path, target: Path, layout: CsvLayout, is_stopped: Callable[[], bool]
    ) -> TidyCsv:
        """Write a copy in which every row is as long as the longest, with nothing left out."""
        try:
            width, first_width = cls._measure(source, layout, is_stopped)
        except csv.Error:  # a quote that is never closed would swallow the rest of the file
            layout = layout._replace(quoting=csv.QUOTE_NONE)
            width, first_width = cls._measure(source, layout, is_stopped)

        uneven = 0
        with open(source, encoding="utf-8-sig", newline="") as old:
            rows = cls._rows(old, layout, is_stopped)
            first = next(rows)
            has_header = cls._is_header(first)
            if has_header:
                first = first[:width] + [f"column{i}" for i in range(len(first), width)]
            else:
                rows = chain([first], rows)
            with open(target, "w", encoding="utf-8", newline="") as new:
                writer = csv.writer(new)
                if has_header:
                    writer.writerow(first)
                for row in rows:
                    uneven += len(row) < first_width or cls._used_width(row) > first_width
                    writer.writerow(row[:width] + [""] * (width - len(row)))

        notes = []
        if uneven:
            what = "1 row has" if uneven == 1 else f"{uneven:,} rows have"
            notes.append(f"{what} more or fewer values than the first row. Check the columns")
        if layout.title_rows:
            notes.append(f"{layout.title_rows} line(s) above the table were left out")
        return TidyCsv(has_header, ". ".join(notes))

    @classmethod
    def _measure(cls, path: Path, layout: CsvLayout, is_stopped) -> tuple[int, int]:
        """How many columns the rows need, and how many the first row has."""
        with open(path, encoding="utf-8-sig", newline="") as file:
            rows = cls._rows(file, layout, is_stopped)
            first_width = width = len(next(rows))
            for row in rows:
                if len(row) > width:
                    width = max(width, cls._used_width(row))
        return width, first_width

    @classmethod
    def _rows(cls, file, layout: CsvLayout, is_stopped) -> Iterator[list[str]]:
        reader = csv.reader(
            file, delimiter=layout.delimiter, quoting=layout.quoting, strict=True
        )
        rows = filter(None, reader)  # without blank lines
        for number, row in enumerate(islice(rows, layout.title_rows, None)):
            if number % cls.CHECK_EVERY == 0:
                cls._check(is_stopped)
            yield row

    @staticmethod
    def _used_width(row: list[str]) -> int:
        """The length of a row without empty values at its end, as from trailing commas."""
        width = len(row)
        while width and not row[width - 1].strip():
            width -= 1
        return width

    @staticmethod
    def _is_header(row: list[str]) -> bool:
        def is_number(text: str) -> bool:
            try:
                float(text)
            except ValueError:
                return False
            return True

        return not any(is_number(cell) for cell in row)

    @staticmethod
    def _check(is_stopped: Callable[[], bool]):
        if is_stopped():
            raise InterruptedError("the app is closing")
