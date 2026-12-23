from dataclasses import dataclass, field
from typing import NamedTuple

MAIN_SCHEMA = "main"  # where tables go unless the user says otherwise


def quote_name(*parts: str) -> str:
    """SQL identifier such as "schema"."table", safe for any characters."""
    return ".".join('"' + part.replace('"', '""') + '"' for part in parts)


class Relation(NamedTuple):
    """Full address of a table or view."""

    database: str
    schema: str
    name: str

    @property
    def sql_ref(self) -> str:
        return quote_name(*self)


class ListedTable(NamedTuple):
    """An Excel sheet that is offered as a table, but isn't in the database yet."""

    relation: Relation
    columns: tuple[str, ...]
    row_estimate: int | None


@dataclass
class CatalogNode:
    """One entry in the database tree, such as a schema, a table or a column."""

    kind: str
    name: str
    detail: str = ""
    sql: str = ""
    relation: Relation | None = None  # set only for tables and views
    expanded: bool = False  # open the first time the database is shown
    children: list["CatalogNode"] = field(default_factory=list)


@dataclass
class ServerNode(CatalogNode):
    """A saved connection to a database outside the app. Its children are the live tables."""

    key: str = ""  # id of the connection
    is_open: bool = False
    can_write: bool = False


@dataclass
class DatabaseNode(CatalogNode):
    """An open database. Only the active one lists its contents."""

    key: int = 0  # tells databases with the same name apart
    is_active: bool = False
    is_temp: bool = False
    path: str = ""
