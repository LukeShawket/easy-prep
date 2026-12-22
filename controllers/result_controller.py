from collections.abc import Callable

import pandas as pd

from controllers.grid_controller import GridController
from controllers.log_controller import LogController
from models.grid import GridContent, GridState
from models.history import Step
from models.run_log import RunEntry
from models.workspace import WorkSpace
from services.memory import release_memory
from views.result_split import ResultSplit


class ResultController(GridController):
    """A results panel: rows that a query or tool returned, apart from the data view."""

    # Results live in memory. Larger ones are let go as soon as another takes their place,
    # instead of being kept for undo.
    MAX_UNDO_BYTES = 32 * 1024 * 1024

    def __init__(
        self,
        window,
        databases,
        log: LogController,
        split: ResultSplit,
        get_state: Callable[[WorkSpace], GridState],
    ):
        super().__init__(window, databases, log, split.table_view)
        self.split = split
        self._get_state = get_state

    @property
    def state(self) -> GridState:
        return self._get_state(self.work_space)

    def _bring_up(self, content: GridContent | None):
        self.split.set_log(self.state.runs)
        if content is not None:
            self.split.open(content.title)
        elif self.state.shows_log:
            self.split.open_log()
        else:
            self.split.clear()

    def log_run(self, entry: RunEntry):
        """Add a line to the log. The panel shows it with the next result or show_log_only()."""
        self.state.add_run(entry)

    def show_log_only(self):
        """The last run made no table, so show what happened instead."""
        state = self.state
        state.history.clear()  # these keep the rows of earlier results in memory
        state.shows_log = True
        self.show(None)
        self.on_history_changed()
        release_memory()

    def reload(self):
        """Run what made the result on screen again."""
        content = self.state.content
        if content is not None and content.rerun is not None:
            content.rerun()

    def show_result(self, title: str, frame: pd.DataFrame, rerun: Callable[[], None]):
        """Show new rows in the panel. Undo brings the previous ones back."""
        before = self.state.content
        after = GridContent(title, frame=frame, rerun=rerun)
        if self.show(after):
            self.state.shows_log = False
            if self._size(before) + self._size(after) > self.MAX_UNDO_BYTES:
                self.state.history.clear()
                self.on_history_changed()
                del before
                release_memory()
                return
            self._remember(
                Step(
                    title,
                    undo=lambda: self.show(before),
                    redo=lambda: self.show(after),
                    size=self._size(after),
                )
            )

    @staticmethod
    def _size(content: GridContent | None) -> int:
        if content is None or content.frame is None:
            return 0
        return int(content.frame.memory_usage(index=False).sum())

    def restore(self):
        """Show the active database's results, after switching to it."""
        self.show(self.state.content)

    def reset(self):
        """Discard the results."""
        self.state.history.clear()
        self.state.shows_log = False
        self.show(None)
        self.on_history_changed()
        release_memory()
