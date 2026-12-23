import tempfile
from pathlib import Path

import duckdb

from services.database_files import DatabaseFiles


class ResultTable:
    """A large result of a tool, kept on disk instead of in memory.

    It has a DuckDB database of its own. So it never ends up in the user's database, nor
    in the way of their SQL, and its space is free again as soon as it is closed.
    """

    REF = '"result"'

    def __init__(self, parquet: Path):
        """Copies the rows out of a Parquet file, which isn't needed after that."""
        self._folder = Path(tempfile.mkdtemp(prefix="easy_prep_result_"))
        self.db: duckdb.DuckDBPyConnection | None = None
        try:
            self.db = duckdb.connect(str(self._folder / "rows.duckdb"))
            self.db.execute(
                f"CREATE OR REPLACE TABLE {self.REF} AS SELECT * FROM read_parquet(?)",
                [str(parquet)],
            )
            self.rows = self.db.execute(f"SELECT COUNT(*) FROM {self.REF}").fetchall()[0][0]
        except BaseException:
            self.close()
            raise

    def columns(self) -> list[str]:
        return [row[0] for row in self.db.execute(f"DESCRIBE {self.REF}").fetchall()]

    def close(self):
        if self.db is not None:
            self.db.close()
            self.db = None
        DatabaseFiles.delete_folder(self._folder)
