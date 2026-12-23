from collections.abc import Callable
from threading import Event


class TaskCancelled(Exception):
    """The user stopped a task before it was done."""

    def __init__(self):
        super().__init__("Cancelled")


class Cancellation:
    """Lets the user stop a task that is running on another thread.

    `interrupt` cuts short what the task is doing. The task itself calls check()
    between its steps, which ends it there once it was cancelled.
    """

    def __init__(self, interrupt: Callable[[], None]):
        self._interrupt = interrupt
        self._requested = Event()

    @property
    def is_requested(self) -> bool:
        return self._requested.is_set()

    def request(self):
        """May be called again, in case the task was between two steps the first time."""
        self._requested.set()
        self._interrupt()

    def check(self):
        if self.is_requested:
            raise TaskCancelled

    def run(self, task: Callable):
        """Run the task. However it fails after a request, that counts as cancelled."""
        try:
            return task()
        except Exception as e:
            if self.is_requested:
                raise TaskCancelled from e
            raise
