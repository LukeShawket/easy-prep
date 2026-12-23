"""The built-in tools for several tables, and those for one, with the rows that are difficult."""

import unittest

import pandas as pd

from apps.compare_tables import CompareTables
from apps.data_validation import DataValidation
from apps.date_parts import DateParts
from apps.fill_empty import FillEmpty
from apps.join_tables import JoinTables
from apps.mask_data import MaskData
from apps.split_by_delimiter import SplitCombine
from apps.stack_tables import StackTables
from apps.top_rows import TopRows
from apps.unpivot import Unpivot
from services.plugin_loader import load_plugins
from services.plugin_schema import PluginSchema
from tests.clicks import ClickTestCase


def run(tool, df, tables=None, **inputs):
    """Run a tool as the app does, with the defaults of its form for whatever isn't given."""
    values = {}
    for field in PluginSchema.read(tool()):
        value = field.default
        if value is None and field.type in ("radio", "select") and not isinstance(field.options, str):
            value = field.options[0].value
        values[field.id] = field.empty_value if value is None and field.type != "radio" else value
    unknown = set(inputs) - set(values)
    assert not unknown, unknown
    plugin = tool()
    PluginSchema.pass_values(plugin, values | inputs, tables)
    before = df.copy(deep=True)
    result = plugin.start_app(df=df)
    pd.testing.assert_frame_equal(df, before)  # a tool leaves its table alone
    return result


def rows(df) -> list[list]:
    return [[None if pd.isna(v) else v for v in row] for row in df.astype(object).values.tolist()]


class JoinTest(unittest.TestCase):
    def setUp(self):
        self.orders = pd.DataFrame(
            {"id": [1, 2, 3, 4], "customer": [10.0, 20.0, None, 40.0], "name": ["a", "b", "c", "d"]}
        )
        # Text here and numbers there, one twice, and an empty one
        self.customers = pd.DataFrame(
            {"code": ["10", " 20 ", "20", None, "50"], "name": ["Ann", "Bob", "Bo", "None", "Eve"], "n": range(5)}
        )

    def join(self, **inputs):
        inputs = {"other": "c", "key": "customer", "other_key": "code"} | inputs
        return run(JoinTables, self.orders, {"c": self.customers}, **inputs)

    def test_every_row_of_the_open_table(self):
        found = self.join()
        self.assertEqual(list(found.columns), ["id", "customer", "name", "name_2", "n"])
        self.assertEqual(rows(found[["id", "name_2", "n"]]),
                         [[1, "Ann", 0], [2, "Bob", 1], [2, "Bo", 2], [3, None, None], [4, None, None]])
        self.assertEqual(str(found["n"].dtype), "Int64")

    def test_the_other_ways(self):
        self.assertEqual(list(self.join(rows="inner", several="first")["id"]), [1, 2])
        self.assertEqual(list(self.join(rows="anti")["id"]), [3, 4])
        both = self.join(rows="outer", add=["name"])
        self.assertEqual(len(both), 7)
        self.assertEqual(rows(both.tail(2)[["id", "customer", "name_2"]]),
                         [[None, None, "None"], [None, "50", "Eve"]])

    def test_two_columns(self):
        found = self.join(has_second=True, key_2="name", other_key_2="name", rows="inner")
        self.assertEqual(len(found), 0)

    def test_too_many_rows(self):
        many = pd.DataFrame({"k": [1] * 10_000})
        with self.assertRaisesRegex(ValueError, "100,000,000 rows"):
            run(JoinTables, many, {"c": many}, other="c", key="k", other_key="k")


class StackTest(unittest.TestCase):
    def test_names_types_and_source(self):
        jan = pd.DataFrame({"Id": [1, 2], "Total": [5, 6]})
        feb = pd.DataFrame({"total ": [7], "id": [1], "note": ["x"]})
        found = run(StackTables, jan, {"feb": feb}, others=["feb"])
        self.assertEqual(list(found.columns), ["source", "Id", "Total", "note"])
        self.assertEqual(rows(found), [["open table", 1, 5, None], ["open table", 2, 6, None], ["feb", 1, 7, "x"]])
        shared = run(StackTables, jan, {"j": jan}, others=["j"], columns="shared", unique=True, source=False)
        self.assertEqual(rows(shared), [[1, 5], [2, 6]])


