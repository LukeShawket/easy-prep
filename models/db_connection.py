import re
from collections.abc import Iterable
from dataclasses import MISSING, dataclass, field, fields
from typing import NamedTuple
from urllib.parse import unquote
from uuid import uuid4

from models.db_engine import ENGINES, MYSQL, ORACLE, POSTGRES, Engine

_SECRET_KEY = r"(?:pwd|password|passwd|passphrase|token|secret)"


@dataclass(frozen=True)
class DbConnection:
    """How to reach a database outside the app. The password is never part of it."""

    name: str
    kind: str = POSTGRES
    host: str = ""
    port: int = 0
    database: str = ""
    user: str = ""
    path: str = ""  # of a database that is a file
    id: str = field(default_factory=lambda: uuid4().hex)
    url: str = ""  # a SQLAlchemy URL, or an ODBC connection string
    options: str = ""  # such as "warehouse=A; role=B"
    remember: bool = True  # keep the password after the app closes

    @property
    def engine(self) -> Engine:
        return ENGINES[self.kind]

    @property
    def uses_password(self) -> bool:
        return "password" in self.engine.fields

    @property
    def address(self) -> str:
        if self.path or self.url:
            return self.path or self.url
        port = f":{self.port}" if self.port else ""
        user = f"{self.user}@" if self.user else ""
        return f"{user}{self.host}{port}/{self.database}"

    @property
    def usual_schema(self) -> str:
        """The schema that most likely has what the user is looking for."""
        own = {MYSQL: self.database, ORACLE: self.user.lower()}
        return own.get(self.kind, self.engine.usual_schema)

    @property
    def option_values(self) -> dict[str, str]:
        parts = (part.split("=", 1) for part in self.options.split(";") if "=" in part)
        return {key.strip(): value.strip() for key, value in parts}

    @property
    def has_visible_secret(self) -> bool:
        """Whether there is a password in a field that is saved as it is."""
        text = unquote(f"{self.url};{self.options}")
        return bool(
            re.search(rf"(?i)(?<![a-z]){_SECRET_KEY}\s*=", text)
            or re.search(r"://[^/?#@]*:[^@]*@", self.url)
        )

    @classmethod
    def from_saved(cls, data) -> "DbConnection | None":
        """A connection from a saved file, None if it can't be used."""
        if not isinstance(data, dict):
            return None
        # Older versions of the app didn't save every field
        values = {
            f.name: data.get(f.name, None if f.default is MISSING else f.default)
            for f in fields(cls)
        }
        types = {"port": int, "remember": bool}
        is_usable = (
            all(type(value) is types.get(key, str) for key, value in values.items())
            and values["kind"] in ENGINES
            and values["id"]
        )
        return cls(**values) if is_usable else None


def split_password(url: str) -> tuple[str, str]:
    """Take the password out of a URL or ODBC connection string. Returns the rest and it."""
    if found := re.fullmatch(r"(\w[\w+.-]*://[^:/?#@]*):([^@]*)@(.*)", url, re.DOTALL):
        return f"{found[1]}@{found[3]}", found[2]
    if "://" not in url and (
        found := re.search(r"(?i)(?:^|;)\s*(?:pwd|password)\s*=\s*(\{(?:[^}]|\}\})*\}|[^;]*)", url)
    ):
        rest = (url[: found.start()] + url[found.end() :]).strip(";")
        value = found[1]
        return rest, value[1:-1].replace("}}", "}") if value.startswith("{") else value
    return url, ""


class RemoteTable(NamedTuple):
    """A table or view of a database outside the app."""

    schema: str
    name: str
    is_view: bool = False


class TableSelection:
    """Tables picked from any of a database's schemas, up to a limit for all of them together."""

    def __init__(self):
        self.limit: int | None = None  # None is no limit
        self._picked: dict[tuple[str, str], None] = {}  # (schema, name), in the order of picking

    def __len__(self) -> int:
        return len(self._picked)

    def __contains__(self, key: tuple[str, str]) -> bool:
        return key in self._picked

    def __iter__(self):
        return iter(self._picked)

    @property
    def is_full(self) -> bool:
        return self.limit is not None and len(self) >= self.limit

    @property
    def excess(self) -> int:
        """How many are too many, after the limit became lower."""
        return 0 if self.limit is None else max(0, len(self) - self.limit)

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
    """Tables of a database outside the app to bring into the workspace."""

    connection: DbConnection
    tables: tuple[tuple[str, str], ...]  # (schema, name)
    target_schema: str | None = None  # None keeps the schemas they are in
    is_live: bool = False  # leave them on the server, instead of copying them


def by_schema(tables: Iterable[RemoteTable]) -> dict[str, list[RemoteTable]]:
    """The tables of every schema, both in alphabetical order."""
    groups: dict[str, list[RemoteTable]] = {}
    for table in sorted(tables, key=lambda t: (t.schema.lower(), t.name.lower())):
        groups.setdefault(table.schema, []).append(table)
    return groups
