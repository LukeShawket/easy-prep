from collections.abc import Callable
from dataclasses import replace

import duckdb
import pandas as pd

from controllers.grid_controller import GridController
from controllers.log_controller import LogController
from models.catalog import Relation
from models.grid import GridContent, GridState
from services.metadata_reader import MetadataReader


class DataController(GridController):
    """The data view: tables of the database, and information about them."""

    def __init__(self, window, databases, log: LogController, on_schema_changed: Callable[[], None]):
        super().__init__(window, databases, log, window.dashboard_page.table_view)
        self._on_schema_changed = on_schema_changed

    @property
    def state(self) -> GridState:
        return self.work_space.data

    def _bring_up(self, content: GridContent | None):
        self.win.dashboard_page.show_table_view()

    def _on_table_renamed(self):
        self._on_schema_changed()

    def show_sheet(self, name: str) -> bool:
        """Open a table or view of the workspace."""
        try:
            self.work_space.select_sheet(name)
        except duckdb.Error as e:
            self.report_error(f"Could not open {name}", e)
            return False
        if not self.show(self.work_space.sheet_content(name)):
            return False
        self.log.info(f"Table: {name}")
        return True

    def show_current_table(self):
        """Go back to the table that is open, even if the view shows information about one."""
        self.win.dashboard_page.show_table_view()
        content, name = self.state.content, self.work_space.current_sheet_name
        if name and (content is None or content.sheet != name):
            self.show_sheet(name)

    def show_database_info(self):
        work_space = self.work_space
        self._show_metadata(
            f"Database info: {work_space.db_name}",
            lambda: MetadataReader.database_info(work_space.db, work_space.db_name),
        )

    def show_table_schema(self, relation: Relation):
        self._show_metadata(
            f"Schema: {relation.name}",
            lambda: MetadataReader.table_schema(self.work_space.db, relation),
        )

    def _show_metadata(self, title: str, read: Callable[[], pd.DataFrame]):
        try:
            frame = read()
        except duckdb.Error as e:
            self.report_error(f"Could not read {title}", e)
            return
        self.show(GridContent(title, frame=frame, read_only=True))
        self.log.info(title)

    # --- After SQL changed tables ---

    def reload_changed_tables(self):
        """Read the open table again, without bringing the data view up."""
        self.work_space.forget_data_history()
        self.on_history_changed()
        name, content = self.work_space.current_sheet_name, self.state.content
        if not name:
            if content is None:
                self.show(None, bring_up=False)  # the last table is gone
            return
        try:
            self.work_space.select_sheet(name)
            if not self.show(content, bring_up=False):
                self.show(replace(content, where="", order_by=None), bring_up=False)
        except duckdb.Error:  # the table was dropped
            self.work_space.close_sheet()
            self.show(None, bring_up=False)
