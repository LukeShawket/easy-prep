from collections.abc import Callable
from dataclasses import dataclass


@dataclass(frozen=True)
class Step:
    """Something the user did, and how to take it back and do it again."""

    label: str  # completes "Undo ..."
    undo: Callable[[], None]
    redo: Callable[[], None]
    size: int = 0  # bytes of data that the step keeps in memory


class History:
    """Undo and redo stacks. The oldest steps are dropped to limit memory use."""

    MAX_STEPS = 100
    MAX_BYTES = 500 * 1024 * 1024

    def __init__(self):
        self._done: list[Step] = []
        self._undone: list[Step] = []

    @property
    def undo_label(self) -> str:
        """What undo would take back, "" if there is nothing."""
        return self._done[-1].label if self._done else ""

    @property
    def redo_label(self) -> str:
        return self._undone[-1].label if self._undone else ""

    def add(self, step: Step):
        """Remember a step that was just done."""
        self._undone.clear()
        self._done.append(step)
        while len(self._done) > 1 and (
            len(self._done) > self.MAX_STEPS
            or sum(step.size for step in self._done) > self.MAX_BYTES
        ):
            self._done.pop(0)

    def undo(self):
        """Take back the last step. If that fails, the history stays as it was."""
        if self._done:
            self._done[-1].undo()
            self._undone.append(self._done.pop())

    def redo(self):
        if self._undone:
            self._undone[-1].redo()
            self._done.append(self._undone.pop())

    def clear(self):
        self._done.clear()
        self._undone.clear()
