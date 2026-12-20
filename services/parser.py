import os
from pathlib import Path
import pandas as pd


class Parser:
    SUPPORTED_EXTS = {".csv", ".xlsx", ".xls", ".parquet", ".pq", ".json", ".txt"}

    def __init__(self):
        self.flag = ""
        self.file_path = None
        self.total_size_mb = 0.0

    def scan_path(self, path: str) -> dict[str, dict]:
        """Return metadata dict {sheet_key: meta} without loading full DataFrames."""
        target = Path(path)
        entries: dict[str, dict] = {}
        total_bytes = 0

        if target.is_dir():
            self.flag = "folder"
            files = sorted(
                p for p in target.iterdir()
                if p.is_file() and p.suffix.lower() in self.SUPPORTED_EXTS
            )
        elif target.is_file():
            self.flag = target.suffix.lower().lstrip(".")
            files = [target]
        else:
            return {}

        for file_path in files:
            ext = file_path.suffix.lower()
            total_bytes += os.path.getsize(file_path)
            stem = file_path.stem

            if ext in (".xlsx", ".xls"):
                # Read sheet names only (fast, no row data parsed)
                xl = pd.ExcelFile(file_path)
                for sheet in xl.sheet_names:
                    key = f"{stem}__{sheet}" if target.is_dir() and len(xl.sheet_names) > 1 else sheet
                    entries[key] = {
                        "path": str(file_path),
                        "ext": ext,
                        "sheet_name": sheet,
                        "loaded": False,
                        "is_preview": False,
                        "df": None,
                        "rows": None,
                        "cols": None,
                    }
            else:
                entries[stem] = {
                    "path": str(file_path),
                    "ext": ext,
                    "sheet_name": None,
                    "loaded": False,
                    "is_preview": False,
                    "df": None,
                    "rows": None,
                    "cols": None,
                }

        self.total_size_mb = round(total_bytes / (1024 * 1024), 2)
        return entries

    @staticmethod
    def load_preview(meta: dict, nrows: int = 100) -> pd.DataFrame:
        """Load only the first `nrows` rows for fast initial dashboard preview."""
        path = meta["path"]
        ext = meta["ext"]
        sheet = meta["sheet_name"]

        if ext == ".csv":
            return pd.read_csv(path, nrows=nrows)
        if ext in (".xlsx", ".xls"):
            return pd.read_excel(path, sheet_name=sheet, nrows=nrows)
        if ext in (".parquet", ".pq"):
            return pd.read_parquet(path).head(nrows)
        if ext == ".json":
            try:
                return pd.read_json(path).head(nrows)
            except Exception:
                return pd.read_json(path, lines=True).head(nrows)
        if ext == ".txt":
            try:
                return pd.read_csv(path, sep=None, engine="python", nrows=nrows)
            except Exception:
                with open(path, "r", encoding="utf-8", errors="ignore") as f:
                    lines = [line.rstrip("\n") for _, line in zip(range(nrows), f)]
                return pd.DataFrame({"text": lines})
        return pd.DataFrame()

    @staticmethod
    def load_full(meta: dict) -> pd.DataFrame:
        """Load the full DataFrame when needed (SQL, plugins, export, etc.)."""
        path = meta["path"]
        ext = meta["ext"]
        sheet = meta["sheet_name"]

        if ext == ".csv":
            return pd.read_csv(path)
        if ext in (".xlsx", ".xls"):
            return pd.read_excel(path, sheet_name=sheet)
        if ext in (".parquet", ".pq"):
            return pd.read_parquet(path)
        if ext == ".json":
            try:
                return pd.read_json(path)
            except Exception:
                return pd.read_json(path, lines=True)
        if ext == ".txt":
            try:
                return pd.read_csv(path, sep=None, engine="python")
            except Exception:
                with open(path, "r", encoding="utf-8", errors="ignore") as f:
                    return pd.DataFrame({"text": f.read().splitlines()})
        return pd.DataFrame()