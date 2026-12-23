from dataclasses import dataclass

from services.live_server import LiveServer


@dataclass(frozen=True, eq=False)
class SaveTarget:
    """Where a new table can go: a schema of the user's database, or one on a server."""

    schema: str
    server: LiveServer | None = None

    @property
    def label(self) -> str:
        return self.schema if self.server is None else f"{self.server.name}: {self.schema}"
