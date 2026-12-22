from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class ExportRequest:
    """What the user chose to export, and how."""

    # Formats that can hold several tables in one file
    MULTI_TABLE_FORMATS = ("xlsx", "json")

    name: str  # of the file, or of the folder if every table gets a file
    folder: Path
    format: str  # file extension
    whole_database: bool = False
    one_file: bool = True
    include_header: bool = True
    include_index: bool = False
