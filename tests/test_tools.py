"""The built-in tools, filled in and run through their forms, and every type of field."""

from datetime import date, datetime
from unittest import mock

import pandas as pd
from PyQt6.QtCore import Qt
from PyQt6.QtTest import QTest

from apps.split_by_delimiter import SplitCombine
from tests.clicks import ClickTestCase


class BuiltInToolsTest(ClickTestCase):
    def open_rows(self, text: str):
        self.csv.write_text(text, encoding="utf-8")
        self.open(self.csv)

    def pick(self, field_id: str, label: str):
        """Choose one of a field's radio buttons."""
        self.click(self.button(self.field(field_id), label))

    def test_clean(self):
        self.open_rows('name,n\n"  ann   lee ",1\n"ann lee",1\n"",2\n"",\n')
        self.choose_tool("Clean & Remove Duplicates")
        for name in ("collapse", "drop_empty"):
            self.click(self.field(name).input)
        self.choose(self.field("case").input, "Title Case")
        self.pick("keep", "The last one")
        rows = self.run_tool()
        self.assertEqual([None if pd.isna(v) else v for v in rows["name"]], ["Ann Lee", None])
        self.assertEqual(list(rows["n"]), [1, 2])

    def test_types_and_rename(self):
        self.open_rows("OrderDate,Total\n31/12/2025,1\n01/02/2026,2\n")
        self.choose_tool("Change Types & Rename")
        self.tick("columns", "OrderDate")
        self.choose(self.field("type").input, "Date and time")
        self.field("date_format").input.setText("%d/%m/%Y")
        self.choose(self.field("rename").input, "Make every name lower_case_with_underscores")
        rows = self.run_tool()
        self.assertEqual(list(rows.columns), ["order_date", "total"])
        self.assertEqual(rows["order_date"][1], pd.Timestamp(2026, 2, 1))

    def test_types_stop_or_leave_empty(self):
        self.open_rows("a\n1\nx\n")
        self.choose_tool("Change Types & Rename")
        self.tick("columns", "a")
        self.choose(self.field("type").input, "Whole number")
        self.click(self.dash.btn_run)
        self.settle()
        self.assertIn("don't fit", self.message)
        self.pick("on_error", "Leave the cell empty")
        rows = self.run_tool()
        self.assertEqual((rows["a"][0], pd.isna(rows["a"][1])), (1, True))

    def test_validation(self):
        self.open_rows("a,b\n1,x\n3,\n3,x\n")
        self.choose_tool("Data Validation")
        rows = self.run_tool()
        self.assertEqual(list(rows["Column"]), ["a", "b"])
        self.assertEqual(list(rows["Empty"]), [0, 1])
        self.assertEqual((rows["Smallest"][0], rows["Largest"][0]), ("1", "3"))
        self.pick("mode", "Check my rules, and list the cells that break them")
        self.field("low").input.setText("2")
        rows = self.run_tool()
        self.assertEqual(rows["Problem"][0], "Smaller than 2")

    def test_find_and_replace(self):
        self.open_rows("a,b\nParis,1\nparis nord,2\n")
        self.choose_tool("Find & Replace")
        self.click(self.dash.btn_run)  # nothing is filled in yet
        self.assertEqual(self.message, "Fill in the required fields first.")
        self.field("find").input.setText("paris")
        self.field("replace").input.setText("Rome")
        self.assertEqual(list(self.run_tool()["a"]), ["Rome", "Rome nord"])
        self.click(self.field("match_case").input)
        self.assertEqual(list(self.run_tool()["a"]), ["Paris", "Rome nord"])
        self.click(self.field("match_case").input)
        self.pick("mode", "The whole cell")
        self.assertEqual(list(self.run_tool()["a"]), ["Rome", "paris nord"])
        self.pick("mode", "A regular expression")
        self.field("find").input.setText(r"^(\w)\w+")
        self.field("replace").input.setText(r"\1.")
        self.assertEqual(list(self.run_tool()["a"]), ["P.", "p. nord"])

    def test_group_and_pivot(self):
        self.open_rows("city,year,price\nA,1,10\nA,2,5\nB,1,7\n")
        self.choose_tool("Group & Pivot")
        self.tick("groups", "city")
        rows = self.run_tool()
        self.assertEqual(rows.values.tolist(), [["A", 2], ["B", 1]])
        self.choose(self.field("how").input, "Sum")
        self.tick("values", "price")
        self.assertEqual(self.run_tool().values.tolist(), [["A", 15], ["B", 7]])
        self.click(self.field("pivot").input)
        self.choose(self.field("across").input, "year")
        rows = self.run_tool()
        self.assertEqual(list(rows.columns), ["city", "1", "2"])
        self.assertEqual(rows.iloc[0].tolist(), ["A", 10, 5])

    def test_split_values_at_every_delimiter(self):
        for mark, label in SplitCombine.input_schema[1]["options"][:-2]:
            with self.subTest(label):
                self.open_rows(f'id,tags,note\n1,"x{mark}y {mark} z",a\n2,"p{mark}q",b\n3,,c\n')
                self.choose_tool("Split & Combine")
                self.choose(self.field("delimiter").input, label)
                rows = self.run_tool()
                self.assertEqual(list(rows.columns), ["id", "tags_1", "tags_2", "tags_3", "note"])
                self.assertEqual(rows.iloc[0].tolist(), [1, "x", "y", "z", "a"])
                self.assertEqual(rows.iloc[1, 1:3].tolist(), ["p", "q"])
                self.assertTrue(rows.iloc[1, 3:4].isna().all() and rows.iloc[2, 1:4].isna().all())

    def test_split_only_the_chosen_column_and_keep_it(self):
        self.open_rows("a,b,a_1\nx|y,p|q,old\n")
        self.choose_tool("Split & Combine")
        self.choose(self.field("delimiter").input, "Pipe  |")
        self.tick("columns", "a")
        self.click(self.field("keep").input)
        rows = self.run_tool()
        self.assertEqual(list(rows.columns), ["a", "a_1_2", "a_2", "b", "a_1"])
        self.assertEqual(rows.iloc[0].tolist(), ["x|y", "x", "y", "p|q", "old"])

    def test_split_without_the_delimiter_says_so(self):
        self.open_rows("a,b\nx,1\n")
        self.choose_tool("Split & Combine")
        self.choose(self.field("delimiter").input, "Pipe  |")
        self.click(self.dash.btn_run)
        self.settle()
        self.assertIn('there is no "|" in any text column', self.message)

    def test_combine(self):
        self.open_rows("a,b\n1,2\n")
        self.choose_tool("Split & Combine")
        self.assertFalse(self.field("new_name").isVisible())
        self.pick("mode", "Combine columns into one")
        self.assertTrue(self.field("new_name").isVisible())
        self.choose(self.field("delimiter").input, "Semicolon  ;")
        self.assertEqual(self.run_tool().values.tolist(), [["1;2"]])


