from collections.abc import Iterable
from dataclasses import dataclass, field, fields
from typing import NamedTuple
from uuid import uuid4

POSTGRES = "postgres"
MYSQL = "mysql"
SQLITE = "sqlite"
KINDS = {POSTGRES: "PostgreSQL", MYSQL: "MySQL", SQLITE: "SQLite"}
DEFAULT_PORTS = {POSTGRES: 5432, MYSQL: 3306}


@dataclass(frozen=True)
class DbConnection:
    """How to reach a database outside the app. The password is never part of it."""

    name: str
    kind: str = POSTGRES
    host: str = ""
    port: int = 0
    database: str = ""
    user: str = ""
    path: str = ""  # of a SQLite file, which needs none of the four above
    id: str = field(default_factory=lambda: uuid4().hex)

    @property
    def address(self) -> str:
        if self.kind == SQLITE:
            return self.path
        return f"{self.user}@{self.host}:{self.port}/{self.database}"

    @property
    def usual_schema(self) -> str:
        """The schema that most likely has what the user is looking for."""
        return {POSTGRES: "public", MYSQL: self.database, SQLITE: "main"}[self.kind]

    @classmethod
    def from_saved(cls, data) -> "DbConnection | None":
        """A connection from a saved file, None if it can't be used."""
        if not isinstance(data, dict):
            return None
        values = {f.name: data.get(f.name) for f in fields(cls)}
        is_usable = (
            all(type(value) is (int if key == "port" else str) for key, value in values.items())
            and values["kind"] in KINDS
            and values["id"]
        )
        return cls(**values) if is_usable else None


class RemoteTable(NamedTuple):
    """A table or view of a database outside the app."""

    schema: str
    name: str
    is_view: bool = False


class TableSelection:
    """Tables picked from any of a database's schemas, up to a limit for all of them together."""

    MAX = 10

    def __init__(self):
        self._picked: dict[tuple[str, str], None] = {}  # (schema, name), in the order of picking

    def __len__(self) -> int:
        return len(self._picked)

    def __contains__(self, key: tuple[str, str]) -> bool:
        return key in self._picked

    def __iter__(self):
        return iter(self._picked)

    @property
    def is_full(self) -> bool:
        return len(self) >= self.MAX

    def pick(self, key: tuple[str, str]) -> bool:
        """Returns False if there is no room for it."""
        if key not in self and self.is_full:
            return False
        self._picked[key] = None
        return True

    def unpick(self, key: tuple[str, str]):
        self._picked.pop(key, None)

    def clear(self):
        self._picked.clear()


@dataclass(frozen=True)
class ImportRequest:
    """Tables to copy out of a database into the workspace."""

    connection: DbConnection
    tables: tuple[tuple[str, str], ...]  # (schema, name)
    target_schema: str | None = None  # None keeps the schemas they are in


def by_schema(tables: Iterable[RemoteTable]) -> dict[str, list[RemoteTable]]:
    """The tables of every schema, both in alphabetical order."""
    groups: dict[str, list[RemoteTable]] = {}
    for table in sorted(tables, key=lambda t: (t.schema.lower(), t.name.lower())):
        groups.setdefault(table.schema, []).append(table)
    return groups
