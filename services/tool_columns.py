"""What several of the built-in tools need to do with columns."""

import pandas as pd


def is_text(column: pd.Series) -> bool:
    return pd.api.types.is_string_dtype(column) or column.dtype == "object"


def is_empty(column: pd.Series) -> pd.Series:
    """Which cells have nothing in them. Text of only spaces counts as nothing."""
    if not is_text(column):
        return column.isna()
    return column.isna() | column.map(lambda v: isinstance(v, str) and not v.strip()).astype(bool)


def as_text(column: pd.Series) -> pd.Series:
    """The values as a person would write them: 1 instead of 1.0, dates without a midnight.

    So the same value gives the same text, whatever type its column has. Empty stays empty.
    """
    if pd.api.types.is_datetime64_any_dtype(column):
        text = column.dt.strftime("%Y-%m-%d %H:%M:%S").str.removesuffix(" 00:00:00")
    elif pd.api.types.is_float_dtype(column):
        text = column.map(
            lambda v: str(int(v)) if float(v).is_integer() and abs(v) < 2**53 else str(v),
            na_action="ignore",
        )
    else:
        text = column.map(str, na_action="ignore")
    return text.astype("str")


def free_name(name: str, taken: set[str]) -> str:
    """The name itself, or with a number if there is a column with it. Takes it."""
    candidate, number = name, 2
    while candidate.lower() in taken:
        candidate = f"{name}_{number}"
        number += 1
    taken.add(candidate.lower())
    return candidate


def names_of(df: pd.DataFrame) -> set[str]:
    """What free_name() must stay away from."""
    return {str(column).lower() for column in df.columns}


def with_gaps(df: pd.DataFrame) -> pd.DataFrame:
    """The same, in types that can have empty cells without 1 becoming 1.0."""
    types = {
        column: "Int64" if pd.api.types.is_integer_dtype(dtype) else "boolean"
        for column, dtype in df.dtypes.items()
        if pd.api.types.is_integer_dtype(dtype) or pd.api.types.is_bool_dtype(dtype)
    }
    return df.astype(types)


def take_rows(df: pd.DataFrame, positions: pd.Series) -> pd.DataFrame:
    """Rows by position. Where that is empty, so is the row."""
    has_gaps = positions.isna().any()
    rows = (with_gaps(df) if has_gaps else df).reset_index(drop=True)
    if not has_gaps:
        return rows.take(positions.astype(int)).reset_index(drop=True)
    return rows.reindex(positions.fillna(-1).astype(int)).reset_index(drop=True)


def row_keys(df: pd.DataFrame, columns: list, ignore_case: bool = False) -> pd.Series:
    """One text per row to recognize it by. Empty if any of the columns is."""
    keys, missing = None, pd.Series(False, index=df.index)
    for column in columns:
        text = as_text(df[column]).str.strip()
        text = text.str.casefold() if ignore_case else text
        missing |= text.isna() | text.eq("")
        keys = text if keys is None else keys + "\x1f" + text
    return keys.mask(missing)