class CompareTest(unittest.TestCase):
    def setUp(self):
        self.old = pd.DataFrame({"id": [1, 2, 3], "city": ["Rome", "Oslo", None], "n": [1, 2, 3], "gone": 0})
        self.new = pd.DataFrame({"id": ["2", "1", "4"], "city": ["oslo", "Rome", "Bern"], "n": [2.0, 9.0, 4.0]})

    def test_changes(self):
        found = run(CompareTables, self.new, {"o": self.old}, old="o", keys=["id"])
        self.assertEqual(rows(found), [
            ["Row added", "4", "", None, None],
            ["Row removed", "3", "", None, None],
            ["Cell changed", "2", "city", "Oslo", "oslo"],
            ["Cell changed", "1", "n", "1", "9"],
            ["Column removed", None, "gone", None, None],
        ])  # fmt: skip
        loose = run(CompareTables, self.new, {"o": self.old}, old="o", keys=["id"], loose=True)
        self.assertNotIn("city", list(loose["Column"]))

    def test_the_same(self):
        found = run(CompareTables, self.old, {"o": self.old}, old="o", keys=["id"])
        self.assertEqual(list(found["Change"]), ["No differences"])

    def test_keys_that_can_not_work(self):
        for keys, table, reason in (
            (["n"], self.new.assign(n=1), "more than once"),
            (["city"], self.old, "is empty"),
            (["other"], self.new.assign(other=1), "no column"),
        ):
            with self.assertRaisesRegex(ValueError, reason):
                run(CompareTables, table, {"o": self.old}, old="o", keys=keys)


class ValidationTest(unittest.TestCase):
    def problems(self, values) -> str:
        return run(DataValidation, pd.DataFrame({"a": values}))["Likely problems"][0]

    def test_report(self):
        found = run(DataValidation, pd.DataFrame({"n": [1.0, 2.0, 2.0, None], "t": ["x", " ", "x", "y"]}))
        self.assertEqual(rows(found), [
            ["n", "1 empty", "Number", 3, 1, 25.0, 2, "2 (2×)", "1", "2"],
            ["t", "1 empty", "Text", 3, 1, 25.0, 2, "x (2×)", "", ""],
        ])  # fmt: skip

    def test_likely_problems(self):
        for values, problem in (
            (["Paris", "PARIS", "Rome"], 'such as "Paris" and "PARIS"'),
            ([" a", "b", "c"], "1 with spaces at the start or end"),
            (["1", "2,5", "$3", "4", "n/a"], 'numbers stored as text, except 1 such as "n/a"'),
            (["31/12/2025", "2026-01-02", "1 Jan 2026"], "dates stored as text"),
            ([None, None], "Nothing is filled in"),
            (["x", "x"], "The same value everywhere"),
            ([*range(30), 5], "1 repeated in a column that looks like an ID"),
            ([*range(30), 10_000], "1 unusually small or large, such as 10000"),
            (["a", "b"], "None found"),
            ([True, False], "None found"),
            (["New York", "Los Angeles"], "None found"),
        ):
            with self.subTest(problem):
                self.assertIn(problem, self.problems(values))

    def check(self, values, **rules) -> list[tuple]:
        found = run(DataValidation, pd.DataFrame({"a": values}), mode="rules", **({"not_empty": False} | rules))
        return [(row, problem) for row, _, _, problem in rows(found)]

    def test_rules(self):
        for values, rules, expected in (
            (["x", " ", None], {"not_empty": True}, [(2, "Empty"), (3, "Empty")]),
            ([1, 2, 1, None, None], {"unique": True}, [(1, "Not unique"), (3, "Not unique")]),
            (["1", "x", None, "2.5"], {"kind": "whole"}, [(2, "Not a whole number"), (4, "Not a whole number")]),
            (["1", "x"], {"kind": "number"}, [(2, "Not a number")]),
            (["2026-01-31", "2026-02-31"], {"kind": "date"}, [(2, "Not a date")]),
            (["a@b.co", "a@b"], {"kind": "email"}, [(2, "Not an email address")]),
            (["https://a.co/x", "a.co"], {"kind": "url"}, [(2, "Not a web address")]),
            ([1, 5, 9], {"low": "2", "high": "8"}, [(1, "Smaller than 2"), (3, "Larger than 8")]),
            (["a", "c", None], {"allowed": "a\nb\n"}, [(2, "Not one of the allowed values")]),
            (["AB-1", "AB-12"], {"pattern": r"[A-Z]+-\d"}, [(2, "Doesn't match the pattern")]),
            ([1, 2], {"unique": True}, [(None, "No problems found in 2 rows")]),
        ):
            with self.subTest(rules):
                self.assertEqual(self.check(values, **rules), expected)
        for rules, reason in (({"low": "x"}, "not a number"), ({"pattern": "("}, "not valid")):
            with self.assertRaisesRegex(ValueError, reason):
                self.check([1], **rules)


