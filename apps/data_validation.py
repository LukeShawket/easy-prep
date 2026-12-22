import pandas as pd


class DataValidation:
    CHECKS = ["Data Type", "Empty Fields", "Format", "Uniqueness", "Range"]

    b_name = "Data Validation"
    title = "Data Validation"
    description = "Check the quality of each column. The result has one row per column."
    input_schema = [
        {
            "id": "columns",
            "type": "multiselect",
            "label": "Columns",
            "options": "columns",
            "help": "Leave empty to check every column.",
        },
        {
            "id": "checks",
            "type": "multiselect",
            "label": "Checks",
            "options": CHECKS,
            "default": CHECKS,
            "required": True,
        },
    ]

    def start_app(self, df=None, db=None):
        columns = self.inputs["columns"] or df.columns
        checks = self.inputs["checks"]
        return pd.DataFrame([self._check(df[column], checks) for column in columns])

    def _check(self, series, checks) -> dict:
        result = {"Column": series.name}
        is_text = pd.api.types.is_string_dtype(series) or series.dtype == "object"

        if "Data Type" in checks:
            result["Data Type"] = str(series.dtype)
        if "Empty Fields" in checks:
            result["Empty Fields"] = int(series.isna().sum())
        if "Format" in checks:
            # Text that is missing or blank
            blank = series.isna() | series.astype(str).str.strip().eq("") if is_text else None
            result["Format"] = f"{int(blank.sum())} potential issues" if is_text else "N/A"
        if "Uniqueness" in checks:
            result["Uniqueness"] = int(series.astype(str).duplicated().sum())
        if "Range" in checks:
            is_number = pd.api.types.is_numeric_dtype(series)
            result["Range"] = f"{series.min()} - {series.max()}" if is_number else "N/A"
        return result
