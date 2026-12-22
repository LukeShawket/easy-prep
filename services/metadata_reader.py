import pandas as pd
from duckdb import DuckDBPyConnection

from models.catalog import Relation

_DATABASE_SQL = """
SELECT
    d.path,
    s.database_size,
    s.wal_size,
    d.readonly,
    d.encrypted,
    (SELECT COUNT(DISTINCT schema_name) FROM duckdb_schemas()
     WHERE database_name = d.database_name
       AND schema_name NOT IN ('information_schema', 'pg_catalog')),
    (SELECT COUNT(*) FROM duckdb_tables()
     WHERE database_name = d.database_name AND NOT internal),
    (SELECT COUNT(*) FROM duckdb_views()
     WHERE database_name = d.database_name AND NOT internal),
    (SELECT COUNT(*) FROM duckdb_columns()
     WHERE database_name = d.database_name AND NOT internal),
    version()
FROM duckdb_databases() AS d
JOIN pragma_database_size() AS s USING (database_name)
WHERE d.database_name = ?
"""
_DATABASE_LABELS = (
    "File",
    "Size on disk",
    "Unmerged changes (WAL)",
    "Read-only",
    "Encrypted",
    "Schemas",
    "Tables",
    "Views",
    "Columns",
    "DuckDB version",
)
_SCHEMA_SQL = """
SELECT
    c.column_name AS "Column",
    c.data_type AS "Type",
    CASE WHEN c.is_nullable THEN 'Yes' ELSE 'No' END AS "Nullable",
    COALESCE(
        (SELECT string_agg(DISTINCT k.constraint_type, ', ') FROM duckdb_constraints() AS k
         WHERE (k.database_name, k.schema_name, k.table_name)
               = (c.database_name, c.schema_name, c.table_name)
           AND k.constraint_type IN ('PRIMARY KEY', 'UNIQUE', 'FOREIGN KEY')
           AND list_contains(k.constraint_column_names, c.column_name)), ''
    ) AS "Key",
    c.column_default AS "Default"
FROM duckdb_columns() AS c
WHERE (c.database_name, c.schema_name, c.table_name) = (?, ?, ?)
ORDER BY c.column_index
"""


class MetadataReader:
    """Describes a database or one of its tables, as a DataFrame to display."""

    @staticmethod
    def database_info(db: DuckDBPyConnection, database: str, listed: int = 0) -> pd.DataFrame:
        """`listed` is how many Excel sheets aren't in the database yet."""
        values = db.execute(_DATABASE_SQL, [database]).fetchall()[0]
        rows = [("Name", database), *zip(_DATABASE_LABELS, values)]
        if listed:
            rows.append(("Excel sheets loaded on first use", listed))
        return pd.DataFrame(
            [(label, _display(value)) for label, value in rows], columns=["Property", "Value"]
        )

    @staticmethod
    def table_schema(db: DuckDBPyConnection, relation: Relation) -> pd.DataFrame:
        return db.execute(_SCHEMA_SQL, list(relation)).df()


def _display(value) -> str:
    if isinstance(value, bool):
        return "Yes" if value else "No"
    return "" if value is None else str(value)
