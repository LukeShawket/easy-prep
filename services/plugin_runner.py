import inspect
import re
from dataclasses import dataclass
from time import perf_counter
from typing import Any

import pandas as pd

from services.cancellation import Cancellation
from services.plugin_process import PluginProcess
from services.plugin_schema import PluginSchema
from services.result_table import ResultTable


@dataclass
class PluginRun:
    """What happened while a tool ran. Filled in as it goes, so it is also there after a failure."""

    checked: int = 0  # rows it was given
    seconds: float = 0.0
    # At most one of these is set, and neither if it returned no table
    frame: pd.DataFrame | None = None
    table: ResultTable | None = None  # the result of a tool that ran in a process of its own
    has_started: bool = False

    @property
    def result_rows(self) -> int | None:
        """How many rows it returned, None if it returned no table."""
        if self.table is not None:
            return self.table.rows
        return None if self.frame is None else len(self.frame)


class PluginRunner:
    """Runs tools. Meant for a background thread, so nothing here touches the window."""

    # From this many rows on, a tool gets a process of its own. Starting that takes about a
    # second, which isn't worth it for less.
    ISOLATED_ROWS = 50_000

    @classmethod
    def needs_process(cls, plugin, values: dict[Any, Any], rows: int) -> bool:
        """Whether a tool should run outside the app.

        One that uses the database can't: DuckDB lets only one process have the file open.
        """
        return (
            rows >= cls.ISOLATED_ROWS
            and not cls.uses_database(plugin)
            and PluginProcess.can_run(plugin, values)
        )

    @staticmethod
    def run_isolated(
        plugin,
        values: dict[Any, Any],
        rows: int,
        process: PluginProcess,
        run: PluginRun,
        check,
        tables: list[str] | None = None,
    ):
        """Start a tool on the table that was written for the process.

        `check` is called while it runs, and can raise to stop it.
        """
        run.checked, run.has_started = rows, True
        start = perf_counter()
        try:
            result = process.run(plugin, values, check, tables)
        except BaseException:
            run.seconds = perf_counter() - start
            raise
        run.seconds = result.seconds
        if result.path is not None:
            table = ResultTable(result.path)
            try:
                check()
            except BaseException:
                table.close()
                raise
            run.table = table
        elif result.is_table:
            run.frame = pd.DataFrame()

    @staticmethod
    def run(
        plugin,
        values: dict[Any, Any],
        df: pd.DataFrame,
        db,
        run: PluginRun,
        cancellation: Cancellation,
        tables: dict[str, pd.DataFrame] | None = None,
    ):
        """Start a tool on a table, and put what it does into `run`."""
        run.checked, run.has_started = len(df), True
        start = perf_counter()
        try:
            PluginSchema.pass_values(plugin, values, tables)
            result = plugin.start_app(df=df, db=db)
        except SystemExit as e:  # must end the tool only, not the app
            raise RuntimeError(f"it tried to exit ({e})") from e
        finally:
            run.seconds = perf_counter() - start
        cancellation.check()  # a tool can't be cut short, but its result can be left out
        run.frame = result if isinstance(result, pd.DataFrame) else None

    @staticmethod
    def uses_database(plugin) -> bool:
        """Whether a tool may read other tables than the one it is given."""
        try:
            source = inspect.getsource(type(plugin))
            arguments = inspect.signature(plugin.start_app).parameters
        except (OSError, TypeError, ValueError):
            return True
        # The argument's own name counts as one
        return len(re.findall(r"\bdb\b", source)) > ("db" in arguments)
