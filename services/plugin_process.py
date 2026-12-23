import inspect
import json
import pickle
import subprocess
import sys
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from services import plugin_worker as worker

ROOT = Path(__file__).resolve().parent.parent


class PluginError(Exception):
    """A tool failed in its own process. The traceback from there is in a note."""


@dataclass(frozen=True)
class ProcessResult:
    seconds: float  # that the tool itself took
    is_table: bool
    path: Path | None  # the Parquet file with the rows, None for a table without columns


class PluginProcess:
    """Runs a tool in another process, so that its work can't hold up the window.

    Python runs one thread at a time, and a tool that keeps pandas busy leaves few turns for
    the window's own. Use it as a context manager: its files are gone after it, however it ends.
    """

    POLL_SECONDS = 0.05

    def __init__(self):
        self._temp = tempfile.TemporaryDirectory(prefix="easy_prep_tool_", ignore_cleanup_errors=True)
        self.folder = Path(self._temp.name)

    def __enter__(self) -> "PluginProcess":
        return self

    def __exit__(self, *_):
        self._temp.cleanup()

    @property
    def table_path(self) -> Path:
        """Where the table for the tool has to be written before run()."""
        return self.folder / worker.TABLE

    def picked_path(self, number: int) -> Path:
        """The same for the other tables that the tool is given, in their order."""
        return self.folder / worker.PICKED.format(number)

    @staticmethod
    def can_run(plugin, values: dict[Any, Any]) -> bool:
        """Whether another process can load this tool and what was filled in."""
        if getattr(sys, "frozen", False):
            return False  # there is no Python to start
        kind = type(plugin)
        module = sys.modules.get(kind.__module__)
        if kind.__module__ == "__main__" or getattr(module, kind.__name__, None) is not kind:
            return False
        try:
            inspect.getfile(kind)
            pickle.dumps(values)
        except (OSError, TypeError, AttributeError, pickle.PicklingError):
            return False
        return True

    def run(
        self,
        plugin,
        values: dict[Any, Any],
        check: Callable[[], None],
        tables: list[str] | None = None,
    ) -> ProcessResult:
        """Run the tool on the table. `check` is called all the while, and can raise to stop it.

        `tables` are the names of the others that were written, None if it takes no others.
        """
        kind = type(plugin)
        paths = [*sys.path]
        if str(ROOT) not in paths:
            paths.insert(0, str(ROOT))
        (self.folder / worker.SETUP).write_text(json.dumps({"path": paths}), encoding="utf-8")
        job = {
            "module": kind.__module__,
            "name": kind.__name__,
            "values": values,
            "tables": tables,
        }
        (self.folder / worker.JOB).write_bytes(pickle.dumps(job))

        process = subprocess.Popen(
            [sys.executable, str(Path(worker.__file__).resolve()), str(self.folder)],
            stdin=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),  # only on Windows
        )
        try:
            while True:
                try:
                    process.wait(self.POLL_SECONDS)
                    break
                except subprocess.TimeoutExpired:
                    check()
        except BaseException:
            process.kill()
            process.wait()  # its files can only be deleted after it ended
            raise
        check()
        return self._read_result(process.returncode)

    def _read_result(self, exit_code: int) -> ProcessResult:
        try:
            status = json.loads((self.folder / worker.STATUS).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise PluginError(
                f"its process ended too early (code {exit_code}). It may have run out of memory"
            ) from None
        if "error" in status:
            error = PluginError(status["error"] or status["error_type"])
            error.add_note(status["traceback"])
            raise error
        path = self.folder / worker.RESULT
        return ProcessResult(
            status["seconds"], status["is_table"], path if status["columns"] else None
        )
