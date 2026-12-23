from dataclasses import dataclass
from typing import Any

COLUMNS = "columns"  # as options: the columns of the current table
TABLES = "tables"  # as options: every table and view, also the live ones of servers

# What a field returns while it is hidden
EMPTY_VALUES = {"text": "", "textarea": "", "file": "", "folder": "", "checkbox": False}


@dataclass(frozen=True)
class FieldOption:
    value: Any
    label: str


@dataclass(frozen=True)
class FormField:
    """One input of a plugin's form."""

    id: Any
    type: str
    label: str = ""
    help: str = ""
    default: Any = None
    required: bool = False
    placeholder: str = ""
    options: tuple[FieldOption, ...] | str = ()  # COLUMNS, TABLES, or what can be chosen
    picks_tables: bool = False  # the options are TableChoices
    table_field: Any = None  # id of the field with the table that COLUMNS are of
    minimum: Any = None
    maximum: Any = None
    step: Any = None
    file_filter: str = "All Files (*)"
    text_on: str = ""  # caption of a checkbox while it is ticked
    text_off: str = ""
    depends_on: Any = None  # id of a field that decides whether this one is shown
    depends_values: tuple | None = None  # shown for these values, or for any "yes" if None

    @property
    def empty_value(self) -> Any:
        return [] if self.type == "multiselect" else EMPTY_VALUES.get(self.type)

    def is_shown_for(self, parent_value: Any) -> bool:
        if self.depends_values is None:
            return bool(parent_value)
        return parent_value in self.depends_values
