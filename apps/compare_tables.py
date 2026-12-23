import pandas as pd

from services.tool_columns import as_text, row_keys


class CompareTables:
    b_name = "Compare Tables"
    title = "Compare Tables"
    description = (
        "See what changed between an older table and the open one: "
        "rows that were added, removed or changed, and what was in the cells."
    )
    input_schema = [
        {
            "id": "old",
            "type": "select",
            "label": "The older table",
            "options": "tables",
            "required": True,
        },
        {
            "id": "keys",
            "type": "multiselect",
            "label": "Columns that identify a row",
            "options": "columns",
            "required": True,
            "help": "Such as an ID. Both tables need them, with the same names.",
        },
        {
            "id": "loose",
            "type": "checkbox",
            "label": "Ignore upper and lower case",
        },
    ]

    def start_app(self, df=None, db=None):
        keys, old = self.inputs["keys"], self.tables[self.inputs["old"]]
        if missing := [key for key in keys if key not in old.columns]:
            raise ValueError(f'the older table has no column "{missing[0]}"')
        new, new_ids = self._by_key(df, keys, "open")
        old, old_ids = self._by_key(old, keys, "older")

        # Where each row is in the other table, -1 if it isn't there
        places = old_ids.index.get_indexer(new_ids.index)
        is_shared = places >= 0
        is_gone = pd.Series(True, index=range(len(old_ids)))
        is_gone.iloc[places[is_shared]] = False
        parts = [
            self._rows("Row added", new_ids[~is_shared]),
            self._rows("Row removed", old_ids[is_gone.to_numpy()]),
        ]
        new, both_ids = new[is_shared], new_ids[is_shared]
        old = old.iloc[places[is_shared]]
        for column in new.columns:
            if column not in old.columns:
                parts.append(self._rows("Column added", new_ids.head(0), column, is_whole=True))
                continue
            now, before = as_text(new[column]), as_text(old[column])
            differs = self._plain(now).to_numpy() != self._plain(before).to_numpy()
            rows = self._rows("Cell changed", both_ids[differs], column)
            rows["Before"], rows["After"] = before[differs].array, now[differs].array
            parts.append(rows)
        parts += [
            self._rows("Column removed", new_ids.head(0), column, is_whole=True)
            for column in old.columns
            if column not in new.columns
        ]
        result = pd.concat([part for part in parts if len(part)] or [self._nothing(new_ids)])
        return result[["Change", *new_ids.columns, "Column", "Before", "After"]].reset_index(drop=True)

    def _by_key(self, df, keys, which: str):
        """The other columns and the keys, both by the text that identifies a row."""
        ids = row_keys(df, keys, self.inputs["loose"])
        if ids.isna().any():
            raise ValueError(f"the {which} table has rows in which {', '.join(keys)} is empty")
        if ids.duplicated().any():
            example = ids[ids.duplicated()].iloc[0].replace("\x1f", ", ")
            raise ValueError(
                f"{', '.join(keys)} doesn't identify the rows of the {which} table: "
                f'"{example}" is there more than once. Tick more columns'
            )
        index = pd.Index(ids.array)
        shown = pd.DataFrame({key: as_text(df[key]).array for key in keys}, index=index)
        # A key may have the name of one of the columns of the result
        shown.columns = [f"{k}_" if k in ("Change", "Column", "Before", "After") else k for k in shown]
        return df.drop(columns=keys).set_axis(index), shown

    def _plain(self, text) -> pd.Series:
        text = text.fillna("").str.strip()
        return text.str.casefold() if self.inputs["loose"] else text

    @staticmethod
    def _rows(change: str, ids, column: str = "", is_whole: bool = False) -> pd.DataFrame:
        rows = ids.copy()
        if is_whole:
            rows = pd.DataFrame([[None] * len(ids.columns)], columns=ids.columns, dtype=object)
        rows["Change"], rows["Column"], rows["Before"], rows["After"] = change, column, None, None
        return rows

    def _nothing(self, ids):
        return self._rows("No differences", ids.head(0), is_whole=True)
