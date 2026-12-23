import pandas as pd

from services.tool_columns import free_name, names_of, row_keys, take_rows


class JoinTables:
    b_name = "Join Tables"
    title = "Join Tables"
    description = "Look up matching rows in another table, and add its columns to the open one."
    MAX_ROWS = 20_000_000
    input_schema = [
        {
            "id": "other",
            "type": "select",
            "label": "Join with",
            "options": "tables",
            "required": True,
        },
        {
            "id": "key",
            "type": "select",
            "label": "Match this column",
            "options": "columns",
            "required": True,
        },
        {
            "id": "other_key",
            "type": "select",
            "label": "With this column of the other table",
            "options": "columns",
            "table": "other",
            "required": True,
        },
        {
            "id": "has_second",
            "type": "checkbox",
            "label": "Match on a second column too",
        },
        {
            "id": "key_2",
            "type": "select",
            "label": "Also match this column",
            "options": "columns",
            "required": True,
            "visible_if": {"field": "has_second"},
        },
        {
            "id": "other_key_2",
            "type": "select",
            "label": "With this column of the other table",
            "options": "columns",
            "table": "other",
            "required": True,
            "visible_if": {"field": "has_second"},
        },
        {
            "id": "ignore_case",
            "type": "checkbox",
            "label": "Ignore upper and lower case",
        },
        {
            "id": "rows",
            "type": "radio",
            "label": "Rows to keep",
            "options": [
                ("left", "Every row of the open table"),
                ("inner", "Only rows with a match"),
                ("outer", "Every row of both tables"),
                ("anti", "Only rows of the open table without a match"),
            ],
        },
        {
            "id": "several",
            "type": "radio",
            "label": "If several rows of the other table match",
            "options": [("all", "Keep them all, which repeats the row"), ("first", "Use the first")],
            "visible_if": {"field": "rows", "values": ["left", "inner", "outer"]},
        },
        {
            "id": "add",
            "type": "multiselect",
            "label": "Columns to add",
            "options": "columns",
            "table": "other",
            "help": "Leave empty to add every column.",
            "visible_if": {"field": "rows", "values": ["left", "inner", "outer"]},
        },
    ]

    def start_app(self, df=None, db=None):
        inputs, other = self.inputs, self.tables[self.inputs["other"]]
        columns, other_columns = [inputs["key"]], [inputs["other_key"]]
        if inputs["has_second"]:
            columns.append(inputs["key_2"])
            other_columns.append(inputs["other_key_2"])
        left = self._keys(df, columns)
        right = self._keys(other, other_columns)
        if inputs["rows"] == "anti":
            return df[~left["key"].isin(set(right["key"].dropna())).array].reset_index(drop=True)
        if inputs["several"] == "first":
            right = right[~right["key"].duplicated() | right["key"].isna()]

        # An empty key matches nothing, not even another empty one
        left["key"] = left["key"].fillna("\x1eleft " + left["row"].astype(str))
        right["key"] = right["key"].fillna("\x1eright " + right["row"].astype(str))
        size = left["key"].map(right["key"].value_counts()).sum()
        if size > self.MAX_ROWS:
            raise ValueError(
                f"that would make {int(size):,} rows, because many rows match many others. "
                "Match on a second column too, or use only the first match"
            )
        pairs = left.merge(right, on="key", how=inputs["rows"], suffixes=("", "_other"), sort=False)
        if inputs["rows"] == "outer":  # which sorts by the key
            pairs = pairs.sort_values(["row", "row_other"], na_position="last")

        result = take_rows(df, pairs["row"])
        found = take_rows(other, pairs["row_other"])
        if inputs["rows"] == "outer":  # rows of only the other table still have a key
            for mine, theirs in zip(columns, other_columns):
                is_new = pairs["row"].isna().array
                if is_new.any():
                    values = result[mine].astype(object)
                    values[is_new] = found[theirs].astype(object)[is_new]
                    result[mine] = values.infer_objects()
        added = inputs["add"] or [c for c in other.columns if c not in other_columns]
        taken = names_of(df)
        new = [found[column].rename(free_name(str(column), taken)) for column in added]
        return pd.concat([result, *new], axis=1)

    def _keys(self, df, columns) -> pd.DataFrame:
        """The key of every row, and where that is."""
        keys = row_keys(df, columns, self.inputs["ignore_case"])
        return pd.DataFrame({"key": keys.array, "row": range(len(df))})
