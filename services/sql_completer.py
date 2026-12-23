import re
from dataclasses import dataclass

from models.catalog import quote_name
from models.completion import ColumnInfo, CompletionItem, SchemaSnapshot, TableInfo

_TOKENS = re.compile(
    r"(?P<comment>--[^\n]*|/\*[\s\S]*?(?:\*/|\Z))|"
    r"(?P<string>'(?:[^']|'')*(?:'|\Z))|"
    r'(?P<quoted>"(?:[^"]|"")*(?:"|\Z))|'
    r"(?P<number>\d+(?:\.\d*)?)|"
    r"(?P<word>\w+)|"
    r"(?P<symbol>\S)"
)

KEYWORDS = (
    "SELECT", "DISTINCT", "FROM", "WHERE", "JOIN", "INNER JOIN", "LEFT JOIN", "RIGHT JOIN",
    "FULL JOIN", "CROSS JOIN", "ON", "USING", "GROUP BY", "ORDER BY", "HAVING", "QUALIFY",
    "LIMIT", "OFFSET", "UNION", "UNION ALL", "INTERSECT", "EXCEPT", "WITH", "AS", "AND", "OR",
    "NOT", "IN", "IS NULL", "IS NOT NULL", "BETWEEN", "LIKE", "ILIKE", "EXISTS", "CASE", "WHEN",
    "THEN", "ELSE", "END", "ASC", "DESC", "NULL", "TRUE", "FALSE", "OVER", "PARTITION BY",
    "INSERT INTO", "VALUES", "UPDATE", "SET", "DELETE FROM", "CREATE TABLE", "CREATE VIEW",
    "CREATE OR REPLACE TABLE", "ALTER TABLE", "DROP TABLE", "DROP VIEW", "DESCRIBE", "SUMMARIZE",
)  # fmt: skip
FUNCTIONS = (
    "COUNT", "SUM", "AVG", "MIN", "MAX", "MEDIAN", "ROUND", "ABS", "COALESCE", "NULLIF", "CAST",
    "TRY_CAST", "CONCAT", "LOWER", "UPPER", "TRIM", "LENGTH", "SUBSTRING", "REPLACE", "SPLIT_PART",
    "REGEXP_REPLACE", "REGEXP_MATCHES", "STRING_AGG", "DATE_TRUNC", "DATE_PART", "DATE_DIFF",
    "STRFTIME", "STRPTIME", "ROW_NUMBER", "RANK", "DENSE_RANK", "LAG", "LEAD",
)  # fmt: skip

# Words that decide what may come next
_TABLE_CLAUSES = {"FROM", "JOIN", "INTO", "UPDATE", "TABLE", "VIEW", "DESCRIBE", "SUMMARIZE"}
_COLUMN_CLAUSES = {
    "SELECT", "DISTINCT", "WHERE", "ON", "USING", "BY", "HAVING", "QUALIFY", "SET",
}  # fmt: skip
_OTHER_CLAUSES = {"LIMIT", "OFFSET", "UNION", "INTERSECT", "EXCEPT", "WITH", "VALUES"}
_CLAUSES = _TABLE_CLAUSES | _COLUMN_CLAUSES | _OTHER_CLAUSES
# Words that can follow a table's name, so they can't be its alias
_NOT_ALIASES = _CLAUSES | {
    "JOIN", "INNER", "LEFT", "RIGHT", "FULL", "OUTER", "CROSS", "NATURAL", "SEMI", "ANTI", "ASOF",
    "POSITIONAL", "GROUP", "ORDER", "WINDOW", "SAMPLE", "TABLESAMPLE", "SELECT", "SET", "WHEN",
}  # fmt: skip


@dataclass(frozen=True)
class _Token:
    kind: str
    text: str
    start: int
    end: int

    @property
    def is_name(self) -> bool:
        return self.kind in ("word", "quoted")

    @property
    def name(self) -> str:
        if self.kind != "quoted":
            return self.text
        return self.text[1:].removesuffix('"').replace('""', '"')

    @property
    def keyword(self) -> str:
        return self.text.upper() if self.kind == "word" else ""


@dataclass(frozen=True)
class _Source:
    """A table that the statement reads, and the name it goes by there."""

    alias: str
    table: TableInfo | None


@dataclass(frozen=True)
class Completion:
    """Suggestions, and how much of the text before the cursor they replace."""

    items: list[CompletionItem]
    typed: str


