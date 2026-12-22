from collections.abc import Callable

import pandas as pd

from controllers.grid_controller import GridController
from controllers.log_controller import LogController
from models.grid import GridContent, GridState
from models.history import Step
from models.workspace import WorkSpace
from views.result_split import ResultSplit


class ResultController(GridController):
    """A results panel: rows that a query or tool returned, apart from the data view."""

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
        if content is None:
            self.split.clear()
        else:
            self.split.open(content.title)

    def show_result(self, title: str, frame: pd.DataFrame):
        """Show new rows in the panel. Undo brings the previous ones back."""
        before = self.state.content
        after = GridContent(title, frame=frame)
        if self.show(after):
            size = int(frame.memory_usage(index=False).sum())
            self._remember(
                Step(title, undo=lambda: self.show(before), redo=lambda: self.show(after), size=size)
            )

    def restore(self):
        """Show the active database's results, after switching to it."""
        self.show(self.state.content)

    def reset(self):
        """Discard the results."""
        self.state.history.clear()
        self.show(None)
        self.on_history_changed()
