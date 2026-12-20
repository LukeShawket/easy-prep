import pandas as pd
from duckdb import DuckDBPyConnection


class SQLExecutor:
    @staticmethod
    def execute(db: DuckDBPyConnection, sql: str) -> pd.DataFrame:
        cleaned = (sql or "").strip()
        if not cleaned:
            raise ValueError("SQL query is empty.")
        return db.execute(cleaned).df()