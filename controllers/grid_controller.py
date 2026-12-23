from collections.abc import Callable
from dataclasses import replace
from typing import Any

import duckdb
import pandas as pd
from PyQt6.QtCore import Qt

from controllers.log_controller import LogController
from models.grid import GridContent, GridPage, GridState
from models.history import Step
from models.workspace import WorkSpace
from services.grid_reader import FilterError
from services.server_errors import ConnectionFailed
from services.sql_errors import short_error
from views.table_view import DataTableView


class GridController:
    """Decides what a table view shows, and applies what the user does in it.

    Each table view has a controller of its own, so none affects another.
    """

    def __init__(self, window, databases, log: LogController, view: DataTableView):
        self.win = window
        self.log = log
        self.databases = databases
        self.view = view
        self.on_history_changed: Callable[[], None] = lambda: None
        # Runs something that may be slow and returns its result. The app puts in one that
        # keeps the window responding meanwhile.
        self.run_task: Callable[..., Any] = lambda task, text, cancellation=None: task()

        view.filter_requested.connect(self.filter_rows)
        view.sort_requested.connect(self.sort_rows)
        view.page_requested.connect(self.go_to_page)
        view.column_rename_requested.connect(self.rename_column)
        view.undo_requested.connect(self.undo)
        view.redo_requested.connect(self.redo)
        # Queued: the cell's input box has to close before the table may reload
        view.model.cell_edited.connect(self.edit_cell, Qt.ConnectionType.QueuedConnection)

    @property
    def work_space(self) -> WorkSpace:
        return self.databases.active

    @property
    def state(self) -> GridState:
        """Content and undo steps of this view, for the active database."""
        raise NotImplementedError

    def _bring_up(self, content: GridContent | None):
        """Make the view visible after its content changed."""
        raise NotImplementedError

    def _on_table_changed(self):
        """React to a table of the database having other columns or more rows."""

    def load_all(self, content: GridContent | None) -> bool:
        """Get every row of an Excel sheet of which only the first ones were read.

        Returns False, after a report, if that fails.
        """
        name = content.sheet if content else None
        if not self.work_space.is_pending(name):
            return True
        work_space = self.work_space
        try:
            self.run_task(lambda: work_space.load_sheets([name]), f"Loading all rows of {name}...")
        except (OSError, ValueError, duckdb.Error) as e:
            self.report_error(f"Could not load {name}", e)
            return False
        self._on_table_changed()
        return True

    # --- Showing content ---

    def show(
        self, content: GridContent | None, bring_up: bool = True, page: GridPage | None = None
    ) -> bool:
        """Read a page of a content's rows and show it. Reports failures.

        `page` is given if it was read already, in the background.
        """
        try:
            size = self.databases.page_rows
            if content is None:
                page = GridPage()
            elif page is None and self.work_space.server_of(content.sheet) is not None:
                work_space = self.work_space  # and a server may take its time
                page = self.run_task(
                    lambda: work_space.read_page(content, size), f"Reading {content.title}..."
                )
            elif page is None:
                page = self.work_space.read_page(content, size)
        except FilterError as e:
            self.view.show_filter_error(str(e))
            self.log.error(f"The filter could not be used: {e}", e)
            return False
        except (OSError, ValueError, ConnectionFailed, duckdb.Error) as e:
            self.report_error(f"Could not open {content.title}", e)
            return False
        self.state.content = replace(content, page=page.page) if content else None
        self.view.show_page(content, page)
        if bring_up:
            self._bring_up(content)
        return True

    def fit_page_size(self):
        """Show the page that has the rows on screen, after the size of pages changed."""
        content = self.state.content
        if content is not None:
            page = self.view.model.page.first_row // self.databases.page_rows
            self.show(replace(content, page=page), bring_up=False)

    def report_error(self, what: str, error: Exception):
        self.log.error(f"{what}: {short_error(error)}", error)

    def read_all_rows(self, limit: int | None = None) -> pd.DataFrame | None:
        """Every row (or the first ones) that the view shows, on any page.

        None, after a report, if they can't be read.
        """
        if self.state.content is None:
            return pd.DataFrame()
        if not self.load_all(self.state.content):
            return None
        work_space, content = self.work_space, self.state.content
        try:
            return self.run_task(lambda: work_space.read_all(content, limit), "Reading the rows...")
        except (OSError, ValueError, ConnectionFailed, duckdb.Error) as e:
            self.report_error("Could not read the rows", e)
            return None

    # --- Filter, sort and pages ---

    def filter_rows(self, where: str):
        content = self.state.content
        if content is None or (where and not self.load_all(content)):
            return
        if self.show(replace(content, where=where, page=0)):
            count = self.view.model.page.total_rows
            text = f"{count:,} rows match the filter" if where else f"Showing all {count:,} rows"
            self.log.info(text)

    def sort_rows(self, column: int):
        """Sort up, then down, then not at all."""
        content = self.state.content
        if content is None or not self.load_all(content):
            return
        if content.order_by != column:
            sorting = {"order_by": column, "descending": False}
        elif not content.descending:
            sorting = {"descending": True}
        else:
            sorting = {"order_by": None, "descending": False}
        self.show(replace(content, page=0, **sorting))

    def go_to_page(self, page: int):
        content, shown = self.state.content, self.view.model.page
        if content is None or (page > 0 and not self.load_all(content)):
            return
        if shown.is_preview and len(shown.rows) < self.databases.page_rows:
            page = 0  # the preview had fewer rows than a page, so the rest of it comes first
        self.show(replace(content, page=page))

    # --- Editing ---

    def edit_cell(self, row_id: int, column: int, text: str):
        content = self.state.content
        if content is None or not content.is_editable or not self.load_all(content):
            return
        try:
            step = self.work_space.edit_cell(content, row_id, column, text or None)
        except (duckdb.Error, ValueError, LookupError) as e:
            self.report_error("Could not change the cell", e)
            return
        self.show(content)
        self._remember(self._shown_with(step, content))
        name = self.view.model.column_names()[column]
        self.log.info(f'Changed "{name}" in {content.title}')

    def rename_column(self, column: int, new_name: str):
        content = self.state.content
        if content is None or not content.is_editable or not self.load_all(content):
            return
        old_name = self.view.model.column_names()[column]

        def rename(name: str):
            self.work_space.rename_column(content, column, name)
            self._show_after_change(content)

        try:
            rename(new_name)
        except duckdb.Error as e:
            self.report_error("Rename failed", e)
            return
        self._remember(
            Step(
                f'renaming "{old_name}"',
                undo=lambda: rename(old_name),
                redo=lambda: rename(new_name),
            )
        )
        self.log.info(f'Renamed column "{old_name}" → "{new_name}"')

    def _show_after_change(self, content: GridContent):
        if not self.show(content):
            self.show(replace(content, where=""))  # the filter uses the old name
        if content.sheet is not None:
            self._on_table_changed()

    # --- Undo and redo ---

    def undo(self):
        history = self.state.history
        self._travel(history.undo_label, history.undo, "Undid")

    def redo(self):
        history = self.state.history
        self._travel(history.redo_label, history.redo, "Redid")

    def _travel(self, label: str, move: Callable[[], None], verb: str):
        if not label:
            return
        try:
            move()
        except (OSError, duckdb.Error, ValueError, LookupError) as e:
            self.report_error("That can't be undone or redone", e)
        else:
            self.log.info(f"{verb} {label}")
        self.on_history_changed()

    def _shown_with(self, step: Step, content: GridContent) -> Step:
        """The same step, which also brings its table back on screen."""

        def then_show(action: Callable[[], None]):
            action()
            self.show(content)

        return replace(
            step, undo=lambda: then_show(step.undo), redo=lambda: then_show(step.redo)
        )

    def _remember(self, step: Step):
        self.state.history.add(step)
        self.on_history_changed()
