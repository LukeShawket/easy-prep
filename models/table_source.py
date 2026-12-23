from collections.abc import Callable
from dataclasses import dataclass

from models.catalog import quote_name
from models.completion import TableInfo
from models.table_choice import TableChoice
from models.workspace import WorkSpace
from services.live_server import LiveServer


@dataclass(frozen=True)
class TableSource:
    """Where the rows of a table are that a tool's form offers."""

    choice: TableChoice
    table: TableInfo
    owner: WorkSpace | LiveServer  # its `db` can read the table, after prepare()

    @property
    def ref(self) -> str:
        return quote_name(*self.table.path)

    def prepare(self, check: Callable[[], None]):
        """Get rows that aren't there yet: of a server, or of an Excel sheet."""
        if isinstance(self.owner, LiveServer):
            self.owner.prepare(self.owner.find(self.table.schema, self.table.name), check)
        elif self.table.schema == "main":
            self.owner.load_sheets([self.table.name])
