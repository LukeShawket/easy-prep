from dataclasses import dataclass


@dataclass(frozen=True)
class ImportItem:
    """A file, or one sheet of an Excel file, that the user can choose to import."""

    path: str
    label: str
    detail: str = ""
    sheet: str | None = None  # set only if the file has more than one
