import inspect
import re
from dataclasses import dataclass
from time import perf_counter
from typing import Any

import pandas as pd

from services.cancellation import Cancellation
from services.plugin_schema import PluginSchema


@dataclass
class PluginRun:
    """What happened while a tool ran. Filled in as it goes, so it is also there after a failure."""

    checked: int = 0  # rows it was given
    seconds: float = 0.0
    frame: pd.DataFrame | None = None  # None if it returned no table
    has_started: bool = False


class PluginRunner:
    """Runs tools. Meant for a background thread, so nothing here touches the window."""

    @staticmethod
    def run(plugin, values: dict[Any, Any], df: pd.DataFrame, db, run: PluginRun, cancellation: Cancellation):
        """Start a tool on a table, and put what it does into `run`."""
        run.checked, run.has_started = len(df), True
        start = perf_counter()
        try:
            PluginSchema.pass_values(plugin, values)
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
        except (OSError, TypeError):
            return True
        return len(re.findall(r"\bdb\b", source)) > 1  # once is only the argument's name
