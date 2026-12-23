import pandas as pd

from services.tool_columns import free_name, with_gaps


class StackTables:
    b_name = "Stack Tables"
    title = "Stack Tables"
    description = (
        "Put the rows of several tables below each other, such as one file for every month. "
        "Columns with the same name go together."
    )
    input_schema = [
        {
            "id": "others",
            "type": "multiselect",
            "label": "Tables to put below the open one",
            "options": "tables",
            "required": True,
        },
        {
            "id": "columns",
            "type": "radio",
            "label": "Columns that only some of the tables have",
            "options": [("all", "Keep them, with empty cells"), ("shared", "Leave them out")],
        },
        {
            "id": "source",
            "type": "checkbox",
            "label": "Add a column that says which table a row is from",
            "default": True,
        },
        {
            "id": "unique",
            "type": "checkbox",
            "label": "Remove rows that are in there more than once",
        },
    ]

    def start_app(self, df=None, db=None):
        tables = {"open table": df} | self.tables
        names = {}  # a name in lower case -> as the first table writes it
        parts = []
        for table in tables.values():
            new_names = [names.setdefault(str(c).strip().lower(), str(c)) for c in table.columns]
            if len(set(new_names)) < len(new_names):
                raise ValueError("a table has two columns whose names only differ in capitals")
            parts.append(with_gaps(table.set_axis(new_names, axis=1)))
        columns = list(names.values())
        if self.inputs["columns"] == "shared":
            columns = [c for c in columns if all(c in part.columns for part in parts)]
            if not columns:
                raise ValueError("the tables have no column with the same name")
        parts = [part[[c for c in columns if c in part.columns]] for part in parts]
        result = pd.concat(parts, ignore_index=True)[columns]
        if self.inputs["source"]:
            sources = [name for name, part in zip(tables, parts) for _ in range(len(part))]
            result.insert(0, free_name("source", set(names)), sources)
        if self.inputs["unique"]:
            # Compared as text, since cells with lists can't be compared directly
            result = result[~result[columns].astype(str).duplicated()].reset_index(drop=True)
        return result
