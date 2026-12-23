import pandas as pd

from services.tool_columns import is_empty, is_text


class FillEmpty:
    b_name = "Fill Empty Cells"
    title = "Fill Empty Cells"
    description = "Fill gaps with a value, with the cell above or below, or with an average."
    input_schema = [
        {
            "id": "columns",
            "type": "multiselect",
            "label": "Columns",
            "options": "columns",
            "help": "Leave empty to use every column that the filling fits in.",
        },
        {
            "id": "how",
            "type": "select",
            "label": "Fill with",
            "options": [
                ("value", "A value"),
                ("above", "The last filled cell above"),
                ("below", "The next filled cell below"),
                ("mean", "The average of the column"),
                ("median", "The median of the column"),
                ("common", "The most common value of the column"),
            ],
        },
        {
            "id": "value",
            "type": "text",
            "label": "Value",
            "required": True,
            "visible_if": {"field": "how", "values": ["value"]},
        },
    ]

    def start_app(self, df=None, db=None):
        chosen, df = self.inputs["columns"], df.copy()
        for column in chosen or df.columns:
            empty = is_empty(df[column])
            if not empty.any():
                continue
            try:
                df[column] = self._fill(df[column].mask(empty), empty)
            except ValueError:
                if chosen:  # else it only doesn't fit in this one
                    raise
        return df

    def _fill(self, column, empty):
        how = self.inputs["how"]
        if how == "above":
            return column.ffill()
        if how == "below":
            return column.bfill()
        if how == "common":
            common = column.mode()
            return column.fillna(common.iloc[0]) if len(common) else column
        if how == "value":
            return column.fillna(self._value_for(column))
        if not pd.api.types.is_numeric_dtype(column) or pd.api.types.is_bool_dtype(column):
            raise ValueError(f'"{column.name}" holds no numbers')
        middle = getattr(column, how)()
        return column if pd.isna(middle) else column.astype(float).fillna(middle)

    def _value_for(self, column):
        """What was typed, in the type of the column."""
        text = self.inputs["value"]
        if is_text(column):
            return text
        try:
            if pd.api.types.is_datetime64_any_dtype(column):
                return pd.Timestamp(text, tz=column.dt.tz)
            return float(text)
        except ValueError:
            raise ValueError(f'"{text}" doesn\'t fit in "{column.name}"') from None
