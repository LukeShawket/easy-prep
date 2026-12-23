import json
import os
import re
from collections.abc import Callable
from pathlib import Path

import duckdb
import pandas as pd

from models.export_request import ExportRequest

# A name, and how to read the rows. They are read one table at a time, to save memory.
ExportTable = tuple[str, Callable[[], pd.DataFrame]]


class Exporter:
    """Writes tables to files. A file only appears, or is replaced, once it is complete."""

    _NOT_IN_FILE_NAMES = r'[<>:"/\\|?*\x00-\x1f]'
    _NOT_IN_SHEET_NAMES = r"[\[\]:*?/\\\x00-\x1f]"
    _NOT_IN_CELLS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
    _RESERVED_FILE_NAMES = re.compile(r"(con|prn|aux|nul|com\d|lpt\d)(\..*)?", re.IGNORECASE)
    # How DuckDB is told to write a format
    _COPY_OPTIONS = {
        "csv": "FORMAT csv",
        "parquet": "FORMAT parquet",
        "json": "FORMAT json, ARRAY true",
    }
    MAX_SHEET_NAME = 31
    MAX_SHEET_ROWS = 1_048_576
    MAX_SHEET_COLUMNS = 16_384

    @classmethod
    def target_paths(cls, request: ExportRequest, names: list[str]) -> list[Path]:
        """The files that exporting tables with these names makes."""
        name = request.name.strip()
        if not name or re.search(cls._NOT_IN_FILE_NAMES, name) or name.strip(".") == "":
            raise ValueError('The name can\'t be empty or have any of these: < > : " / \\ | ? *')
        if request.one_file:
            return [request.folder / f"{name}.{request.format}"]
        safe = [re.sub(cls._NOT_IN_FILE_NAMES, "_", table).rstrip(". ") or "table" for table in names]
        safe = [f"{n}_" if cls._RESERVED_FILE_NAMES.fullmatch(n) else n for n in safe]
        return [
            request.folder / name / f"{table}.{request.format}" for table in cls._distinct(safe)
        ]

    @classmethod
    def unused_name(cls, folder: Path, name: str, extension: str) -> str:
        """The name itself, or with a number if there is a file with it."""
        base = f"{name}_" if cls._RESERVED_FILE_NAMES.fullmatch(name) else name
        candidate, number = base, 2
        while (folder / f"{candidate}.{extension}").exists():
            candidate = f"{base} ({number})"
            number += 1
        return candidate

    @classmethod
    def export(cls, request: ExportRequest, tables: list[ExportTable]) -> list[Path]:
        """Write the tables, and return the files."""
        paths = cls.target_paths(request, [name for name, _ in tables])
        paths[0].parent.mkdir(parents=True, exist_ok=True)
        if request.one_file:
            cls._write_whole(paths[0], lambda path: cls._write(path, request, tables))
            return paths
        for path, table in zip(paths, tables):
            cls._write_whole(path, lambda partial, table=table: cls._write(partial, request, [table]))
        return paths

    @classmethod
    def export_relation(
        cls, db: duckdb.DuckDBPyConnection, name: str, sql_ref: str, request: ExportRequest
    ) -> list[Path]:
        """Write one table or view, given as a quoted SQL reference, and return the file.

        DuckDB writes the file itself, so the rows never fill the app's memory. Only Excel
        files need them there.
        """
        if request.format not in cls._COPY_OPTIONS:
            read = lambda: db.execute(f"SELECT * FROM {sql_ref}").df()  # noqa: E731
            return cls.export(request, [(name, read)])
        (path,) = cls.target_paths(request, [name])
        path.parent.mkdir(parents=True, exist_ok=True)
        options = cls._COPY_OPTIONS[request.format]
        if request.format == "csv":
            options += f", HEADER {str(request.include_header).lower()}"

        def write(partial: Path):
            target = str(partial).replace("'", "''")
            db.execute(f"COPY (SELECT * FROM {sql_ref}) TO '{target}' ({options})")

        cls._write_whole(path, write)
        return [path]

    @staticmethod
    def export_text(text: str, path: str | Path):
        Path(path).write_text(text, encoding="utf-8")

    @staticmethod
    def _write_whole(path: Path, write: Callable[[Path], None]):
        """Write aside, then swap in, so a failure can't ruin an existing file."""
        partial = path.with_name(f"~{path.stem}.partial{path.suffix}")
        try:
            write(partial)
            os.replace(partial, path)
        except BaseException:
            partial.unlink(missing_ok=True)
            raise

    @classmethod
    def _write(cls, path: Path, request: ExportRequest, tables: list[ExportTable]):
        if request.format == "xlsx":
            cls._write_excel(path, request, tables)
        elif request.format == "json" and request.whole_database and request.one_file:
            cls._write_json_tables(path, tables)
        else:
            ((_, read),) = tables  # the other formats hold a single table
            cls._write_table(path, request, read())

    @classmethod
    def _write_table(cls, path: Path, request: ExportRequest, df: pd.DataFrame):
        header, index = request.include_header, request.include_index
        if request.format == "csv":
            df.to_csv(path, header=header, index=index)
        elif request.format == "parquet":
            cls._write_parquet(path, df.reset_index() if index else df)
        elif request.format == "json":
            df.to_json(path, orient="records", indent=4)
        elif request.format == "txt":
            if header:
                text = df.to_string(index=index)
            else:
                text = "\n".join("".join(map(str, row.fillna(""))) for _, row in df.iterrows())
            path.write_text(text, encoding="utf-8")
        else:
            raise ValueError(f"Unsupported format: {request.format}")

    @staticmethod
    def _write_parquet(path: Path, df: pd.DataFrame):
        with duckdb.connect() as db:
            db.register("_export", df)
            target = str(path).replace("'", "''")
            db.execute(f"COPY _export TO '{target}' (FORMAT parquet)")

    @staticmethod
    def _write_json_tables(path: Path, tables: list[ExportTable]):
        """One object, with the rows of every table under its name."""
        with open(path, "w", encoding="utf-8") as file:
            file.write("{")
            for number, (name, read) in enumerate(tables):
                file.write(",\n" if number else "\n")
                file.write(f"{json.dumps(name, ensure_ascii=False)}: ")
                file.write(read().to_json(orient="records", indent=4))
            file.write("\n}\n")

    # --- Excel ---

    @classmethod
    def _write_excel(cls, path: Path, request: ExportRequest, tables: list[ExportTable]):
        sheets = cls.sheet_names([name for name, _ in tables])
        with pd.ExcelWriter(path, engine="openpyxl") as writer:
            for sheet, (name, read) in zip(sheets, tables):
                df = cls._fit_for_excel(name, read(), request)
                df.to_excel(
                    writer,
                    sheet_name=sheet,
                    header=request.include_header,
                    index=request.include_index,
                )

    @classmethod
    def sheet_names(cls, names: list[str]) -> list[str]:
        """Names that Excel accepts: short, distinct, and without some characters."""
        safe = [re.sub(cls._NOT_IN_SHEET_NAMES, "_", name).strip("' ") or "Sheet" for name in names]
        safe = [f"{name}_" if name.lower() == "history" else name for name in safe]
        return cls._distinct(safe, cls.MAX_SHEET_NAME)

    @classmethod
    def _fit_for_excel(cls, name: str, df: pd.DataFrame, request: ExportRequest) -> pd.DataFrame:
        rows = len(df) + request.include_header
        columns = len(df.columns) + request.include_index
        if rows > cls.MAX_SHEET_ROWS or columns > cls.MAX_SHEET_COLUMNS:
            raise ValueError(
                f'"{name}" is too big for an Excel sheet, which holds {cls.MAX_SHEET_ROWS:,} rows '
                f"and {cls.MAX_SHEET_COLUMNS:,} columns. Export it as CSV or Parquet."
            )
        fitted = df.copy(deep=False)
        for position, dtype in enumerate(df.dtypes):
            column = df.iloc[:, position]
            if isinstance(dtype, pd.DatetimeTZDtype):
                fitted.isetitem(position, column.dt.tz_localize(None))  # Excel has no time zones
            elif pd.api.types.is_object_dtype(dtype) or pd.api.types.is_string_dtype(dtype):
                fitted.isetitem(position, column.astype(object).map(cls._excel_value))
        return fitted

    @classmethod
    def _excel_value(cls, value):
        if isinstance(value, str):
            return cls._NOT_IN_CELLS.sub("", value)
        if hasattr(value, "tolist") and not pd.api.types.is_scalar(value):
            value = value.tolist()
        if isinstance(value, (list, tuple, dict, set, bytes, bytearray)):
            return cls._NOT_IN_CELLS.sub("", str(value))
        if getattr(value, "tzinfo", None) is not None:
            return value.replace(tzinfo=None)
        return value

    @staticmethod
    def _distinct(names: list[str], max_length: int | None = None) -> list[str]:
        """The names cut to a length, and numbered where two would be the same."""
        taken, result = set(), []
        for name in names:
            candidate, number = name[:max_length], 2
            while candidate.lower() in taken:
                ending = f"_{number}"
                candidate = name[: max_length and max_length - len(ending)] + ending
                number += 1
            taken.add(candidate.lower())
            result.append(candidate)
        return result
