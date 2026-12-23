import pandas as pd

from services.tool_columns import as_text, is_empty


class MaskData:
    b_name = "Mask Sensitive Data"
    title = "Mask Sensitive Data"
    description = "Hide names, emails, card numbers and the like before you share a table."
    input_schema = [
        {
            "id": "columns",
            "type": "multiselect",
            "label": "Columns to hide",
            "options": "columns",
            "required": True,
        },
        {
            "id": "how",
            "type": "radio",
            "label": "How",
            "options": [
                ("code", "Replace each value with a code, the same one wherever it is repeated"),
                ("end", "Show only the last characters"),
                ("all", "Hide everything"),
            ],
        },
        {
            "id": "keep",
            "type": "slider",
            "label": "Characters to show",
            "min": 1,
            "max": 6,
            "default": 4,
            "visible_if": {"field": "how", "values": ["end"]},
        },
    ]

    def start_app(self, df=None, db=None):
        df, how = df.copy(), self.inputs["how"]
        for name in self.inputs["columns"]:
            empty = is_empty(df[name])
            text = as_text(df[name]).str.strip()
            if how == "code":
                hidden = self._codes(text.mask(empty), name)
            elif how == "end":
                keep = self.inputs["keep"]
                # Of a short value, these would give away most of it
                is_long = text.str.len().fillna(0) >= 2 * keep
                hidden = ("***" + text.str[-keep:]).where(is_long, "***")
            else:
                hidden = pd.Series("***", index=df.index)
            df[name] = hidden.astype("str").mask(empty)
        return df

    @staticmethod
    def _codes(text, name):
        """In a random order, so that a code says nothing about where its value was first."""
        values = pd.Series(text.dropna().unique()).sample(frac=1)
        codes = {value: f"{name} {number}" for number, value in enumerate(values, start=1)}
        return text.map(codes)