class OneTableTest(unittest.TestCase):
    def test_split_into_rows(self):
        df = pd.DataFrame({"id": [1, 2, 3], "tags": ["a, b", "c", None]})
        self.assertEqual(rows(run(SplitCombine, df, mode="rows")), [[1, "a"], [1, "b"], [2, "c"], [3, None]])
        kept = run(SplitCombine, df, mode="rows", keep=True)
        self.assertEqual(list(kept.columns), ["id", "tags", "tags_part"])
        with self.assertRaisesRegex(ValueError, "only one column"):
            run(SplitCombine, df.assign(more="x,y"), mode="rows")

    def test_your_own_delimiter(self):
        df = pd.DataFrame({"a": ["x::y"]})
        self.assertEqual(rows(run(SplitCombine, df, delimiter="other", custom="::")), [["x", "y"]])

    def test_combine(self):
        df = pd.DataFrame({"a": [1.0, None], "b": ["x", "y"], "c": pd.to_datetime(["2026-01-02", None])})
        found = run(SplitCombine, df, mode="combine", delimiter="|", new_name="all")
        self.assertEqual(rows(found), [["1|x|2026-01-02"], ["|y|"]])
        found = run(SplitCombine, df, mode="combine", columns=["a", "b"], skip_empty=True, keep=True, new_name="b")
        self.assertEqual(list(found.columns), ["a", "b", "b_2", "c"])
        self.assertEqual(list(found["b_2"]), ["1,x", "y"])

    def test_unpivot(self):
        df = pd.DataFrame({"name": ["a", "b"], "jan": [1, 2], "feb": [3.0, None]})
        found = run(Unpivot, df, keep=["name"])
        self.assertEqual(list(found.columns), ["name", "name_2", "value"])
        self.assertEqual(rows(found), [["a", "jan", 1], ["a", "feb", 3], ["b", "jan", 2]])

    def test_fill(self):
        df = pd.DataFrame({"n": [1.0, None, 4.0], "t": ["x", "  ", "y"], "d": pd.to_datetime(["2026-01-01", None, None])})
        self.assertEqual(rows(run(FillEmpty, df, how="above"))[1][:2], [1, "x"])
        self.assertEqual(rows(run(FillEmpty, df, how="below"))[1][:2], [4, "y"])
        self.assertEqual(rows(run(FillEmpty, df, how="mean"))[1][:2], [2.5, "  "])  # no text
        zero = run(FillEmpty, df, how="value", value="0")
        self.assertEqual(rows(zero)[1][:2], [0, "0"])
        dates = run(FillEmpty, df, how="value", value="2026-05-06", columns=["d"])
        self.assertEqual(dates["d"][1], pd.Timestamp(2026, 5, 6))
        for inputs in ({"how": "mean", "columns": ["t"]}, {"how": "value", "value": "x", "columns": ["n"]}):
            with self.assertRaises(ValueError):
                run(FillEmpty, df, **inputs)

    def test_date_parts(self):
        parts = list(DateParts.PARTS)
        df = pd.DataFrame({"d": pd.to_datetime(["2026-12-23 10:30", None]), "x": 1})
        found = run(DateParts, df, column="d", parts=parts)
        self.assertEqual(rows(found)[0][1:],
                         [2026, "Q4", 12, "December", "2026-12", 52, 23, "Wednesday", "2026-12-23", 10, 1])
        self.assertEqual(rows(found)[1][1:-1], [None] * len(parts))
        text = pd.DataFrame({"d": ["03/04/2026", "x"]})
        with self.assertRaisesRegex(ValueError, 'such as "x"'):
            run(DateParts, text, column="d")
        for day_first, month in ((False, 3), (True, 4)):
            found = run(DateParts, text, column="d", on_error="empty", day_first=day_first)
            self.assertEqual(found["d_month"][0], month)

    def test_top_rows(self):
        df = pd.DataFrame({"who": ["a", "b", "a", None, "b"], "n": [1, 5, 3, 2, None]})
        self.assertEqual(rows(run(TopRows, df, by="n", count=2)), [["b", 5], ["a", 3]])
        found = run(TopRows, df, by="n", groups=["who"], order="bottom")
        self.assertCountEqual([str(row) for row in rows(found)], ["['a', 1.0]", "[None, 2.0]", "['b', 5.0]"])

    def test_mask(self):
        df = pd.DataFrame({"card": ["1234567890", "12345", None], "who": ["Ann", "Bob", "Ann"]})
        self.assertEqual(rows(run(MaskData, df, columns=["card"], how="end"))[0][0], "***7890")
        self.assertEqual([r[0] for r in rows(run(MaskData, df, columns=["card"], how="end"))][1:], ["***", None])
        codes = list(run(MaskData, df, columns=["who"])["who"])
        self.assertEqual((codes[0] == codes[2], codes[0] != codes[1]), (True, True))
        self.assertEqual({*codes}, {"who 1", "who 2"})

    def test_tables_without_rows(self):
        empty = pd.DataFrame({"a": pd.Series([], dtype="str"), "n": pd.Series([], dtype="int64")})
        for tool, inputs in (
            (DataValidation, {}), (DataValidation, {"mode": "rules", "kind": "email", "low": "1"}),
            (SplitCombine, {"mode": "combine"}), (Unpivot, {"keep": ["a"]}), (FillEmpty, {"value": "1"}),
            (DateParts, {"column": "a"}), (TopRows, {"by": "n", "groups": ["a"]}),
            (MaskData, {"columns": ["a"]}), (StackTables, {"others": ["o"]}),
            (JoinTables, {"other": "o", "key": "a", "other_key": "a"}),
            (JoinTables, {"other": "o", "key": "a", "other_key": "a", "rows": "outer"}),
            (CompareTables, {"old": "o", "keys": ["a"]}),
        ):  # fmt: skip
            with self.subTest(tool.__name__, **inputs):
                run(tool, empty, {"o": empty}, **inputs)


