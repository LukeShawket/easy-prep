import re
from dataclasses import asdict
from pathlib import Path
from threading import Lock

from models.db_connection import DbConnection
from services.json_store import JsonStore
from services.live_server import LiveServer, open_server
from services.password_store import PasswordStore
from services.server_errors import ConnectionFailed


class DbConnector:
    """Remembers databases outside the app, and keeps the connections to them.

    Connecting can take long, so it belongs in a background thread.
    """

    def __init__(self, path: Path | None = None, passwords: PasswordStore | None = None):
        self.path = path or Path.home() / ".easyprep" / "connections.json"
        self.passwords = passwords or PasswordStore()
        self._open: dict[str, LiveServer] = {}  # by the id of the connection
        self._lock = Lock()  # for connecting: the window may have been closed and opened again
        self._is_closed = False
        saved = JsonStore.read(self.path).get("connections")
        found = map(DbConnection.from_saved, saved if isinstance(saved, list) else [])
        self.connections = [connection for connection in found if connection is not None]

    # --- The list of connections ---

    def find(self, connection_id: str) -> DbConnection | None:
        return next((c for c in self.connections if c.id == connection_id), None)

    def save(self, connection: DbConnection, password: str | None = None) -> bool:
        """Add a connection, or change the one with its id. None leaves the password as it is.

        Returns False if the password can only be kept until the app closes, against the
        user's wish.
        """
        if connection.has_visible_secret:
            raise ConnectionFailed("Put the password in the field for it, so it isn't saved as text.")
        self.disconnect(connection)
        old = self.find(connection.id)
        if password is None and old is not None and old.remember != connection.remember:
            password = self.passwords.find(connection.id)
        if old is not None:
            self.connections[self.connections.index(old)] = connection
        else:
            self.connections.append(connection)
        self._write()
        return password is None or self.passwords.save(
            connection.id, password, connection.remember
        )

    def remove(self, connection: DbConnection):
        self.disconnect(connection)
        self.connections = [other for other in self.connections if other.id != connection.id]
        self._write()
        self.passwords.delete(connection.id)

    def _write(self):
        if not JsonStore.write(self.path, {"connections": [asdict(c) for c in self.connections]}):
            raise ConnectionFailed(f"{self.path} could not be written")

    def needs_password(self, connection: DbConnection) -> bool:
        """Whether the user has to be asked for it, because it wasn't or can't be remembered."""
        return connection.uses_password and self.passwords.find(connection.id) is None

    # --- Connecting ---

    def test(self, connection: DbConnection, password: str | None = None) -> LiveServer:
        """Try a connection. Returns the server, closed, with what was found there."""
        if password is None:
            password = self.passwords.get(connection.id)
        server = open_server(connection, self._alias(connection), password)
        server.close()
        return server

    def connect(self, connection: DbConnection, password: str | None = None) -> LiveServer:
        """Connect, and list the server's tables. A password that is given and works is kept."""
        with self._lock:
            self.disconnect(connection)
            known = self.passwords.get(connection.id) if password is None else password
            server = open_server(connection, self._alias(connection), known)
            if password is not None:
                self.passwords.save(connection.id, password, connection.remember)
            if self._is_closed:
                server.close()
                raise InterruptedError("the app is closing")
            self._open[connection.id] = server
            return server

    def _alias(self, connection: DbConnection) -> str:
        """What SQL calls the server. The ending tells it from the user's own schemas."""
        base = re.sub(r"[^a-z0-9_]+", "_", connection.name.lower()).strip("_") or "server"
        base = f"{'s_' if base[0].isdigit() else ''}{base}_live"
        taken = {s.alias for key, s in self._open.items() if key != connection.id}
        alias, number = base, 2
        while alias in taken:
            alias = f"{base}_{number}"
            number += 1
        return alias

    def disconnect(self, connection: DbConnection):
        server = self._open.pop(connection.id, None)
        if server is not None:
            server.close()

    def server(self, connection: DbConnection) -> LiveServer | None:
        """The open connection, None if there is none."""
        return self._open.get(connection.id)

    @property
    def servers(self) -> list[LiveServer]:
        return list(self._open.values())

    def servers_in(self, sql: str) -> list[LiveServer]:
        """The connected servers that some SQL uses."""
        return [server for server in self.servers if server.is_named_in(sql)]

    def interrupt(self):
        for server in self.servers:
            server.interrupt()

    def close(self):
        self._is_closed = True
        for server in self.servers:
            server.close()
        self._open.clear()
