from dataclasses import dataclass

from models.form_field import FieldOption


@dataclass(frozen=True)
class TableChoice(FieldOption):
    """A table that can be picked in a tool's form. `value` is its full name."""

    database: str  # as the user knows it: an open database, or a server
    schema: str
    columns: tuple[str, ...] = ()
