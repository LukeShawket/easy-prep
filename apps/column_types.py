import re

import pandas as pd

TRUE_WORDS = {"true", "t", "yes", "y", "1"}
FALSE_WORDS = {"false", "f", "no", "n", "0"}


class ColumnTypes:
    b_name = "Change Types & Rename"
    title = "Change Types & Rename"
    description = "Turn columns into another type of data, and give columns better names."
    input_schema = [
        {
            "id": "columns",
            "type": "multiselect",
            "label": "Columns to change",
            "options": "columns",
            "help": "Leave empty to only rename.",
        },
        {
            "id": "type",
            "type": "select",
            "label": "New type",
            "options": [
                ("text", "Text"),
                ("integer", "Whole number"),
                ("decimal", "Decimal number"),
                ("date", "Date and time"),
                ("boolean", "True or false"),
            ],
        },
        {
            "id": "date_format",
            "type": "text",
            "label": "Date format",
            "placeholder": "%d/%m/%Y",
            "help": "How the dates are written now. Leave empty to detect it.",
            "visible_if": {"field": "type", "values": ["date"]},
        },
        {
            "id": "on_error",
            "type": "radio",
            "label": "Values that don't fit the new type",
            "options": [("stop", "Stop and tell me"), ("empty", "Leave the cell empty")],
        },
        {
            "id": "rename",
            "type": "select",
            "label": "Rename",
            "options": [
                ("none", "Keep all names"),
                ("one", "Rename one column"),
                ("snake", "Make every name lower_case_with_underscores"),
            ],
        },
        {
            "id": "old_name",
            "type": "select",
            "label": "Column to rename",
            "options": "columns",
            "visible_if": {"field": "rename", "values": ["one"]},
        },
        {
            "id": "new_name",
            "type": "text",
            "label": "New name",
            "required": True,
            "visible_if": {"field": "rename", "values": ["one"]},
        },
    ]

    def start_app(self, df=None, db=None):
        df = df.copy()
        for column in self.inputs["columns"]:
            df[column] = self._convert(df[column])
        df.columns = self._new_names(list(df.columns))
        return df

    # --- Types ---

    def _convert(self, series):
        new_type = self.inputs["type"]
        if new_type == "text":
            return series.map(str, na_action="ignore").astype("str")

        if new_type == "date":
            date_format = self.inputs["date_format"].strip() or None
            source = series if pd.api.types.is_datetime64_any_dtype(series) else series.astype("str")
            converted = pd.to_datetime(source, format=date_format, errors="coerce")
        elif new_type == "boolean":
            converted = series.map(self._to_boolean, na_action="ignore").astype("boolean")
        else:
            converted = pd.to_numeric(series, errors="coerce")
            if new_type == "integer":
                is_whole = converted.isna() | (converted % 1 == 0)
                converted = converted.where(is_whole).astype("Int64")

        failed = series[converted.isna() & series.notna()]
        if len(failed) and self.inputs["on_error"] == "stop":
            raise ValueError(
                f'{len(failed):,} value(s) in "{series.name}" don\'t fit, '
                f"such as {str(failed.iloc[0])!r}"
            )
        return converted

    @staticmethod
    def _to_boolean(value):
        word = str(value).strip().lower().removesuffix(".0")
        return True if word in TRUE_WORDS else False if word in FALSE_WORDS else None

    # --- Names ---

    def _new_names(self, names: list) -> list:
        if self.inputs["rename"] == "one":
            old, new = self.inputs["old_name"], self.inputs["new_name"].strip()
            others = {str(name).lower() for name in names if name != old}
            if not new or new.lower() in others:
                raise ValueError(f'a column can\'t be renamed to "{new}", pick another name')
            return [new if name == old else name for name in names]
        if self.inputs["rename"] == "snake":
            return self._snake_case(names)
        return names

    @staticmethod
    def _snake_case(names: list) -> list:
        result = []
        for name in names:
            words = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", str(name))
            base = re.sub(r"\W+", "_", words).strip("_").lower() or "column"
            candidate, number = base, 2
            while candidate in result:
                candidate, number = f"{base}_{number}", number + 1
            result.append(candidate)
        return result
