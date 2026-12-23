import re

KEEP = "keep"  # the names are right
PROMOTE = "promote"  # the first row of data has the names
DEMOTE = "demote"  # there is no header: the names are the first row of data

# Names that were made up because a file had none
_MADE_UP = re.compile(r"(?i)(column|col|unnamed:?|field|var|f|_c)[ _]?\d+|")

_VALUE = re.compile(
    r"[-+]?[$€£]?\s?\d[\d.,_]*\s?%?|\d{1,4}[-/.]\d{1,2}[-/.]\d{1,4}([ T][\d:.]+)?|[^@\s]+@[^@\s]+\.\w+"
)
# A year or date, which columns can well be called if there are several
_PERIOD = re.compile(r"(19|20)\d\d([-/.]\d{1,2}([-/.]\d{1,2}([ T][\d:.]+)?)?)?")


def is_made_up(name: str) -> bool:
    return _MADE_UP.fullmatch(name.strip()) is not None


def new_names(names: list[str], first_row: list[str | None], choice: str) -> list[str]:
    """What the columns are called after a choice. None of them twice."""
    if choice == KEEP:
        return list(names)
    if choice == DEMOTE:
        return [f"column_{number}" for number in range(1, len(names) + 1)]
    result, taken = [], set()
    for name, value in zip(names, first_row):
        base = (value or "").strip() or name
        candidate, number = base, 2
        while candidate.lower() in taken:
            candidate = f"{base}_{number}"
            number += 1
        taken.add(candidate.lower())
        result.append(candidate)
    return result


def guess(names: list[str], first_row: list[str | None], repeated: set[str]) -> str | None:
    """What was probably read wrong: PROMOTE or DEMOTE. None if the names look right.

    `repeated` are names that are among the values of their own columns too.
    """
    if all(map(is_made_up, names)):
        # Where a number or a gap is in the first row, that surely is data
        texts = [(value or "").strip() for value in first_row]
        is_header = texts and all(texts) and not any(map(_is_value, texts))
        return PROMOTE if is_header and len(set(texts)) == len(texts) else None
    real = [name for name in names if not is_made_up(name)]
    values = [name for name in real if _is_value(name)]
    periods = [name for name in values if _PERIOD.fullmatch(name.strip())]
    if len(periods) > 1 and len(periods) == len(values) < len(real):
        values = []  # such as: product, 2024, 2025, 2026
    return DEMOTE if values or repeated else None


def _is_value(text: str) -> bool:
    """Whether this is a number, date or email address, which few columns are called."""
    text = text.strip()
    return _VALUE.fullmatch(text) is not None


def names_as_row(names: list[str]) -> list[str | None]:
    """The names as a row of data, without those that were made up."""
    return [None if is_made_up(name) else name for name in names]


def preview(
    names: list[str], rows: list[list[str | None]], choice: str
) -> tuple[list[str], list[list[str | None]]]:
    """The names and first rows that a choice would give."""
    if choice == PROMOTE:
        return new_names(names, rows[0], choice), rows[1:]
    if choice == DEMOTE:
        return new_names(names, [], choice), [names_as_row(names), *rows]
    return names, rows
