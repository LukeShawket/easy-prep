import re

import pandas as pd


class SplitByDelimiter:
    b_name = "Split by Delimiter"
    title = "Split by Delimiter"
    description = (
        "Split the values of a column into columns of their own, such as x|y|z into x, y and z. "
        "Or put a delimiter between the columns, to export a text file without headers."
    )
    MAX_PARTS = 200
    input_schema = [
        {
            "id": "mode",
            "type": "radio",
            "label": "What to do",
            "options": [
                ("split", "Split values into columns"),
                ("insert", "Put the delimiter between the columns"),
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
            ],
        },
        {
            "id": "columns",
            "type": "multiselect",
            "label": "Columns",
            "options": "columns",
            "help": "Leave empty to use every column. Only those with the delimiter are split.",
        },
        {
            "id": "keep",
            "type": "checkbox",
            "label": "Keep the original column too",
            "visible_if": {"field": "mode", "values": ["split"]},
        },
    ]

    def start_app(self, df=None, db=None):
        if self.inputs["mode"] == "insert":
            return self._insert(df)
        return self._split(df)

    def _split(self, df):
        """Each column that is split makes way for name_1, name_2 and so on."""
        delimiter, chosen = self.inputs["delimiter"], self.inputs["columns"]
        taken = {str(column) for column in df.columns}
        parts, has_split = [], False
        for position, name in enumerate(df.columns):
            column = df.iloc[:, position]
            pieces = None
            if not chosen or name in chosen:
                pieces = self._pieces(column, name, delimiter, is_chosen=bool(chosen))
            if pieces is None or self.inputs["keep"]:
                parts.append(column)
            if pieces is None:
                continue
            has_split = True
            for number in range(pieces.shape[1]):
                parts.append(pieces.iloc[:, number].rename(self._free_name(name, number + 1, taken)))
        if not has_split:
            where = "the chosen columns" if chosen else "any text column"
            shown = "tab" if delimiter == "\t" else f'"{delimiter}"'
            raise ValueError(f"there is no {shown} in {where}, so there is nothing to split")
        return pd.concat(parts, axis=1)

    def _pieces(self, column, name, delimiter: str, is_chosen: bool):
        """The parts of every value, None if the delimiter isn't in there."""
        is_text = column.map(lambda value: isinstance(value, str)).astype(bool)
        # Without a choice, leave times and the like alone
        values = column.where(column.isna(), column.astype(str)) if is_chosen else column.where(is_text)
        values = values.astype("str")
        # As it is, since | and ^ mean something else in a regular expression
        counts = values.str.count(re.escape(delimiter))
        most = counts.max()
        if pd.isna(most) or most == 0:
            return None
        if most >= self.MAX_PARTS:
            raise ValueError(
                f'"{name}" would become {int(most) + 1:,} columns, and {self.MAX_PARTS} is the most'
            )
        pieces = values.str.split(delimiter, expand=True, regex=False)
        return pieces.apply(lambda piece: piece.str.strip())

    @staticmethod
    def _free_name(name, number: int, taken: set[str]) -> str:
        candidate = f"{name}_{number}"
        while candidate in taken:  # the table may have a column like that
            candidate += "_new"
        taken.add(candidate)
        return candidate

    def _insert(self, df):
        columns = self.inputs["columns"] or list(df.columns)
        # Leave out the delimiters of an earlier run
        columns = [column for column in columns if not str(column).startswith("delim_")]

        result = pd.DataFrame(index=df.index)
        for i, column in enumerate(columns):
            result[column] = df[column]
            if i < len(columns) - 1:
                result[f"delim_{i}"] = self.inputs["delimiter"]
        return result
