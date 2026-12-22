from html import escape

import numpy as np
import pandas as pd

_STYLE = """
<style>
    body { color: #000000; font-family: "Segoe UI", sans-serif; font-size: 8pt; }
    h1 { font-size: 13pt; }
    p { color: #444444; }
    pre { font-family: "Consolas", monospace; font-size: 9pt; white-space: pre-wrap; }
    table { border-collapse: collapse; }
    th { background-color: #e6e6e6; text-align: left; }
</style>
"""


class PrintHtml:
    """Writes what should be printed as a page of HTML."""

    COLUMNS_ACROSS = 8  # wider tables continue in a further table below

    @classmethod
    def table(cls, title: str, notes: list[str], rows: pd.DataFrame) -> str:
        parts = [_STYLE, f"<h1>{escape(title)}</h1>"]
        parts += [f"<p>{escape(note)}</p>" for note in notes]

        count = len(rows.columns)
        for start in range(0, count, cls.COLUMNS_ACROSS):
            part = rows.iloc[:, start : start + cls.COLUMNS_ACROSS]
            if count > cls.COLUMNS_ACROSS:
                end = start + len(part.columns)
                parts.append(f"<p>Columns {start + 1}–{end} of {count}</p>")
            parts.append(cls._table(part))
        return "".join(parts)

    @staticmethod
    def sql(sql: str) -> str:
        return f"{_STYLE}<h1>SQL query</h1><pre>{escape(sql)}</pre>"

    @classmethod
    def _table(cls, rows: pd.DataFrame) -> str:
        width = 100 // max(1, len(rows.columns))
        # Qt repeats the rows in <thead> at the top of every page
        head = "".join(f'<th width="{width}%">{escape(str(name))}</th>' for name in rows.columns)
        body = "".join(
            f"<tr>{''.join(f'<td>{cls._text(value)}</td>' for value in row)}</tr>"
            for row in rows.itertuples(index=False, name=None)
        )
        return (
            '<table width="100%" border="1" cellspacing="0" cellpadding="3">'
            f"<thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"
        )

    @staticmethod
    def _text(value) -> str:
        if isinstance(value, np.ndarray):
            return escape(str(value.tolist()))
        is_empty = pd.api.types.is_scalar(value) and pd.isna(value)
        return "" if is_empty else escape(str(value))
