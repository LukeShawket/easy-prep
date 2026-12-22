from collections import defaultdict

from duckdb import DuckDBPyConnection

from models.catalog import CatalogNode, Relation

_TABLES_SQL = (
    "SELECT database_name, schema_name, table_name, sql "
    "FROM duckdb_tables() WHERE NOT internal ORDER BY table_name"
)
_VIEWS_SQL = (
    "SELECT database_name, schema_name, view_name, sql "
    "FROM duckdb_views() WHERE NOT internal ORDER BY view_name"
)
_COLUMNS_SQL = (
    "SELECT database_name, schema_name, table_name, column_name, data_type "
    "FROM duckdb_columns() WHERE NOT internal ORDER BY column_index"
)
_PRIMARY_KEYS_SQL = (
    "SELECT database_name, schema_name, table_name, unnest(constraint_column_names) "
    "FROM duckdb_constraints() WHERE constraint_type = 'PRIMARY KEY'"
)
# DuckDB keeps CREATE TEMP TABLE and CREATE TEMP VIEW in a database of this name
_SESSION_DATABASE = "temp"


class CatalogReader:
    """Reads the tables and views of a database as CatalogNode folders."""

    @classmethod
    def read(cls, db: DuckDBPyConnection, database: str) -> list[CatalogNode]:
        columns = cls._read_columns(db)
        tables = cls._read_relations(db, "table", _TABLES_SQL, database, columns)
        views = cls._read_relations(db, "view", _VIEWS_SQL, database, columns)
        for table in tables:
            count = db.execute(f"SELECT COUNT(*) FROM {table.relation.sql_ref}").fetchall()[0][0]
            table.children.insert(0, CatalogNode("rows", "Rows", detail=f"{count:,}"))

        return [
            CatalogNode("folder", "Tables", detail=str(len(tables)), expanded=True, children=tables),
            CatalogNode("folder", "Views", detail=str(len(views)), children=views),
        ]

    @staticmethod
    def _read_relations(db, kind, query, database, columns) -> list[CatalogNode]:
        nodes = []
        for owner, schema, name, sql in db.execute(query).fetchall():
            if owner not in (database, _SESSION_DATABASE):
                continue
            relation = Relation(owner, schema, name)
            nodes.append(
                CatalogNode(
                    kind=kind,
                    name=name if schema == "main" else f"{schema}.{name}",
                    sql=sql or "",
                    relation=relation,
                    children=columns.get(relation, []),
                )
            )
        return nodes

    @staticmethod
    def _read_columns(db) -> dict[Relation, list[CatalogNode]]:
        keys = set(db.execute(_PRIMARY_KEYS_SQL).fetchall())
        columns = defaultdict(list)
        for database, schema, table, name, data_type in db.execute(_COLUMNS_SQL).fetchall():
            is_key = (database, schema, table, name) in keys
            columns[Relation(database, schema, table)].append(
                CatalogNode("key" if is_key else "column", name, detail=data_type)
            )
        return columns
