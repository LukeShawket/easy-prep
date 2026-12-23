import pandas as pd

from services.tool_columns import free_name, is_empty, names_of


class DateParts:
    b_name = "Extract Date Parts"
    title = "Extract Date Parts"
    description = "Add columns with the year, month, weekday and so on of a date, to group by them."
    PARTS = {
        "year": lambda dates: dates.dt.year,
        "quarter": lambda dates: ("Q" + dates.dt.quarter.astype("Int64").astype("string")),
        "month": lambda dates: dates.dt.month,
        "month_name": lambda dates: dates.dt.month_name(),
        "year_month": lambda dates: dates.dt.strftime("%Y-%m"),
        "week": lambda dates: dates.dt.isocalendar().week,
        "day": lambda dates: dates.dt.day,
        "weekday": lambda dates: dates.dt.day_name(),
        "date": lambda dates: dates.dt.strftime("%Y-%m-%d"),
        "hour": lambda dates: dates.dt.hour,
    }
    WHOLE = ("year", "month", "week", "day", "hour")
    input_schema = [
        {
            "id": "column",
            "type": "select",
            "label": "Column with dates",
            "options": "columns",
            "required": True,
        },
        {
            "id": "parts",
            "type": "multiselect",
            "label": "Parts",
            "options": [
                ("year", "Year"),
                ("quarter", "Quarter, such as Q1"),
                ("month", "Month as a number"),
                ("month_name", "Month as a name"),
                ("year_month", "Year and month, such as 2026-01"),
                ("week", "Week of the year (ISO)"),
                ("day", "Day of the month"),
                ("weekday", "Weekday"),
                ("date", "Date without the time"),
                ("hour", "Hour"),
            ],
            "default": ["year", "month"],
            "required": True,
        },
        {
            "id": "day_first",
            "type": "checkbox",
            "label": "In dates written as text, such as 03/04/2026, the day comes first",
        },
        {
            "id": "on_error",
            "type": "radio",
            "label": "Values that aren't dates",
            "options": [("stop", "Stop and tell me"), ("empty", "Leave their parts empty")],
        },
    ]

    def start_app(self, df=None, db=None):
        name = self.inputs["column"]
        dates = self._dates(df[name])
        result, taken = df.copy(), names_of(df)
        place = list(df.columns).index(name) + 1
        for part in reversed([p for p in self.PARTS if p in self.inputs["parts"]]):
            values = self.PARTS[part](dates)
            if part in self.WHOLE:
                values = values.astype("Int64")  # without 2026.0 where a date is missing
            result.insert(place, free_name(f"{name}_{part}", taken), values)
        return result

    def _dates(self, column):
        if pd.api.types.is_datetime64_any_dtype(column):
            return column
        if pd.api.types.is_numeric_dtype(column):
            raise ValueError(f'"{column.name}" holds numbers, not dates')
        filled = ~is_empty(column)
        text = column.where(filled).astype("str").str.strip()
        dates = pd.to_datetime(
            text, errors="coerce", format="mixed", dayfirst=self.inputs["day_first"]
        )
        wrong = text[filled & dates.isna()]
        if len(wrong) and (self.inputs["on_error"] == "stop" or dates.isna().all()):
            raise ValueError(
                f'{len(wrong):,} value(s) in "{column.name}" are no dates, such as "{wrong.iloc[0]}"'
            )
        return dates
