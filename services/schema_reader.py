from collections import defaultdict

from duckdb import DuckDBPyConnection

from models.catalog import ListedTable
from models.completion import ColumnInfo, SchemaSnapshot, TableInfo

# "temp" holds what CREATE TEMP TABLE and CREATE TEMP VIEW make
_TABLES_SQL = """
SELECT database_name, schema_name, table_name, 'table' FROM duckdb_tables()
WHERE NOT internal AND database_name IN (?, 'temp')
UNION ALL
SELECT database_name, schema_name, view_name, 'view' FROM duckdb_views()
WHERE NOT internal AND database_name IN (?, 'temp')
ORDER BY ALL
"""
_COLUMNS_SQL = """
SELECT database_name, schema_name, table_name, column_name, data_type FROM duckdb_columns()
WHERE NOT internal AND database_name IN (?, 'temp')
ORDER BY column_index
"""
_RESERVED_SQL = (
    "SELECT keyword_name FROM duckdb_keywords() WHERE keyword_category <> 'unreserved'"
)


class SchemaReader:
    """Reads the names that the SQL editor can suggest from the DuckDB catalog."""

    @staticmethod
    def read(
        db: DuckDBPyConnection, database: str, listed: list[ListedTable] | None = None
    ) -> SchemaSnapshot:
        """`listed` are Excel sheets that aren't in the database yet."""
        columns = defaultdict(list)
        for *table, name, data_type in db.execute(_COLUMNS_SQL, [database]).fetchall():
            columns[tuple(table)].append(ColumnInfo(name, data_type))

        tables = tuple(
            TableInfo(schema, name, kind, tuple(columns[(owner, schema, name)]))
            for owner, schema, name, kind in db.execute(
                _TABLES_SQL, [database, database]
            ).fetchall()
        )
        tables += tuple(
            TableInfo(
                table.relation.schema,
                table.relation.name,
                "table",
                tuple(ColumnInfo(name, "") for name in table.columns),
            )
            for table in listed or ()
        )
        reserved = frozenset(row[0] for row in db.execute(_RESERVED_SQL).fetchall())
        return SchemaSnapshot(tables, reserved)
