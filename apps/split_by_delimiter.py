import pandas as pd


class SplitByDelimiter:
    b_name = "Split by Delimiter"
    title = "Split by Delimiter"
    description = (
        "Put a column with a delimiter between the columns, for example to export "
        "a text file without headers in which the values are separated."
    )
    input_schema = [
        {
            "id": "delimiter",
            "type": "select",
            "label": "Delimiter",
            "options": [
                (",", "Comma  ,"),
                ("|", "Pipe  |"),
                ("\t", "Tab"),
                (";", "Semicolon  ;"),
                (":", "Colon  :"),
                ("^", "Caret  ^"),
                ("%", "Percent  %"),
                ("@", "At sign  @"),
            ],
        },
        {
            "id": "columns",
            "type": "multiselect",
            "label": "Columns",
            "options": "columns",
            "help": "Leave empty to use every column.",
        },
    ]

    def start_app(self, df=None, db=None):
        columns = self.inputs["columns"] or list(df.columns)
        # Leave out the delimiters of an earlier run
        columns = [column for column in columns if not str(column).startswith("delim_")]

        result = pd.DataFrame(index=df.index)
        for i, column in enumerate(columns):
            result[column] = df[column]
            if i < len(columns) - 1:
                result[f"delim_{i}"] = self.inputs["delimiter"]
        return result