class _EveryField:
    b_name = title = "Every Field"
    input_schema = [
        {"id": "text", "type": "text", "label": "Text"},
        {"id": "area", "type": "textarea", "label": "Area"},
        {"id": "int", "type": "int", "label": "Int", "min": 0, "max": 9, "default": 3},
        {"id": "float", "type": "float", "label": "Float", "step": 0.5},
        {"id": "check", "type": "checkbox", "label": "Check", "text_on": "On", "text_off": "Off"},
        {"id": "select", "type": "select", "label": "Select", "options": ["a", "b"]},
        {"id": "radio", "type": "radio", "label": "Radio", "options": ["left", "right"]},
        {"id": "date", "type": "date", "label": "Date", "default": "2026-01-31"},
        {"id": "moment", "type": "datetime", "label": "Moment", "default": "2026-01-31T10:30"},
        {"id": "file", "type": "file", "label": "File", "filter": "CSV (*.csv)"},
        {"id": "folder", "type": "folder", "label": "Folder"},
        {"id": "slider", "type": "slider", "label": "Slider", "min": 0, "max": 10, "step": 5},
        {"id": "many", "type": "multiselect", "label": "Many", "options": ["x", "y"]},
    ]
    seen = {}

    def start_app(self, df=None, db=None):
        type(self).seen = dict(self.inputs)
        return df


class FieldTypesTest(ClickTestCase):
    def test_every_field_type(self):
        """What is filled in reaches the plugin, with the right Python type."""
        self.open_sales()
        self.controller.apps.append(_EveryField())
        self.dash.set_actions([plugin.b_name for plugin in self.controller.apps])
        self.choose_tool("Every Field")
        QTest.keyClicks(self.field("text").input, "hello")
        QTest.keyClicks(self.field("area").input, "long")
        QTest.keyClick(self.field("int").input, Qt.Key.Key_Up)
        QTest.keyClick(self.field("float").input, Qt.Key.Key_Up)
        self.click(self.field("check").input)
        self.assertEqual(self.field("check").input.text(), "On")
        QTest.keyClick(self.field("date").input, Qt.Key.Key_Up)  # the year comes first
        QTest.keyClick(self.field("moment").input, Qt.Key.Key_Up)
        self.choose(self.field("select").input, "b")
        self.click(self.button(self.field("radio"), "right"))
        QTest.keyClick(self.field("slider").input, Qt.Key.Key_Right)
        self.tick("many", "y")
        dialog = "views.form_fields.QFileDialog."
        with mock.patch(dialog + "getOpenFileName", return_value=self.file_dialog(self.csv)):
            self.click(self.button(self.field("file"), "Browse"))
        with mock.patch(dialog + "getExistingDirectory", return_value=str(self.folder)):
            self.click(self.button(self.field("folder"), "Browse"))
        self.run_tool()
        self.assertEqual(
            _EveryField.seen,
            {
                "text": "hello",
                "area": "long",
                "int": 4,
                "float": 0.5,
                "check": True,
                "select": "b",
                "radio": "right",
                "date": date(2027, 1, 31),
                "moment": datetime(2027, 1, 31, 10, 30),
                "file": str(self.csv),
                "folder": str(self.folder),
                "slider": 5,
                "many": ["y"],
            },
        )

    def test_select_all_in_a_list(self):
        self.open_sales()
        self.choose_tool("Data Validation")
        columns = self.field("columns")
        self.click(columns.input.btn_all)
        self.assertEqual(columns.value(), ["id", "city", "price"])
        self.click(columns.input.btn_none)
        self.assertEqual(columns.value(), [])
