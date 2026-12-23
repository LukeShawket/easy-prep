"""Tools that run on a large table get a process of their own, so the window keeps responding."""

import os
import sys
import tempfile
import time
from pathlib import Path
from unittest import mock

import duckdb
from PyQt6.QtCore import QTimer

from services import plugin_loader
from services.plugin_installer import PluginInstaller
from services.plugin_process import PluginProcess
from services.plugin_runner import PluginRunner
from tests.clicks import ClickTestCase

PLUGIN = """
import os, time
import pandas as pd

class Tool:
    b_name = title = "Big Tool"
    input_schema = [{{"id": "n", "type": "int", "label": "N", "default": 7}}]

    def start_app(self, df=None, db=None):
        {body}
"""
HOLD_THE_LOCK = "sum(range(60_000_000))"  # one C call, during which no other thread can run


class IsolatedToolsTest(ClickTestCase):
    ROWS = 60_000

    def setUp(self):
        super().setUp()
        self.apps = self.folder / "big_apps"
        self.apps.mkdir()
        self.temp = self.folder / "temp"  # everything temporary, to see what is left behind
        self.temp.mkdir()
        for patch in (
            mock.patch.object(plugin_loader, "APPS_DIR", self.apps),
            mock.patch.object(sys, "path", [str(self.folder), *sys.path]),
            mock.patch.dict(sys.modules),
            mock.patch.object(tempfile, "tempdir", str(self.temp)),
        ):
            patch.start()
            self.addCleanup(patch.stop)
        self.big = self.folder / "big.parquet"
        duckdb.connect().execute(
            "COPY (SELECT range AS id, 'name ' || range AS name, range / 4 AS part "
            f"FROM range({self.ROWS})) TO '{self.big.as_posix()}'"
        )

    def start(self, body: str):
        path = self.apps / "big_tool.py"
        path.write_text(PLUGIN.format(body=body.replace("\n", "\n        ")), encoding="utf-8")
        sys.modules.pop(plugin_loader.module_name(path), None)
        PluginInstaller._forget_compiled(path)
        self.controller.apps = [plugin_loader.load_plugin(path)]
        self.controller._show_actions()
        self.open(self.big)
        self.choose_tool("Big Tool")
        self.click(self.dash.btn_run)

    def run_body(self, body: str):
        self.start(body)
        self.settle()
        return self.dash.tool_page.table_view

    def left_behind(self, prefix: str) -> list[Path]:
        return list(self.temp.glob(f"{prefix}*"))

    @property
    def status(self) -> str:
        return self.controller.tool_result.state.runs[0].status

    def test_the_window_responds_while_a_tool_holds_the_lock(self):
        self.start(f"{HOLD_THE_LOCK}\nreturn df.assign(pid=os.getpid(), n=self.inputs['n'])")
        beats, angles = [time.monotonic()], set()
        spinner = self.window.log_bar.spinner
        timer = QTimer()
        timer.timeout.connect(lambda: (beats.append(time.monotonic()), angles.add(spinner.angle)))
        timer.start(10)
        self.settle()
        timer.stop()
        self.assertLess(max(b - a for a, b in zip(beats, beats[1:])), 0.3)
        self.assertGreater(len(angles), 10)
        page = self.shown(self.dash.tool_page.table_view)
        self.assertEqual(page.total_rows, self.ROWS)
        self.assertNotEqual(page.rows["pid"].iloc[0], os.getpid())
        self.assertEqual(page.rows["n"].iloc[0], 7)
        self.assertEqual(list(page.rows["id"][:3]), [0, 1, 2])
        self.assertEqual(self.left_behind("easy_prep_tool_"), [])
        self.assertEqual(self.controller.tool_result.state.runs[0].status, "Success")

    def test_no_table_goes_through_the_app(self):
        """The rows go from file to file, and only one page of them is read."""
        with mock.patch(
            "models.workspace.WorkSpace.get_table_df", side_effect=AssertionError
        ):
            self.run_body("return df")
        content = self.controller.tool_result.state.content
        self.assertIsNone(content.frame)
        self.assertEqual(content.table.rows, self.ROWS)

    def test_small_tables_and_tools_with_a_database_stay_in_the_app(self):
        with mock.patch.object(PluginProcess, "run", side_effect=AssertionError):
            view = self.run_body("return db.sql('SELECT count(*) AS n FROM big').df()")
            self.assertEqual(self.shown(view).rows["n"].iloc[0], self.ROWS)
            with mock.patch.object(PluginRunner, "ISOLATED_ROWS", self.ROWS + 1):
                view = self.run_body("return df.assign(pid=os.getpid())")
        self.assertEqual(self.shown(view).rows["pid"].iloc[0], os.getpid())

    def test_the_result_can_be_used_like_any_other(self):
        view = self.run_body("return df.head(1000)")
        grid = self.controller.tool_result
        grid.filter_rows("id >= 990")
        self.assertEqual(self.shown(view).total_rows, 10)
        grid.sort_rows(0)
        grid.sort_rows(0)
        self.assertEqual(self.shown(view).rows["id"].iloc[0], 999)
        grid.edit_cell(999, 1, "changed")
        self.assertEqual(self.shown(view).rows["name"].iloc[0], "changed")
        self.click(self.dash.btn_undo)
        self.assertEqual(self.shown(view).rows["name"].iloc[0], "name 999")
        grid.rename_column(1, "label")
        self.assertIn("label", self.shown(view).rows.columns)
        self.assertEqual(len(grid.read_all_rows()), 10)
        # The user's own database knows nothing of it
        self.assertEqual(self.table_names(), ["big"])
        self.assertEqual(
            self.controller.work_space.db.execute("SHOW DATABASES").fetchall(), [("default_db",)]
        )

    def test_only_the_last_result_is_kept(self):
        self.run_body("return df")
        self.controller.tool_result.reload()
        self.settle()
        self.assertEqual(len(self.left_behind("easy_prep_result_")), 1)
        self.controller.tool_result.reset()
        self.assertEqual(self.left_behind("easy_prep_result_"), [])

    def test_failures_are_reported_and_leave_nothing(self):
        for body, reason in (
            ("raise KeyError('nope')", "nope"),
            ("raise ValueError()", "ValueError"),
            ("raise SystemExit(3)", "tried to exit"),
            ("os._exit(9)", "ended too early (code 9)"),
        ):
            with self.subTest(reason):
                self.run_body(body)
                self.assertIn(reason, self.message)
                self.assertEqual(self.status, "Failed")
                self.assertEqual(self.left_behind("easy_prep_tool_"), [])
                self.assertEqual(self.left_behind("easy_prep_result_"), [])
        self.run_body("raise KeyError('nope')")
        self.assertIn("start_app", self.window.logs.last.details)  # where it went wrong

    def test_cancel_ends_the_process(self):
        marker = self.folder / "done"
        self.start(f"time.sleep(6)\nopen({str(marker)!r}, 'w').close()\nreturn df")
        self.wait_until(self.window.log_bar.btn_cancel.isVisible)
        start = time.monotonic()
        self.click(self.window.log_bar.btn_cancel)
        self.settle()
        self.assertLess(time.monotonic() - start, 3)
        self.assertEqual(self.status, "Cancelled")
        self.assertEqual(self.left_behind("easy_prep_tool_"), [])
        time.sleep(4)
        self.assertFalse(marker.exists())

    def test_closing_the_app_ends_the_process(self):
        self.start("time.sleep(30)\nreturn df")
        self.wait_until(lambda: self.left_behind("easy_prep_tool_"))
        start = time.monotonic()
        self.window.close()
        self.assertLess(time.monotonic() - start, 5)
        self.assertEqual(list(self.temp.iterdir()), [])

    def test_results_without_rows_columns_or_table(self):
        view = self.run_body("return df.head(0)")
        self.assertEqual((self.shown(view).total_rows, len(self.shown(view).rows.columns)), (0, 3))
        self.run_body("return pd.DataFrame()")
        self.assertEqual(self.status, "Success")
        self.run_body("return 5")
        self.assertIn("returned no table", self.message)

    def test_columns_that_parquet_does_not_know(self):
        view = self.run_body(
            "return pd.DataFrame({'mix': [1, 'a', None], 'none': [None] * 3, 5: [1, 2, 3],\n"
            "    'period': pd.period_range('2026-01', periods=3, freq='M'),\n"
            "    'gap': pd.to_timedelta([1, 2, 3], unit='D'),\n"
            "    'kind': pd.Categorical(['x', 'y', 'x'])}, index=[7, 8, 9])"
        )
        rows = self.shown(view).rows
        self.assertEqual(list(rows.columns), ["mix", "none", "5", "period", "gap", "kind"])
        self.assertEqual(list(rows["mix"][:2]), ["1", "a"])
        self.assertTrue(rows["mix"].isna().iloc[2] and rows["none"].isna().all())
        self.assertEqual(rows["period"].iloc[0], "2026-01")
        self.assertIn("1 day", rows["gap"].iloc[0])

    def test_a_tool_sees_the_same_table_either_way(self):
        duckdb.connect().execute(
            f"""COPY (SELECT range AS big, range::DECIMAL(9,2) AS dec, DATE '2026-01-01' AS day,
            TIMESTAMP '2026-01-01 10:00' AS moment, TIMESTAMPTZ '2026-01-01 10:00+00' AS zoned,
            TIME '10:00' AS clock, range % 2 = 0 AS flag, [range, 1] AS list,
            {{'a': range}} AS struct, uuid() AS id, NULL::INTEGER AS empty,
            CASE WHEN range % 2 = 0 THEN range::INTEGER END AS gaps, 'x' AS text,
            CASE WHEN range > 5 THEN true END AS maybe
            FROM range({self.ROWS})) TO '{self.big.as_posix()}'"""
        )
        body = (
            "return pd.DataFrame({'c': df.columns, 't': df.dtypes.astype(str).values,"
            " 'v': [repr(df[c].iloc[6]) for c in df]})"
        )
        isolated = self.shown(self.run_body(body)).rows.values.tolist()
        with mock.patch.object(PluginRunner, "ISOLATED_ROWS", self.ROWS + 1):
            within = self.shown(self.run_body(body)).rows.values.tolist()
        self.assertEqual(isolated, within)

    def test_a_table_that_parquet_can_not_hold_still_works(self):
        with mock.patch(
            "models.workspace.WorkSpace.write_parquet", side_effect=duckdb.NotImplementedException
        ):
            view = self.run_body("return df.head(2)")
        self.assertEqual(self.shown(view).total_rows, 2)

    def test_the_built_in_tools_can_run_in_a_process(self):
        for plugin in self.controller.apps:
            with self.subTest(plugin.b_name):
                self.assertTrue(PluginRunner.needs_process(plugin, {}, 50_000))
                self.assertFalse(PluginRunner.needs_process(plugin, {}, 49_999))
