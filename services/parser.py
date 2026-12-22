from pathlib import Path
from zipfile import BadZipFile

import pandas as pd

from models.data_file import DataFile


class Parser:
    SUPPORTED_EXTS = {".csv", ".xlsx", ".xls", ".parquet", ".pq", ".json", ".txt"}
    EXCEL_EXTS = {".xlsx", ".xls"}
    # What Excel and macOS put next to a file while or after it is used
    LEFTOVER_PREFIXES = ("~$", "._")

    @classmethod
    def is_supported(cls, path: str | Path) -> bool:
        return Path(path).suffix.lower() in cls.SUPPORTED_EXTS

    @classmethod
    def find_files(cls, folder: str | Path) -> list[DataFile]:
        """The data files directly inside a folder, by name."""
        files = [
            DataFile(str(path), path.name, path.stat().st_size)
            for path in Path(folder).iterdir()
            if cls.is_supported(path)
            and not path.name.startswith(cls.LEFTOVER_PREFIXES)
            and path.is_file()
        ]
        return sorted(files, key=lambda file: file.name.lower())

    @classmethod
    def scan_files(cls, paths: list[str]) -> tuple[dict[str, dict], list[str]]:
        """Find the tables in some files, without reading their rows.

        Returns where to read each table, by a name for it, and a message for
        every file that can't be used.
        """
        entries: dict[str, dict] = {}
        problems = []
        files = [Path(path) for path in dict.fromkeys(paths)]
        stems = [file.stem.lower() for file in files]
        for file in files:
            ext = file.suffix.lower()
            # sales.csv and sales.json become sales_csv and sales_json
            name = file.stem if stems.count(file.stem.lower()) == 1 else f"{file.stem}_{ext[1:]}"
            try:
                sheets = cls._sheets(file)
            except Exception as e:  # a damaged file can fail in any way
                problems.append(cls.problem(file, e))
                continue
            for sheet in sheets:
                if sheet is None or (len(sheets) == 1 and len(files) > 1):
                    table = name
                else:
                    table = sheet if len(files) == 1 else f"{name}__{sheet}"
                entries[cls._unused(table, entries)] = {
                    "path": str(file),
                    "ext": ext,
                    "sheet_name": sheet,
                }
        return entries, problems

    @classmethod
    def _sheets(cls, file: Path) -> list[str | None]:
        """The sheet names of an Excel file. Any other file has one table without a name."""
        if not file.is_file():
            raise ValueError("the file was not found")
        if not cls.is_supported(file):
            raise ValueError("this type of file is not supported")
        if file.suffix.lower() not in cls.EXCEL_EXTS:
            return [None]
        try:
            workbook = pd.ExcelFile(file)
        except (ValueError, BadZipFile) as e:
            raise ValueError("this is not a readable Excel file") from e
        with workbook:
            return workbook.sheet_names

    @staticmethod
    def _unused(name: str, taken: dict) -> str:
        candidate, number = name, 2
        while candidate in taken:
            candidate = f"{name}_{number}"
            number += 1
        return candidate

    @staticmethod
    def problem(path: str | Path, error: Exception, sheet: str | None = None) -> str:
        """One line on why a file could not be imported."""
        where = Path(path).name + (f" ({sheet})" if sheet else "")
        reason = str(error).strip().splitlines() or [type(error).__name__]
        return f"{where}: {reason[0]}"

    # --- Files that DuckDB can't read by itself, which have to pass through memory ---

    @staticmethod
    def read_sheet(path: str, sheet: str) -> pd.DataFrame:
        return pd.read_excel(path, sheet_name=sheet)

    @staticmethod
    def read_lines(path: str) -> pd.DataFrame:
        """A text file as one column, without any characters that aren't UTF-8."""
        with open(path, encoding="utf-8", errors="ignore") as file:
            return pd.DataFrame({"text": file.read().splitlines()}, dtype=str)
