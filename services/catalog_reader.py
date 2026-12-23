from collections import defaultdict

from duckdb import DuckDBPyConnection

from models.catalog import MAIN_SCHEMA, CatalogNode, ListedTable, Relation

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
_SCHEMAS_SQL = (
    "SELECT schema_name FROM duckdb_schemas() WHERE database_name = ? "
    "AND schema_name NOT IN ('information_schema', 'pg_catalog') "
    f"ORDER BY schema_name <> '{MAIN_SCHEMA}', schema_name"
)
# DuckDB keeps CREATE TEMP TABLE and CREATE TEMP VIEW in a database of this name
_SESSION_DATABASE = "temp"


class CatalogReader:
    """Reads a database as CatalogNodes: its schemas, with the tables and views in them."""

    @staticmethod
    def schemas(db: DuckDBPyConnection, database: str) -> list[str]:
        """Names of the schemas of a database, "main" first."""
        return [row[0] for row in db.execute(_SCHEMAS_SQL, [database]).fetchall()]

    @classmethod
    def read(
        cls, db: DuckDBPyConnection, database: str, listed: list[ListedTable] | None = None
    ) -> list[CatalogNode]:
        """`listed` are Excel sheets that aren't in the database yet."""
        columns = cls._read_columns(db)
        tables = cls._read_relations(db, "table", _TABLES_SQL, database, columns)
        views = cls._read_relations(db, "view", _VIEWS_SQL, database, columns)
        for table in tables:
            count = db.execute(f"SELECT COUNT(*) FROM {table.relation.sql_ref}").fetchall()[0][0]
            table.children.insert(0, CatalogNode("rows", "Rows", detail=f"{count:,}"))
        tables += [cls._listed_node(table) for table in listed or ()]
        tables.sort(key=lambda table: table.relation.name)

        def schema_node(name: str, owner: str, schema: str, detail: str = "") -> CatalogNode:
            def inside(nodes: list[CatalogNode]) -> list[CatalogNode]:
                return [node for node in nodes if node.relation[:2] == (owner, schema)]

            return cls._schema_node(name, inside(tables), inside(views), detail)

        nodes = [schema_node(name, database, name) for name in cls.schemas(db, database)]
        if any(node.relation.database == _SESSION_DATABASE for node in (*tables, *views)):
            nodes.append(
                schema_node(
                    _SESSION_DATABASE, _SESSION_DATABASE, MAIN_SCHEMA, "gone when the app closes"
                )
            )
        return nodes

    @staticmethod
    def _schema_node(
        name: str, tables: list[CatalogNode], views: list[CatalogNode], detail: str
    ) -> CatalogNode:
        folders = [
            CatalogNode("folder", "Tables", detail=str(len(tables)), expanded=True, children=tables),
            CatalogNode("folder", "Views", detail=str(len(views)), children=views),
        ]
        return CatalogNode("schema", name, detail=detail, expanded=True, children=folders)

    @staticmethod
    def _listed_node(table: ListedTable) -> CatalogNode:
        count = "not counted yet" if table.row_estimate is None else f"about {table.row_estimate:,}"
        return CatalogNode(
            kind="table",
            name=table.relation.name,
            relation=table.relation,
            children=[
                CatalogNode("rows", "Rows", detail=count),
                *(CatalogNode("column", name) for name in table.columns),
            ],
        )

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
                    name=name,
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
