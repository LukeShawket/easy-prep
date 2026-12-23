from collections.abc import Callable
from dataclasses import replace

import duckdb
import pandas as pd

from controllers.grid_controller import GridController
from controllers.log_controller import LogController
from models.catalog import Relation
from models.grid import GridContent, GridPage, GridState
from models.history import Step
from services.metadata_reader import MetadataReader
from services.table_changer import TableChanger
from views.confirm_dialog import ConfirmDialog


class DataController(GridController):
    """The data view: tables of the database, and information about them."""

    def __init__(self, window, databases, log: LogController, on_schema_changed: Callable[[], None]):
        super().__init__(window, databases, log, window.dashboard_page.table_view)
        self._on_schema_changed = on_schema_changed
        self.view.type_change_requested.connect(self.change_type)
        self.view.column_drop_requested.connect(self.drop_column)
        self.view.rows_drop_requested.connect(self.drop_rows)

    @property
    def state(self) -> GridState:
        return self.work_space.data

    def _bring_up(self, content: GridContent | None):
        self.win.dashboard_page.show_table_view()

    def _on_table_changed(self):
        self._on_schema_changed()

    def show_sheet(self, name: str) -> bool:
        """Open a table or view of the workspace."""
        work_space = self.work_space
        try:
            if work_space.is_pending(name):  # its first rows come from the Excel file
                self.run_task(lambda: work_space.select_sheet(name), f"Opening {name}...")
            else:
                work_space.select_sheet(name)
        except (OSError, ValueError, duckdb.Error) as e:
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
            lambda: MetadataReader.database_info(
                work_space.db, work_space.db_name, len(work_space.pending_names())
            ),
        )

    def show_table_schema(self, relation: Relation):
        name = relation.name
        if self.work_space.is_pending(name) and not self.load_all(
            self.work_space.sheet_content(name)
        ):
            return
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

    # --- Changing columns and rows ---

    def change_type(self, column: int, type_id: str):
        content = self._content_to_change()
        if content is None:
            return
        work_space, sheet = self.work_space, content.sheet
        name = self.view.model.column_names()[column]
        label = TableChanger.column_type(type_id).label
        try:
            count, example = self.run_task(
                lambda: work_space.count_misfits(sheet, column, type_id), f'Checking "{name}"...'
            )
        except (OSError, ValueError, duckdb.Error) as e:
            self.report_error(f'Could not change "{name}" to {label.lower()}', e)
            return
        warning = ""
        if count:
            values = "1 value doesn't" if count == 1 else f"{count:,} values don't"
            warning = (
                f'{values} fit the type "{label}", such as "{example[:60]}". '
                "They will become empty cells."
            )
        self._change(
            content,
            content,
            lambda: work_space.change_type(sheet, column, type_id),
            title="Change Type",
            warning=warning,
            done=f'Changed "{name}" to {label.lower()}',
        )

    def drop_column(self, column: int):
        content = self._content_to_change()
        if content is None:
            return
        work_space, name = self.work_space, self.view.model.column_names()[column]
        order_by = content.order_by
        if order_by == column:
            order_by = None
        elif order_by is not None and order_by > column:
            order_by -= 1
        self._change(
            content,
            replace(content, order_by=order_by),
            lambda: work_space.drop_column(content.sheet, column),
            title="Drop Column",
            done=f'Dropped column "{name}"',
        )

    def drop_rows(self, row_ids: list[int]):
        content = self._content_to_change()
        if content is None or not row_ids:
            return
        work_space = self.work_space
        self._change(
            content,
            content,
            lambda: work_space.drop_rows(content.sheet, row_ids),
            title="Drop Row" if len(row_ids) == 1 else "Drop Rows",
            done="Dropped 1 row" if len(row_ids) == 1 else f"Dropped {len(row_ids):,} rows",
        )

    def _content_to_change(self) -> GridContent | None:
        """The table on screen, once all of it is in the database."""
        content = self.state.content
        if content is None or content.sheet is None or not self.load_all(content):
            return None
        return content

    def _change(
        self,
        before: GridContent,
        after: GridContent,
        change: Callable[[], Step | None],
        title: str,
        done: str,
        warning: str = "",
    ):
        """Change the open table, after a question if something would be lost for good."""
        try:
            can_undo = self.work_space.can_undo_changes(before.sheet)
        except duckdb.Error as e:
            self.report_error(f"{title} failed", e)
            return
        if not can_undo:
            warning = (
                f"{warning}\n\nThis table has keys, indexes or other rules, "
                "so this change can't be undone."
            ).strip()
        if warning and not ConfirmDialog.ask(self.win, title, warning, title, "triangle-alert"):
            return

        try:
            step = self.run_task(change, f"{title}...")
        except (OSError, ValueError, LookupError, duckdb.Error) as e:
            self.report_error(f"{title} failed", e)
            return
        self._show_after_change(after)
        if step is None:
            self.on_history_changed()
        else:
            self._remember(self._as_background_step(step, before, after))
        self.log.info(done)

    def _as_background_step(self, step: Step, before: GridContent, after: GridContent) -> Step:
        def then_show(action: Callable[[], None], content: GridContent, verb: str):
            self.run_task(action, f"{verb} {step.label}...")
            self._show_after_change(content)

        return replace(
            step,
            undo=lambda: then_show(step.undo, before, "Undoing"),
            redo=lambda: then_show(step.redo, after, "Redoing"),
        )

    # --- After SQL changed tables ---

    def show_loaded(self, page: GridPage | None = None):
        """Show the open table again, after more rows of it were loaded from an Excel file."""
        self.show(self.state.content, bring_up=False, page=page)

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