class SQLCompleter:
    """Suggests what can come next in a query, from the text around the cursor."""

    MAX_ITEMS = 200

    @classmethod
    def suggest(
        cls, sql: str, position: int, schema: SchemaSnapshot, explicit: bool = True
    ) -> Completion:
        """Suggestions for the cursor position.

        While the user is just typing (not `explicit`), stay quiet where
        suggestions would mostly be in the way.
        """
        tokens = cls._tokenize(sql)
        if any(
            token.kind in ("comment", "string") and cls._is_inside(token, position)
            for token in tokens
        ):
            return Completion([], "")

        statement, before = cls._current_statement(tokens, position)
        typed = ""
        if before and before[-1].is_name and before[-1].end >= position:
            typed = sql[before[-1].start : position]
            before = before[:-1]
        elif before and before[-1].kind == "number" and before[-1].end >= position:
            return Completion([], "")

        if before and before[-1].keyword == "AS" and statement[0].keyword != "CREATE":
            return Completion([], typed)  # a new name comes here
        if not explicit and not cls._is_welcome(before, typed):
            return Completion([], typed)

        sources = cls._find_sources(statement, position, schema)
        if before and before[-1].text == ".":
            candidates = cls._after_dot(before[:-1], sources, schema)
        else:
            candidates = cls._for_clause(before, sources, statement, schema)
        items = cls._matching(candidates, typed)
        if not explicit and len(items) == 1 and items[0].insert_text == typed:
            items = []
        return Completion(items, typed)

    @classmethod
    def _is_welcome(cls, before: list[_Token], typed: str) -> bool:
        clause, written = cls._clause_before(before)
        if before and before[-1].text == ".":
            return True
        if clause in _TABLE_CLAUSES:
            starts_table = not written or written[-1].text == ","
            # After a table, one letter is more likely to be its alias
            return starts_table or len(typed) > 1
        return bool(typed)

    # --- Reading the query ---

    @staticmethod
    def _tokenize(sql: str) -> list[_Token]:
        return [
            _Token(match.lastgroup, match[0], match.start(), match.end())
            for match in _TOKENS.finditer(sql)
        ]

    @staticmethod
    def _is_inside(token: _Token, position: int) -> bool:
        if token.start < position < token.end:
            return True
        # At its very end, text still belongs to a comment or string that isn't closed
        if position != token.end:
            return False
        if token.kind == "string":
            return len(token.text) < 2 or token.text.count("'") % 2 == 1
        return token.text.startswith("--") or not token.text.endswith("*/")

    @staticmethod
    def _current_statement(tokens, position) -> tuple[list[_Token], list[_Token]]:
        """Tokens of the statement at the cursor, and those of them before the cursor."""
        statement = []
        for token in tokens:
            if token.kind == "comment":
                continue
            if token.text == ";":
                if token.start >= position:
                    break
                statement = []
            else:
                statement.append(token)
        return statement, [token for token in statement if token.start < position]

    @classmethod
    def _find_sources(cls, statement, position, schema) -> list[_Source]:
        sources = []
        index = 0
        in_list = False  # after FROM, commas separate tables
        while index < len(statement):
            token = statement[index]
            starts_table = token.keyword in ("FROM", "JOIN", "INTO", "UPDATE") or (
                in_list and token.text == ","
            )
            if token.keyword == "FROM":
                in_list = True
            elif token.keyword in _CLAUSES or token.text in ("(", ")"):
                in_list = False
            index += 1
            if not starts_table:
                continue

            path, index = cls._read_path(statement, index)
            # A name that is still being typed isn't a table yet
            if not path or path[-1].end == position:
                continue
            table = schema.find_table(path[-1].name, path[-2].name if len(path) > 1 else None)
            alias = path[-1].name
            after = index + 1 if cls._keyword_at(statement, index) == "AS" else index
            if (
                after < len(statement)
                and statement[after].is_name
                and statement[after].keyword not in _NOT_ALIASES
                and statement[after].end != position
            ):
                alias = statement[after].name
                index = after + 1
            sources.append(_Source(alias, table))
        return sources

    @staticmethod
    def _read_path(statement, index) -> tuple[list[_Token], int]:
        """Read a dotted name such as schema.table. Returns its parts and what follows."""
        path = []
        while index < len(statement) and statement[index].is_name:
            if not path and statement[index].keyword in _CLAUSES:
                break
            path.append(statement[index])
            index += 1
            if index >= len(statement) or statement[index].text != ".":
                break
            index += 1
        return path, index

    @staticmethod
    def _keyword_at(statement, index) -> str:
        return statement[index].keyword if index < len(statement) else ""

    @staticmethod
    def _clause_before(before: list[_Token]) -> tuple[str, list[_Token]]:
        """The clause the cursor is in, and what was written in it so far.

        Skips whatever is inside brackets that were closed again.
        """
        closed = 0
        for index in range(len(before) - 1, -1, -1):
            token = before[index]
            if token.text == ")":
                closed += 1
            elif token.text == "(":
                closed = max(0, closed - 1)
            elif not closed and token.keyword in _CLAUSES:
                return token.keyword, before[index + 1 :]
        return "", before

    # --- Candidates ---

    @classmethod
    def _after_dot(cls, before, sources, schema) -> list[CompletionItem]:
        if not before or not before[-1].is_name:
            return []
        owner = before[-1].name
        on_server = [table for table in schema.tables if table.server.lower() == owner.lower()]
        if on_server:
            names = sorted({table.schema for table in on_server})
            return [CompletionItem(n, cls._quote(n, schema), "schema") for n in names]
        if len(before) > 2 and before[-2].text == "." and before[-3].is_name:
            server = before[-3].name.lower()
            tables = [
                CompletionItem(table.name, cls._quote(table.name, schema), table.kind)
                for table in schema.tables
                if table.server.lower() == server and table.schema.lower() == owner.lower()
            ]
            if tables:
                return tables
            table = schema.find_table(owner, before[-3].name)
            return cls._columns([table], schema) if table else []

        for source in sources:
            if source.table and source.alias.lower() == owner.lower():
                return cls._columns([source.table], schema)
        table = schema.find_table(owner)
        if table:
            return cls._columns([table], schema)
        return [
            CompletionItem(table.name, cls._quote(table.name, schema), table.kind)
            for table in schema.tables
            if table.schema.lower() == owner.lower() and not table.server
        ]

    @classmethod
    def _for_clause(cls, before, sources, statement, schema) -> list[CompletionItem]:
        keywords = [CompletionItem(word, word, "keyword") for word in KEYWORDS]
        clause, written = cls._clause_before(before)
        if clause in _TABLE_CLAUSES and (not written or written[-1].text == ","):
            schemas = [name for name in schema.schemas if name != "main"]
            return [
                *cls._with_names(statement, schema),
                *cls._tables(schema.tables, schema),
                *(CompletionItem(n, cls._quote(n, schema), "schema") for n in schemas),
            ]
        if clause not in _COLUMN_CLAUSES:
            return [*keywords, *cls._tables(schema.tables, schema)] if not clause else keywords

        tables = [source.table for source in sources if source.table]
        # Before FROM is written, any table's columns could be meant
        columns = cls._columns(tables or schema.tables, schema)
        aliases = [
            CompletionItem(s.alias, cls._quote(s.alias, schema), "alias", s.table.name)
            for s in sources
            if s.table
        ]
        functions = [CompletionItem(name, f"{name}(", "function") for name in FUNCTIONS]
        return [*columns, *aliases, *functions, *keywords]

    @staticmethod
    def _quote(name: str, schema: SchemaSnapshot) -> str:
        """Quote a name only if SQL can't read it as it is."""
        is_plain = re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name)
        if is_plain and name.lower() not in schema.reserved_words:
            return name
        return quote_name(name)

    @classmethod
    def _tables(cls, tables, schema) -> list[CompletionItem]:
        def places(table: TableInfo) -> list[str]:
            """What has to come before its name."""
            if table.server:
                return [table.server, table.schema]
            return [] if table.schema == "main" else [table.schema]

        return [
            CompletionItem(
                table.name,
                ".".join(cls._quote(name, schema) for name in (*places(table), table.name)),
                table.kind,
                ".".join(places(table)),
            )
            for table in tables
        ]

    @classmethod
    def _columns(cls, tables, schema) -> list[CompletionItem]:
        found: dict[str, tuple[ColumnInfo, list[str]]] = {}
        for table in tables:
            for column in table.columns:
                found.setdefault(column.name, (column, []))[1].append(table.name)
        return [
            CompletionItem(
                name,
                cls._quote(name, schema),
                "column",
                f"{column.data_type}  {owners[0]}" if len(owners) == 1 else "several tables",
            )
            for name, (column, owners) in found.items()
        ]

    @staticmethod
    def _with_names(statement, schema) -> list[CompletionItem]:
        """Names defined by WITH name AS (...)."""
        if not statement or statement[0].keyword != "WITH":
            return []
        return [
            CompletionItem(name.name, SQLCompleter._quote(name.name, schema), "table", "WITH")
            for name, word, bracket in zip(statement, statement[1:], statement[2:])
            if name.is_name and word.keyword == "AS" and bracket.text == "("
        ]

    @classmethod
    def _matching(cls, items: list[CompletionItem], typed: str) -> list[CompletionItem]:
        """Items that fit the typed text: those that start with it, then the rest."""
        text = typed.lstrip('"').lower()
        if typed.startswith('"'):  # quotes are only for names
            items = [item for item in items if item.kind not in ("keyword", "function")]
        exact, starts, contains = [], [], []
        for item in dict.fromkeys(items):
            label = item.label.lower()
            if label == text:
                exact.append(item)
            elif label.startswith(text):
                starts.append(item)
            elif text in label and item.kind not in ("keyword", "function"):
                contains.append(item)
        return (exact + starts + contains)[: cls.MAX_ITEMS]
