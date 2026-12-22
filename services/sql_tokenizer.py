import re

class SQLTokenizer:
    # Single regex pattern matching SQL token groups
    _REGEX = re.compile(
        r"(?P<COMMENT>--[^\n]*|\/\*[\s\S]*?\*\/)|"
        r"(?P<STRING>'[^']*'|\"[^\"]*\")|"
        r"(?P<KEYWORD>\b(?:SELECT|FROM|WHERE|JOIN|LEFT|RIGHT|INNER|OUTER|CROSS|FULL|ON|INSERT|INTO|UPDATE|SET|DELETE|CREATE|TABLE|ALTER|DROP|TRUNCATE|REPLACE|GROUP|BY|ORDER|HAVING|UNION|ALL|INTERSECT|EXCEPT)\b)|"
        r"(?P<PAGINATION>\b(?:TOP|LIMIT|OFFSET|FETCH|FIRST|ROWS|ONLY)\b)|"
        r"(?P<CONTROL_FLOW>\b(?:CASE|WHEN|THEN|ELSE|END|IIF|CHOOSE|IF|WHILE)\b)|"
        r"(?P<FUNCTION>\b(?:CAST|CONVERT|COALESCE|NULLIF|ISNULL|NVL|CONCAT|SUBSTRING|COUNT|SUM|AVG|MIN|MAX|GETDATE|NOW|ROW_NUMBER|OVER|PARTITION)\b)|"
        r"(?P<LOGICAL>\b(?:AND|OR|NOT|NULL|AS|IN|BETWEEN|LIKE|ILIKE|EXISTS|IS|TRUE|FALSE|ANY|ALL|SOME)\b)|"
        r"(?P<NUMBER>\b\d+(?:\.\d+)?\b)|"
        r"(?P<OPERATOR><=|>=|!=|<>|=|<|>|\+|\-|\*|\/)",
        re.IGNORECASE
    )

    @classmethod
    def get_line_tokens(cls, line_text: str):
        
        for match in cls._REGEX.finditer(line_text):
            token_type = match.lastgroup
            yield token_type, match.start(), match.end()

    # Quoted text and comments come first, so keywords inside them are left alone
    _SKIPPED = r"--[^\n]*|/\*[\s\S]*?\*/|'[^']*'|\"[^\"]*\""
    _CAPITALIZED = re.compile(
        rf"{_SKIPPED}|\b(?P<word>select|from|where|left|right|inner|outer|join|on|group\s+by|"
        r"order\s+by|having|limit|offset|union|all|as|and|or)\b",
        re.IGNORECASE,
    )
    _PAIRED = re.compile(rf"(?P<skipped>{_SKIPPED})|[()\[\]{{}}]")
    _CLOSERS = {")": "(", "]": "[", "}": "{"}

    @classmethod
    def capitalize_keywords(cls, sql: str) -> str:
        return cls._CAPITALIZED.sub(
            lambda match: match[0].upper() if match["word"] else match[0], sql
        )

    @classmethod
    def find_pairs(cls, sql: str) -> dict[int, int]:
        """Position of every bracket and quote that has a partner -> its partner."""
        pairs: dict[int, int] = {}
        opened: list[tuple[str, int]] = []

        def add(start: int, end: int):
            pairs[start], pairs[end] = end, start

        for match in cls._PAIRED.finditer(sql):
            char = match[0]
            if match["skipped"]:
                if char[0] in "'\"":
                    add(match.start(), match.end() - 1)
            elif char not in cls._CLOSERS:
                opened.append((char, match.start()))
            elif opened and opened[-1][0] == cls._CLOSERS[char]:
                add(opened.pop()[1], match.start())
        return pairs
