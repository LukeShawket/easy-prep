import re

import pandas as pd

from services.tool_columns import as_text, free_name, is_text, names_of


class SplitCombine:
    b_name = "Split & Combine"
    title = "Split & Combine"
    description = (
        "Split values such as x|y|z into columns or rows of their own, "
        "or combine several columns into one."
    )
    MAX_PARTS = 200
    input_schema = [
        {
            "id": "mode",
            "type": "radio",
            "label": "What to do",
            "options": [
                ("columns", "Split values into columns"),
                ("rows", "Split values into rows"),
                ("combine", "Combine columns into one"),
            ],
        },
        {
            "id": "delimiter",
            "type": "select",
            "label": "Delimiter",
            "options": [
                (",", "Comma  ,"),
                ("|", "Pipe  |"),
                ("\t", "Tab"),
                (";", "Semicolon  ;"),
                (":", "Colon  :"),
                ("^", "Caret  ^"),
                ("%", "Percent  %"),
                ("@", "At sign  @"),
                (" ", "Space"),
                ("other", "Something else"),
            ],
        },
        {
            "id": "custom",
            "type": "text",
            "label": "Your delimiter",
            "placeholder": "e.g.  -  or  ::",
            "required": True,
            "visible_if": {"field": "delimiter", "values": ["other"]},
        },
        {
            "id": "columns",
            "type": "multiselect",
            "label": "Columns",
            "options": "columns",
            "help": "Leave empty to split the text columns that have the delimiter, "
            "or to combine every column.",
        },
        {
            "id": "new_name",
            "type": "text",
            "label": "Name of the new column",
            "default": "combined",
            "required": True,
            "visible_if": {"field": "mode", "values": ["combine"]},
        },
        {
            "id": "skip_empty",
            "type": "checkbox",
            "label": "Leave out empty cells, without a delimiter for them",
            "visible_if": {"field": "mode", "values": ["combine"]},
        },
        {
            "id": "keep",
            "type": "checkbox",
            "label": "Keep the original columns too",
        },
    ]

    def start_app(self, df=None, db=None):
        delimiter = self.inputs["delimiter"]
        self.delimiter = self.inputs["custom"] if delimiter == "other" else delimiter
        how = {"columns": self._to_columns, "rows": self._to_rows, "combine": self._combine}
        return how[self.inputs["mode"]](df)

    # --- Splitting ---

    def _to_columns(self, df):
        """Each column that is split makes way for name_1, name_2 and so on."""
        found, taken, parts = self._columns_to_split(df), names_of(df), []
        for position, name in enumerate(df.columns):
            if position not in found or self.inputs["keep"]:
                parts.append(df.iloc[:, position])
            if position not in found:
                continue
            most = found[position].str.count(re.escape(self.delimiter)).max()
            if most >= self.MAX_PARTS:
                raise ValueError(
                    f'"{name}" would become {int(most) + 1:,} columns, and {self.MAX_PARTS} is '
                    "the most. Split it into rows instead"
                )
            pieces = found[position].str.split(self.delimiter, expand=True, regex=False)
            for number in range(pieces.shape[1]):
                part = pieces.iloc[:, number].str.strip()
                parts.append(part.rename(free_name(f"{name}_{number + 1}", taken)))
        return pd.concat(parts, axis=1)

    def _to_rows(self, df):
        """A row for every part. The other columns repeat their values."""
        found = self._columns_to_split(df)
        if len(found) > 1:
            names = ", ".join(f'"{df.columns[position]}"' for position in found)
            raise ValueError(f"only one column can be split into rows. Tick one of {names}")
        ((position, values),) = found.items()
        name, result = df.columns[position], df.reset_index(drop=True)
        parts = values.reset_index(drop=True).str.split(self.delimiter, regex=False).explode()
        result = result.loc[parts.index].reset_index(drop=True)
        parts = parts.str.strip().reset_index(drop=True)
        if self.inputs["keep"]:
            result.insert(position + 1, free_name(f"{name}_part", names_of(df)), parts)
        else:
            result.isetitem(position, parts)
        return result

    def _columns_to_split(self, df) -> dict[int, pd.Series]:
        """The values of the columns that have the delimiter, by position."""
        chosen, found = self.inputs["columns"], {}
        for position, name in enumerate(df.columns):
            column = df.iloc[:, position]
            if chosen and name not in chosen:
                continue
            if not chosen:  # leave times and the like alone
                if not is_text(column):
                    continue
                column = column.where(column.map(lambda value: isinstance(value, str)).astype(bool))
            values = as_text(column)
            if values.str.contains(self.delimiter, regex=False, na=False).any():
                found[position] = values
        if not found:
            where = "the chosen columns" if chosen else "any text column"
            shown = {"\t": "tab", " ": "space"}.get(self.delimiter, f'"{self.delimiter}"')
            raise ValueError(f"there is no {shown} in {where}, so there is nothing to split")
        return found

    # --- Combining ---

    def _combine(self, df):
        """The new column comes where the first of the old ones was."""
        chosen = self.inputs["columns"]
        used = [i for i, name in enumerate(df.columns) if not chosen or name in chosen]
        texts = [as_text(df.iloc[:, position]).fillna("") for position in used]
        if self.inputs["skip_empty"]:
            combined = [
                self.delimiter.join(part for part in row if part.strip()) for row in zip(*texts)
            ]
        else:
            combined = [self.delimiter.join(row) for row in zip(*texts)]
        keep = self.inputs["keep"]
        result = df if keep else df.iloc[:, [i for i in range(df.shape[1]) if i not in used]]
        result = result.copy()
        name = free_name(self.inputs["new_name"].strip(), names_of(result))
        place = used[-1] + 1 if keep else used[0]
        result.insert(place, name, pd.Series(combined, index=df.index, dtype="str"))
        return result
