from collections.abc import Callable
from dataclasses import dataclass, field

import pandas as pd

from models.history import History
from models.run_log import RunEntry
from services.result_table import ResultTable


@dataclass(frozen=True, eq=False)
class GridContent:
    """What a table view is showing: a table of the database, or a result.

    Exactly one of `sheet`, `frame` and `table` is set.
    """

    title: str
    sheet: str | None = None  # name of a workspace sheet, read from the database
    frame: pd.DataFrame | None = None  # rows held in memory, such as a query result
    table: ResultTable | None = None  # rows on disk, such as a tool's result for a large table
    read_only: bool = False  # results always are: see is_editable
    where: str = ""  # SQL condition typed in the filter bar
    order_by: int | None = None  # index of the sorted column
    descending: bool = False
    page: int = 0
    rerun: Callable[[], None] | None = None  # runs what made this result again

    @property
    def is_editable(self) -> bool:
        """Only tables of the database are. What a query or tool returned stays as it is."""
        return self.sheet is not None and not self.read_only


@dataclass(eq=False)
class GridPage:
    """One page of rows, ready to display."""

    rows: pd.DataFrame = field(default_factory=pd.DataFrame)
    row_ids: list[int] = field(default_factory=list)  # identify the rows when editing
    first_row: int = 0  # position of the page's first row among all rows
    total_rows: int = 0
    page: int = 0
    page_count: int = 1
    can_edit: bool = False
    is_preview: bool = False  # the first rows of an Excel sheet that isn't loaded yet
    is_estimate: bool = False  # total_rows is only what the file claims


@dataclass(eq=False)
class GridState:
    """What one of the app's tables shows, and the steps that can be undone in it."""

    content: GridContent | None = None
    history: History = field(default_factory=History)
    # Only for results of queries and tools
    runs: list[RunEntry] = field(default_factory=list)  # newest first
    shows_log: bool = False  # the last run returned no rows, so only the log is open

    MAX_RUNS = 200

    def add_run(self, entry: RunEntry):
        self.runs.insert(0, entry)
        del self.runs[self.MAX_RUNS :]
