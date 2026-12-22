import re

import pandas as pd


class FindReplace:
    b_name = "Find & Replace"
    title = "Find & Replace"
    description = "Replace text in many cells at once."
    input_schema = [
        {
            "id": "find",
            "type": "text",
            "label": "Find",
            "required": True,
        },
        {
            "id": "replace",
            "type": "text",
            "label": "Replace with",
            "help": "Leave empty to delete the text that is found.",
        },
        {
            "id": "mode",
            "type": "radio",
            "label": "Match",
            "options": [
                ("part", "Any part of a cell"),
                ("whole", "The whole cell"),
                ("regex", "A regular expression"),
            ],
        },
        {
            "id": "match_case",
            "type": "checkbox",
            "label": "Match upper and lower case",
        },
        {
            "id": "columns",
            "type": "multiselect",
            "label": "Columns",
            "options": "columns",
            "help": "Leave empty to search every column that holds text. "
            "Tick columns with numbers to search those too.",
        },
    ]

    def start_app(self, df=None, db=None):
        pattern = self._pattern()
        columns = self.inputs["columns"] or [c for c in df.columns if self._is_text(df[c])]
        new_text = self.inputs["replace"]
        # In a regular expression, \1 stands for a group. Elsewhere it is plain text.
        replacement = new_text if self.inputs["mode"] == "regex" else lambda match: new_text

        df = df.copy()
        for column in columns:
            df[column] = self._replace_in(df[column], pattern, replacement)
        return df

    def _pattern(self) -> re.Pattern:
        text = self.inputs["find"]
        if self.inputs["mode"] != "regex":
            text = re.escape(text)
        if self.inputs["mode"] == "whole":
            text = rf"\A{text}\Z"
        try:
            return re.compile(text, 0 if self.inputs["match_case"] else re.IGNORECASE)
        except re.error as e:
            raise ValueError(f"the regular expression is not valid: {e}") from e

    @staticmethod
    def _is_text(series) -> bool:
        return pd.api.types.is_string_dtype(series) or series.dtype == "object"

    def _replace_in(self, series, pattern, replacement):
        is_text = self._is_text(series)
        old = series.astype(object)
        new = old.map(
            lambda value: value
            if not isinstance(value, str) and (is_text or pd.isna(value))
            else pattern.sub(replacement, str(value))
        )
        if is_text:
            return new
        if new.dropna().eq(old.dropna().map(str)).all():
            return series  # nothing was found, so the numbers stay numbers
        try:
            return pd.to_numeric(new)
        except (ValueError, TypeError):
            return new
