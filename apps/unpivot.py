from services.tool_columns import free_name, is_empty


class Unpivot:
    b_name = "Unpivot Columns"
    title = "Unpivot Columns"
    description = (
        "Turn columns into rows, such as Jan, Feb and Mar into one column with the month "
        "and one with the value. The opposite of a pivot."
    )
    input_schema = [
        {
            "id": "keep",
            "type": "multiselect",
            "label": "Columns to keep as they are",
            "options": "columns",
            "help": "Such as a name or ID. Their values are repeated.",
        },
        {
            "id": "turn",
            "type": "multiselect",
            "label": "Columns to turn into rows",
            "options": "columns",
            "help": "Leave empty to use all the others.",
        },
        {
            "id": "name",
            "type": "text",
            "label": "Name for the column with the old column names",
            "default": "name",
            "required": True,
        },
        {
            "id": "value",
            "type": "text",
            "label": "Name for the column with the values",
            "default": "value",
            "required": True,
        },
        {
            "id": "drop_empty",
            "type": "checkbox",
            "label": "Leave out empty values",
            "default": True,
        },
    ]

    def start_app(self, df=None, db=None):
        keep = self.inputs["keep"]
        turn = self.inputs["turn"] or [column for column in df.columns if column not in keep]
        if both := [column for column in turn if column in keep]:
            raise ValueError(f'"{both[0]}" can\'t be kept and turned into rows at the same time')
        if not turn:
            raise ValueError("there is no column left to turn into rows")
        taken = {str(column).lower() for column in keep}
        name = free_name(self.inputs["name"].strip(), taken)
        value = free_name(self.inputs["value"].strip(), taken)
        # Under other names meanwhile, since the table may have columns with these
        result = df[[*keep, *turn]].melt(keep, turn, "\x1ename", "\x1evalue", ignore_index=False)
        result = result.sort_index(kind="stable")  # the rows of a row stay together
        result.columns = [*keep, name, value]
        if self.inputs["drop_empty"]:
            result = result[~is_empty(result[value])]
        return result.reset_index(drop=True)
