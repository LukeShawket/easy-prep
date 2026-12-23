from services.tool_columns import as_text


class TopRows:
    b_name = "Keep Top Rows"
    title = "Keep Top Rows"
    description = (
        "Keep the largest, smallest, newest or oldest rows, of the whole table or of every "
        "group. For example the last order of each customer."
    )
    input_schema = [
        {
            "id": "by",
            "type": "select",
            "label": "Sort by",
            "options": "columns",
            "required": True,
        },
        {
            "id": "order",
            "type": "radio",
            "label": "Keep",
            "options": [("top", "The largest or newest"), ("bottom", "The smallest or oldest")],
        },
        {
            "id": "count",
            "type": "int",
            "label": "How many rows",
            "min": 1,
            "default": 1,
        },
        {
            "id": "groups",
            "type": "multiselect",
            "label": "For each",
            "options": "columns",
            "help": "Such as a customer. Leave empty to take them from the whole table.",
        },
    ]

    def start_app(self, df=None, db=None):
        by, groups = self.inputs["by"], self.inputs["groups"]
        options = {"ascending": self.inputs["order"] == "bottom", "kind": "stable"}
        values = df[by].reset_index(drop=True)
        try:
            order = values.dropna().sort_values(**options).index
        except TypeError:  # a mix of types, such as numbers and text
            order = as_text(values.dropna()).sort_values(**options).index
        ranked = df.reset_index(drop=True).loc[order]  # a row without a value has no rank
        if not groups:
            return ranked.head(self.inputs["count"]).reset_index(drop=True)
        keys = [as_text(ranked[group]) for group in groups]
        kept = ranked.groupby(keys, dropna=False, sort=False)
        numbers = kept.ngroup()  # the rows of a group stay together
        kept = kept.head(self.inputs["count"])
        return kept.loc[numbers[kept.index].sort_values(kind="stable").index].reset_index(drop=True)
