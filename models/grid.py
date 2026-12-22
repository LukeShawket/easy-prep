from dataclasses import dataclass, field

import pandas as pd

from models.history import History


@dataclass(frozen=True, eq=False)
class GridContent:
    """What a table view is showing: a table of the database, or a result.

    Exactly one of `sheet` and `frame` is set.
    """

    title: str
    sheet: str | None = None  # name of a workspace sheet, read from the database
    frame: pd.DataFrame | None = None  # rows held in memory, such as a query result
    read_only: bool = False
    where: str = ""  # SQL condition typed in the filter bar
    order_by: int | None = None  # index of the sorted column
    descending: bool = False
    page: int = 0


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


@dataclass(eq=False)
class GridState:
    """What one of the app's tables shows, and the steps that can be undone in it."""

    content: GridContent | None = None
    history: History = field(default_factory=History)
