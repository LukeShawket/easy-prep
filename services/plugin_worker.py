"""Runs one tool on a table in a process of its own, away from the window.

Started by PluginProcess as a script, with a folder as its argument. The table comes in as
a Parquet file and the result leaves as one, so no rows pass through the app's memory.
Nothing here may import PyQt or anything else that is slow to load.
"""

import json
import pickle
import sys
import traceback
from importlib import import_module
from pathlib import Path
from time import perf_counter

SETUP = "setup.json"  # what is needed before anything can be imported
JOB = "job.pickle"  # which tool, and what was filled in
TABLE = "table.parquet"
PICKED = "picked_{}.parquet"  # the other tables that the tool was given
RESULT = "result.parquet"
STATUS = "status.json"  # how it ended. Missing if the process was cut short.


def run(folder: Path) -> dict:
    """Run the tool. Returns how that went, in values that fit in a JSON file."""
    job = pickle.loads((folder / JOB).read_bytes())

    import duckdb  # these take a while, so they are only loaded in this process
    import pandas as pd

    from services.plugin_schema import PluginSchema

    plugin = getattr(import_module(job["module"]), job["name"])()
    names = job["tables"]
    # Read by DuckDB, so that every column gets the type it has without this process too
    with duckdb.connect() as db:

        def read(file: str):
            return db.execute("SELECT * FROM read_parquet(?)", [str(folder / file)]).df()

        frame = read(TABLE)
        tables = None
        if names is not None:
            tables = {name: read(PICKED.format(number)) for number, name in enumerate(names)}
    PluginSchema.pass_values(plugin, job["values"], tables)

    start = perf_counter()
    try:
        result = plugin.start_app(df=frame, db=None)
    except SystemExit as e:
        raise RuntimeError(f"it tried to exit ({e})") from e
    finally:
        seconds = perf_counter() - start

    is_table = isinstance(result, pd.DataFrame)
    if is_table and len(result.columns):
        write_result(result, folder / RESULT)
    return {
        "seconds": seconds,
        "is_table": is_table,
        "columns": len(result.columns) if is_table else 0,
    }


def write_result(frame, path: Path):
    """Write a table. Columns that a Parquet file can't hold as they are become text."""
    import pyarrow as pa
    import pyarrow.parquet as pq

    arrays = [to_array(frame.iloc[:, i]) for i in range(len(frame.columns))]
    names = [str(name) for name in frame.columns]
    pq.write_table(pa.Table.from_arrays(arrays, names=names), path)


def to_array(column):
    import pandas as pd
    import pyarrow as pa

    odd_types = (pd.PeriodDtype, pd.IntervalDtype)
    if not isinstance(column.dtype, odd_types) and column.dtype.kind != "m":  # a duration
        try:
            array = pa.array(column, from_pandas=True)
            if not pa.types.is_duration(array.type) and not pa.types.is_null(array.type):
                return array.combine_chunks() if isinstance(array, pa.ChunkedArray) else array
        except (pa.ArrowException, TypeError, ValueError, OverflowError):
            pass  # such as numbers and text in one column
    is_empty = column.isna()
    return pa.array(
        [None if empty else str(value) for value, empty in zip(column, is_empty)], pa.string()
    )


def main(folder: Path):
    setup = json.loads((folder / SETUP).read_text(encoding="utf-8"))
    sys.path[:] = setup["path"]
    try:
        status = run(folder)
    except BaseException as e:  # a tool is anyone's code and can fail in any way
        status = {
            "error": str(e),
            "error_type": type(e).__name__,
            "traceback": traceback.format_exc(),
        }
    (folder / STATUS).write_text(json.dumps(status), encoding="utf-8")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
