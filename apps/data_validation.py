import re

import pandas as pd

from services.tool_columns import as_text, is_empty, is_text

_NUMBER = re.compile(r"[-+]?[$€£]?\s?\d[\d,. ]*%?")
_EMAIL = r"[^@\s,;]+@[^@\s,;]+\.[^@\s,;.]+"
_URL = r"https?://[^\s/]+\.[^\s]+"


class DataValidation:
    b_name = "Data Validation"
    title = "Data Validation"
    description = (
        "Find out what is wrong with your data: get a report on every column, "
        "or list each cell that breaks your rules."
    )
    input_schema = [
        {
            "id": "mode",
            "type": "radio",
            "label": "What to do",
            "options": [
                ("report", "Report on every column, with likely problems"),
                ("rules", "Check my rules, and list the cells that break them"),
            ],
        },
        {
            "id": "columns",
            "type": "multiselect",
            "label": "Columns",
            "options": "columns",
            "help": "Leave empty to check every column.",
        },
        {
            "id": "not_empty",
            "type": "checkbox",
            "label": "Must be filled in",
            "default": True,
            "visible_if": {"field": "mode", "values": ["rules"]},
        },
        {
            "id": "unique",
            "type": "checkbox",
            "label": "Must be different in every row",
            "visible_if": {"field": "mode", "values": ["rules"]},
        },
        {
            "id": "kind",
            "type": "select",
            "label": "Must be",
            "options": [
                ("any", "Anything"),
                ("number", "A number"),
                ("whole", "A whole number"),
                ("date", "A date"),
                ("email", "An email address"),
                ("url", "A web address"),
            ],
            "visible_if": {"field": "mode", "values": ["rules"]},
        },
        {
            "id": "low",
            "type": "text",
            "label": "Smallest number allowed",
            "placeholder": "No limit",
            "visible_if": {"field": "mode", "values": ["rules"]},
        },
        {
            "id": "high",
            "type": "text",
            "label": "Largest number allowed",
            "placeholder": "No limit",
            "visible_if": {"field": "mode", "values": ["rules"]},
        },
        {
            "id": "allowed",
            "type": "textarea",
            "label": "Only these values",
            "placeholder": "One on each line",
            "visible_if": {"field": "mode", "values": ["rules"]},
        },
        {
            "id": "pattern",
            "type": "text",
            "label": "Must match this regular expression",
            "placeholder": r"e.g. [A-Z]{2}-\d{4}",
            "visible_if": {"field": "mode", "values": ["rules"]},
        },
    ]

    def start_app(self, df=None, db=None):
        columns = self.inputs["columns"] or list(df.columns)
        if self.inputs["mode"] == "rules":
            return self._check_rules(df, columns)
        return pd.DataFrame([self._describe(df[column]) for column in columns])

    # --- The report ---

    def _describe(self, column) -> dict:
        empty = is_empty(column)
        filled = column[~empty]
        text = as_text(filled)
        counts = text.value_counts()
        is_ordered = not is_text(column) and len(filled)
        smallest, largest = "", ""
        if is_ordered:
            smallest, largest = as_text(pd.Series([filled.min(), filled.max()]))
        share = 100 * empty.mean() if len(column) else 0
        return {
            "Column": column.name,
            "Likely problems": "; ".join(self._problems(column, filled, text, counts)) or "None found",
            "Type": self._type_name(column),
            "Filled": len(filled),
            "Empty": int(empty.sum()),
            "Empty %": round(share, 1),
            "Different values": len(counts),
            "Most common": f"{counts.index[0][:60]} ({counts.iloc[0]:,}×)" if len(counts) else "",
            "Smallest": smallest,
            "Largest": largest,
        }

    @staticmethod
    def _type_name(column) -> str:
        types = pd.api.types
        for is_type, name in (
            (types.is_bool_dtype, "True or false"),
            (types.is_integer_dtype, "Whole number"),
            (types.is_float_dtype, "Number"),
            (types.is_datetime64_any_dtype, "Date and time"),
        ):
            if is_type(column):
                return name
        return "Text"

    def _problems(self, column, filled, text, counts) -> list[str]:
        if not len(filled):
            return ["Nothing is filled in"]
        found = []
        if empty := len(column) - len(filled):
            found.append(f"{empty:,} empty")
        if len(counts) == 1 and len(filled) > 1:
            found.append("The same value everywhere")
        # Almost always different, so it is probably meant to be an ID
        repeated = len(filled) - len(counts)
        if repeated and len(filled) >= 20 and repeated / len(filled) <= 0.05:
            found.append(f"{repeated:,} repeated in a column that looks like an ID")
        if is_text(column):
            found += self._text_problems(text, counts)
        elif pd.api.types.is_numeric_dtype(column) and not pd.api.types.is_bool_dtype(column):
            found += self._number_problems(filled)
        return found

    def _text_problems(self, text, counts) -> list[str]:
        found = []
        if spaces := int((text != text.str.strip()).sum()):
            found.append(f"{spaces:,} with spaces at the start or end")
        # The same but for spaces and capitals, such as Paris and PARIS
        names = pd.Series(counts.index, dtype="str")
        plain = names.str.split().str.join(" ").str.casefold()
        variants = names[plain.duplicated(keep=False) & (names == names.str.strip())]
        if len(variants) > 1:
            first = variants[plain[variants.index] == plain[variants.index[0]]]
            if len(first) > 1:
                found.append(
                    f'Written in different ways, such as "{first.iloc[0]}" and "{first.iloc[1]}"'
                )
        for name, fits in (("numbers", self._are_numbers), ("dates", self._are_dates)):
            is_kind = fits(text.str.strip())
            if is_kind.mean() >= 0.8:
                odd = text[~is_kind]
                but = f', except {len(odd):,} such as "{odd.iloc[0][:40]}"' if len(odd) else ""
                found.append(f"Looks like {name} stored as text{but}")
                break
        return found

    @staticmethod
    def _number_problems(filled) -> list[str]:
        """Values far outside of where the middle half is."""
        values = filled.astype(float)
        low, high = values.quantile([0.25, 0.75])
        reach = 3 * (high - low)
        if len(values) < 20 or not reach:
            return []
        far = values[(values < low - reach) | (values > high + reach)]
        if not len(far):
            return []
        example = as_text(far.head(1)).iloc[0]
        return [f"{len(far):,} unusually small or large, such as {example}"]

    # --- What a value is ---

    @staticmethod
    def _are_numbers(text) -> pd.Series:
        return text.str.fullmatch(_NUMBER).astype(bool)

    @staticmethod
    def _are_dates(text) -> pd.Series:
        looks_right = text.str.contains(r"\d{1,4}[-/. ]\w{1,9}[-/. ,]+\d{1,4}", regex=True)
        dates = pd.to_datetime(text.where(looks_right), errors="coerce", format="mixed")
        # 31/12/2025 is one too, where the day comes first
        rest = pd.to_datetime(
            text.where(looks_right & dates.isna()), errors="coerce", format="mixed", dayfirst=True
        )
        return dates.notna() | rest.notna()

    # --- Rules ---

    def _check_rules(self, df, columns):
        """One row for every cell that breaks a rule, and for every rule that it breaks."""
        parts = []
        for name in columns:
            column = df[name].reset_index(drop=True)
            empty = is_empty(column)
            text = as_text(column)
            for problem, is_wrong in self._broken(column, text, empty):
                rows = is_wrong[is_wrong].index
                parts.append(
                    pd.DataFrame(
                        {"Row": rows + 1, "Column": name, "Value": text[rows].array, "Problem": problem}
                    )
                )
        found = [part for part in parts if len(part)]
        if not found:
            nothing = f"No problems found in {len(df):,} rows"
            return pd.DataFrame({"Row": [None], "Column": [None], "Value": [None], "Problem": [nothing]})
        result = pd.concat(found, ignore_index=True)
        return result.sort_values("Row", kind="stable", ignore_index=True)

    def _broken(self, column, text, empty):
        """Every rule that was set, with the cells that break it. Empty ones only break one."""
        inputs, filled = self.inputs, ~empty
        if inputs["not_empty"]:
            yield "Empty", empty
        if inputs["unique"]:
            yield "Not unique", filled & text.where(filled).duplicated(keep=False)
        numbers = pd.to_numeric(column if not is_text(column) else text, errors="coerce")
        is_date = pd.api.types.is_datetime64_any_dtype(column)
        if is_date:
            numbers = pd.Series(float("nan"), index=column.index)
        kind = inputs["kind"]
        if kind == "number":
            yield "Not a number", filled & numbers.isna()
        elif kind == "whole":
            yield "Not a whole number", filled & ~(numbers % 1 == 0).fillna(False).astype(bool)
        elif kind == "date" and not is_date:
            yield "Not a date", filled & ~self._are_dates(text.fillna("").str.strip())
        elif kind in ("email", "url"):
            pattern, what = (_EMAIL, "an email") if kind == "email" else (_URL, "a web")
            fits = text.fillna("").str.strip().str.fullmatch(pattern)
            yield f"Not {what} address", filled & ~fits.astype(bool)

        low, high = self._limit("low"), self._limit("high")
        if kind == "any" and (low is not None or high is not None):
            yield "Not a number", filled & numbers.isna()
        if low is not None:
            yield f"Smaller than {inputs['low'].strip()}", (numbers < low).fillna(False).astype(bool)
        if high is not None:
            yield f"Larger than {inputs['high'].strip()}", (numbers > high).fillna(False).astype(bool)

        allowed = {line.strip() for line in inputs["allowed"].splitlines() if line.strip()}
        if allowed:
            yield "Not one of the allowed values", filled & ~text.str.strip().isin(allowed)
        if pattern := inputs["pattern"].strip():
            try:
                fits = text.fillna("").str.fullmatch(re.compile(pattern))
            except re.error as e:
                raise ValueError(f"the regular expression is not valid: {e}") from e
            yield "Doesn't match the pattern", filled & ~fits.astype(bool)

    def _limit(self, field: str) -> float | None:
        text = self.inputs[field].strip()
        if not text:
            return None
        try:
            return float(text.replace(",", ""))
        except ValueError:
            raise ValueError(f'"{text}" is not a number, so it can\'t be a limit') from None
