import re

import pandas as pd


class CleanData:
    b_name = "Clean & Remove Duplicates"
    title = "Clean & Remove Duplicates"
    description = "Tidy up text, and drop rows that are empty or repeated."
    input_schema = [
        {
            "id": "columns",
            "type": "multiselect",
            "label": "Columns",
            "options": "columns",
            "help": "Leave empty to clean every column. Other columns are kept as they are.",
        },
        {
            "id": "trim",
            "type": "checkbox",
            "label": "Trim spaces at the start and end of text",
            "default": True,
        },
        {
            "id": "collapse",
            "type": "checkbox",
            "label": "Turn repeated spaces inside text into one",
        },
        {
            "id": "blank_to_empty",
            "type": "checkbox",
            "label": "Treat blank text as an empty cell",
            "default": True,
        },
        {
            "id": "case",
            "type": "select",
            "label": "Letter case",
            "options": [
                ("keep", "Keep as it is"),
                ("lower", "lower case"),
                ("upper", "UPPER CASE"),
                ("title", "Title Case"),
            ],
        },
        {
            "id": "drop_empty",
            "type": "checkbox",
            "label": "Remove rows in which all of these columns are empty",
        },
        {
            "id": "drop_duplicates",
            "type": "checkbox",
            "label": "Remove duplicate rows",
            "default": True,
        },
        {
            "id": "keep",
            "type": "radio",
            "label": "Of rows with the same values in these columns, keep",
            "options": [("first", "The first one"), ("last", "The last one")],
            "visible_if": {"field": "drop_duplicates"},
        },
    ]

    def start_app(self, df=None, db=None):
        columns = self.inputs["columns"] or list(df.columns)
        df = df.copy()
        for column in columns:
            if pd.api.types.is_string_dtype(df[column]) or df[column].dtype == "object":
                df[column] = df[column].map(self._clean)

        if self.inputs["drop_empty"]:
            df = df.dropna(subset=columns, how="all")
        if self.inputs["drop_duplicates"]:
            # Compared as text, since cells with lists can't be compared directly
            keys = df[columns].astype(str)
            df = df[~keys.duplicated(keep=self.inputs["keep"])]
        return df.reset_index(drop=True)

    def _clean(self, value):
        if not isinstance(value, str):
            return value
        if self.inputs["trim"]:
            value = value.strip()
        if self.inputs["collapse"]:
            value = re.sub(r"\s+", " ", value)
        if self.inputs["blank_to_empty"] and not value.strip():
            return None
        if self.inputs["case"] != "keep":
            value = getattr(value, self.inputs["case"])()
        return value
