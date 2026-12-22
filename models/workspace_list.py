import os
from itertools import count
from pathlib import Path

from models.workspace import WorkSpace


class WorkSpaceList:
    """The databases that are open. One of them is active: the app works on that one."""

    def __init__(self):
        self.active = WorkSpace()  # holds no database until a file is opened
        self.page_rows = 100  # rows that a table shows at a time
        self._open: dict[int, WorkSpace] = {}
        self._keys = count(1)
        self._imported: set[str] = set()  # files of the user, which must stay as they are

    def items(self) -> list[tuple[int, WorkSpace]]:
        """Every open database with the key that select() takes."""
        return list(self._open.items())

    def add(self, work_space: WorkSpace):
        """Add an opened database and make it the active one."""
        self._open[next(self._keys)] = work_space
        self.active = work_space

    def select(self, key: int):
        self.active = self._open[key]

    def get(self, key: int) -> WorkSpace:
        return self._open[key]

    def remove(self, key: int):
        """Take a database off the list. If it was active, one next to it takes over."""
        keys = list(self._open)
        position = keys.index(key)
        if self._open.pop(key) is self.active:
            keys.pop(position)
            self.active = self._open[keys[max(0, position - 1)]] if keys else WorkSpace()

    # --- Files that data was imported from ---

    def protect(self, paths: list[str]):
        """Remember files as originals, for as long as the app runs."""
        self._imported.update(self._normal(path) for path in paths)

    def check_not_original(self, path: str | Path):
        """Raise ValueError if writing to a path would replace an imported file."""
        if self._normal(path) in self._imported:
            raise ValueError(
                f'"{Path(path).name}" is an original file that you imported, '
                "so it can't be replaced. Pick another name or folder."
            )

    # --- Finding databases ---

    def find(self, path: str | Path) -> int | None:
        """Key of the database that was opened from a path, if it still is open."""
        wanted = self._normal(path)
        for key, work_space in self._open.items():
            if work_space.source_path and self._normal(work_space.source_path) == wanted:
                return key
        return None

    def find_blank(self) -> int | None:
        """Key of an open temporary database that is still empty."""
        return next((key for key, work_space in self._open.items() if work_space.is_blank), None)

    def unused_name(self, name: str) -> str:
        """The name itself, or with a number if an open database already has it."""
        taken = {work_space.db_name.lower() for work_space in self._open.values()}
        candidate, number = name, 2
        while candidate.lower() in taken:
            candidate = f"{name}_{number}"
            number += 1
        return candidate

    @staticmethod
    def _normal(path: str | Path) -> str:
        return os.path.normcase(os.path.realpath(path))
