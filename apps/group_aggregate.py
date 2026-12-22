import pandas as pd


class GroupAggregate:
    NEED_NUMBERS = ("sum", "mean", "median")
    MAX_PIVOT_COLUMNS = 200

    b_name = "Group & Pivot"
    title = "Group & Pivot"
    description = "Summarize rows that belong together, with one row for each group."
    input_schema = [
        {
            "id": "groups",
            "type": "multiselect",
            "label": "Group by",
            "options": "columns",
            "required": True,
        },
        {
            "id": "how",
            "type": "select",
            "label": "Calculate",
            "options": [
                ("size", "Number of rows"),
                ("sum", "Sum"),
                ("mean", "Average"),
                ("median", "Median"),
                ("min", "Smallest value"),
                ("max", "Largest value"),
                ("count", "Number of filled cells"),
                ("nunique", "Number of different values"),
            ],
        },
        {
            "id": "values",
            "type": "multiselect",
            "label": "Of these columns",
            "options": "columns",
            "required": True,
            "visible_if": {
                "field": "how",
                "values": ["sum", "mean", "median", "min", "max", "count", "nunique"],
            },
        },
        {
            "id": "pivot",
            "type": "checkbox",
            "label": "Pivot: spread the values of a column across new columns",
        },
        {
            "id": "across",
            "type": "select",
            "label": "Column to spread",
            "options": "columns",
            "visible_if": {"field": "pivot"},
        },
    ]

    def start_app(self, df=None, db=None):
        groups, how = self.inputs["groups"], self.inputs["how"]
        across = self.inputs["across"]
        if across in groups:
            raise ValueError(f'"{across}" can\'t be spread and grouped by at the same time')
        keys = groups + [across] if across else groups

        values = {}  # name of the new column -> what it is calculated from
        if how == "size":
            values["rows"] = pd.Series(1, index=df.index)
        for column in self.inputs["values"]:
            if how in self.NEED_NUMBERS and not pd.api.types.is_numeric_dtype(df[column]):
                raise ValueError(f'"{column}" holds no numbers')
            values[f"{column}_{how}"] = df[column]

        # Grouped by position, since a new column may be named like a group
        table = pd.DataFrame({i: series for i, series in enumerate(values.values())})
        grouped = table.groupby([df[key] for key in keys], dropna=False)
        result = grouped.agg("sum" if how == "size" else how)
        result.columns = list(values)
        if across:
            result = self._spread(result, how)

        new_columns = [self._free_name(name, groups) for name in result.columns]
        result.columns = new_columns
        index = result.index.to_frame(index=False)
        index.columns = groups
        return pd.concat([index, result.reset_index(drop=True)], axis=1)

    def _spread(self, result, how):
        count = result.index.get_level_values(-1).nunique(dropna=False)
        if count > self.MAX_PIVOT_COLUMNS:
            raise ValueError(
                f"that would make {count:,} new columns, "
                f"and {self.MAX_PIVOT_COLUMNS} is the most that can be shown"
            )
        # Where a combination has no rows, a count is 0 and anything else is empty
        fill = 0 if how in ("size", "count", "nunique") else None
        only_one = len(result.columns) == 1
        result = result.unstack(fill_value=fill)
        result.columns = [
            self._label(value) if only_one else f"{self._label(value)}_{name}"
            for name, value in result.columns
        ]
        return result

    @staticmethod
    def _label(value) -> str:
        return "(empty)" if pd.isna(value) else str(value)

    @staticmethod
    def _free_name(name: str, taken: list) -> str:
        while name in taken:
            name += "_"
        return name