class InTheAppTest(ClickTestCase):
    def setUp(self):
        super().setUp()
        self.open_sales()
        self.controller.work_space.db.execute(
            "CREATE TABLE places AS SELECT * FROM (VALUES ('Rome', 'Italy', 1), ('Oslo', 'Norway', 2)) t(town, land, id)"
        )
        self.controller.refresh_catalog()

    def test_join(self):
        self.choose_tool("Join Tables")
        self.choose(self.field("other").input, "places")
        self.choose(self.field("key").input, "city")
        self.choose(self.field("other_key").input, "town")
        self.click(self.button(self.field("rows"), "Only rows with a match"))
        self.tick("add", "land")
        found = self.run_tool()
        self.assertEqual(list(found.columns), ["id", "city", "price", "land"])
        self.assertEqual(self.shown(self.dash.tool_page.table_view).total_rows, 167)

    def test_compare_and_stack(self):
        self.controller.work_space.db.execute(
            "CREATE TABLE before AS SELECT id, city, CASE id WHEN 7 THEN 0 ELSE price END AS price FROM sales"
        )
        self.controller.refresh_catalog()
        self.choose_tool("Compare Tables")
        self.choose(self.field("old").input, "before")
        self.tick("keys", "id")
        self.assertEqual(rows(self.run_tool()), [["Cell changed", "7", "price", "0", "14"]])
        self.choose_tool("Stack Tables")
        self.tick_in(self.field("others").input.list, "before")
        self.run_tool()
        self.assertEqual(self.shown(self.dash.tool_page.table_view).total_rows, 500)

    def test_every_tool_opens(self):
        tools, problems = load_plugins()
        self.assertEqual((len(tools), problems), (14, []))
        for tool in tools:
            self.choose_tool(tool.b_name)
            self.assertEqual(self.dash.process_view.title.text(), tool.title)
