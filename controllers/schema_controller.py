from collections.abc import Callable
from dataclasses import replace

import duckdb
import pandas as pd

from controllers.grid_controller import GridController
from controllers.log_controller import LogController
from models.catalog import Relation
from models.grid import GridContent, GridPage, GridState
from services.live_server import LiveServer
from services.metadata_reader import MetadataReader


class SchemaController(GridController):
    """The schema view: information about a table, or about the database."""

    def __init__(self, window, databases, log: LogController):
        self.page = window.dashboard_page.schema_page
        super().__init__(window, databases, log, self.page.table_view)

    @property
    def state(self) -> GridState:
        return self.work_space.schema

    def _bring_up(self, content: GridContent | None):
        self.win.dashboard_page.show_schema()

    def show(
        self, content: GridContent | None, bring_up: bool = True, page: GridPage | None = None
    ) -> bool:
        is_shown = super().show(content, bring_up, page)
        shown = self.state.content
        self.page.set_title(shown.title if shown else "")
        return is_shown

    def follow_table(self):
        """The view was opened by its tab: describe the open table, or what it showed before.

        What was asked for by name stays, until another table is opened.
        """
        work_space, content = self.work_space, self.state.content
        name = work_space.current_sheet_name
        if name in work_space.entries and (content is None or name != work_space.schema_sheet):
            self.show_table(work_space.relation(name), work_space.server_of(name))
        else:
            self.reload()

    def reload(self):
        """Read what is shown again, as it may have changed since."""
        content = self.state.content
        if content is not None and content.rerun is not None:
            content.rerun()

    def show_database_info(self):
        work_space = self.work_space
        self._describe(
            f"Database info: {work_space.db_name}",
            lambda: MetadataReader.database_info(
                work_space.db, work_space.db_name, len(work_space.pending_names())
            ),
            self.show_database_info,
        )

    def show_table(self, relation: Relation, server: LiveServer | None = None):
        """`server` is the one that the table is on, if it isn't in the database."""
        work_space = self.work_space
        if server is not None:
            table = server.table_of(relation)
            if table is not None:
                self._describe(
                    f"Schema: {'.'.join(relation)}",
                    lambda: pd.DataFrame(server.live[table], columns=["Column", "Type"]),
                    lambda: self.show_table(relation, server),
                )
            return
        if work_space.is_pending(relation.name) and not self.load_all(
            work_space.sheet_content(relation.name)
        ):
            return
        self._describe(
            f"Schema: {relation.name}",
            lambda: MetadataReader.table_schema(work_space.db, relation),
            lambda: self.show_table(relation),
        )

    def _describe(self, title: str, read: Callable[[], pd.DataFrame], again: Callable[[], None]):
        self.work_space.schema_sheet = self.work_space.current_sheet_name
        try:
            frame = read()
        except duckdb.Error as e:
            self.report_error(f"Could not read {title}", e)
            return
        old = self.state.content
        if old is not None and old.title == title:  # keeps its filter and sorting
            content = replace(old, frame=frame, rerun=again)
        else:
            content = GridContent(title, frame=frame, rerun=again)
        if self.show(content):
            self.log.info(title)
