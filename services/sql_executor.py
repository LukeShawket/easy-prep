import duckdb
import pandas as pd
from duckdb import DuckDBPyConnection, StatementType


class SQLExecutor:
    @staticmethod
    def execute(db: DuckDBPyConnection, sql: str) -> pd.DataFrame:
        cleaned = (sql or "").strip()
        if not cleaned:
            raise ValueError("SQL query is empty.")
        return db.execute(cleaned).df()

    @staticmethod
    def only_reads(sql: str) -> bool:
        """Whether running this SQL leaves every table as it is."""
        try:
            statements = duckdb.extract_statements(sql)
        except duckdb.Error:
            return True  # DuckDB runs nothing of a script that it can't parse
        return all(
            statement.type in (StatementType.SELECT, StatementType.EXPLAIN)
            for statement in statements
        )
