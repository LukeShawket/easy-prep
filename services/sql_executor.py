from collections.abc import Callable
from dataclasses import dataclass

import duckdb
import pandas as pd
from duckdb import DuckDBPyConnection, StatementType


@dataclass(frozen=True)
class SQLOutcome:
    """What a script did. `frame` has the rows of its last statement, if that returns any."""

    frame: pd.DataFrame | None = None
    affected: int | None = None  # rows that its statements added, changed or removed
    statements: int = 1


class SQLExecutor:
    # Statements that answer with a count of rows, unless they have a RETURNING clause
    _CHANGING = (
        StatementType.INSERT,
        StatementType.UPDATE,
        StatementType.DELETE,
        StatementType.MERGE_INTO,
        StatementType.COPY,
        StatementType.CREATE,
    )
    _READING = (
        StatementType.SELECT,
        StatementType.EXPLAIN,
        StatementType.CALL,
        StatementType.PRAGMA,
        StatementType.EXECUTE,
        StatementType.RELATION,
    )

    @classmethod
    def execute(
        cls, db: DuckDBPyConnection, sql: str, before_each: Callable[[], None] = lambda: None
    ) -> SQLOutcome:
        """Run every statement of a script, in order. `before_each` can raise to end it."""
        cleaned = (sql or "").strip()
        if not cleaned:
            raise ValueError("SQL query is empty.")
        statements = duckdb.extract_statements(cleaned)
        if not statements:
            raise ValueError("There is no SQL to run, only comments.")

        frame, affected = None, None
        for number, statement in enumerate(statements, start=1):
            before_each()
            result = db.execute(statement)
            columns = [(column[0], str(column[1])) for column in result.description or ()]
            is_status = columns in ([], [("Success", "BOOLEAN")])
            if statement.type in cls._CHANGING and columns == [("Count", "BIGINT")]:
                rows = result.fetchall()
                if rows:
                    affected = (affected or 0) + rows[0][0]
                frame = None
            elif is_status and statement.type not in cls._READING:
                frame = None
            elif number == len(statements):
                frame = result.df()
        return SQLOutcome(frame, affected, len(statements))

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
