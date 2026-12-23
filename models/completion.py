from dataclasses import dataclass, field


@dataclass(frozen=True)
class CompletionItem:
    """One suggestion for the SQL editor."""

    label: str  # what the list shows
    insert_text: str  # what is typed when it is picked, quoted if SQL needs it
    kind: str  # "keyword", "function", "table", "view", "schema", "alias" or "column"
    detail: str = ""  # such as a column's type


@dataclass(frozen=True)
class ColumnInfo:
    name: str
    data_type: str


@dataclass(frozen=True)
class TableInfo:
    schema: str
    name: str
    kind: str  # "table" or "view"
    columns: tuple[ColumnInfo, ...] = ()
    server: str = ""  # what SQL calls the server it is on, "" for the user's own tables

    @property
    def path(self) -> tuple[str, ...]:
        """Its name, with as much before it as SQL needs."""
        if self.server:
            return self.server, self.schema, self.name
        return (self.name,) if self.schema == "main" else (self.schema, self.name)

    @property
    def full_name(self) -> str:
        return ".".join(self.path)


@dataclass(frozen=True)
class SchemaSnapshot:
    """What the database held when it was last read."""

    tables: tuple[TableInfo, ...] = ()
    reserved_words: frozenset[str] = field(default_factory=frozenset)

    def find_table(self, name: str, schema: str | None = None) -> TableInfo | None:
        """Look a table up the way SQL does, ignoring letter case."""
        matches = [
            table
            for table in self.tables
            if table.name.lower() == name.lower()
            and (schema is None or table.schema.lower() == schema.lower())
        ]
        # Without a schema, SQL looks in "main" first
        matches.sort(key=lambda table: (table.server != "", table.schema != "main"))
        return matches[0] if matches else None

    @property
    def schemas(self) -> list[str]:
        return sorted({table.schema for table in self.tables if not table.server})
