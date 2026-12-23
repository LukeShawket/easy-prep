"""Recording how the app is used, and the report on the Home page."""

import json
from datetime import date, timedelta
from unittest import mock

from PyQt6.QtCore import QPointF

from controllers import usage_controller
from models.usage import DONE, EXPORT, FAILED, IMPORT, SQL, TOOL, UsageLog
from services.when import duration_text
from tests.helpers import AppTestCase
from views.charts import BarList
from views.export_dialog import TableExportDialog
from views.theme import theme_manager


class UsageReportTest(AppTestCase):
    def setUp(self):
        super().setUp()
        self.csv = self.folder / "sales.csv"
        self.csv.write_text("city,price\nRome,5\nOslo,7\n")
        self.usage = self.controller.usage
        self.report = self.window.home_page.usage_report

    def wait(self):
        self.wait_until(lambda: not self.window.log_bar.spinner.isVisible())

    def run_sql(self, sql: str):
        self.controller.run_sql_query(sql)
        self.wait()

    def test_an_unused_app_shows_the_hint(self):
        self.assertTrue(self.report.placeholder.isVisible())
        self.assertFalse(self.report.report.isVisible())

    def test_everything_that_runs_is_counted(self):
        empty = self.folder / "empty.xlsx"
        empty.write_text("not a workbook")
        with mock.patch("views.message_dialog.MessageDialog.show_message"):
            self.controller.open_files([str(self.csv), str(empty)])
            self.wait()
        self.run_sql("SELECT * FROM sales")
        self.run_sql("SELECT nope FROM sales")
        self.controller.on_action_selected("Data Validation")
        self.controller.run_current_view()
        self.wait()

        def fill_in(dialog):
            dialog.format_combo.setCurrentIndex(dialog.format_combo.findData("parquet"))
            dialog.dest_input.setText(str(self.folder))
            dialog.btn_export.click()
            return True

        with mock.patch.object(TableExportDialog, "exec", fill_in):
            self.controller.export_table(self.controller.work_space.relation("sales"))
            self.wait()

        summary = self.usage.summary()
        self.assertEqual(summary.done, {IMPORT: 1, SQL: 1, TOOL: 1, EXPORT: 1})
        self.assertEqual(summary.failed.get(SQL), 1)
        self.assertEqual(summary.top_table, "sales")
        self.assertEqual(summary.runs_per_day[-1][0], date.today())
        self.assertGreaterEqual(summary.runs_per_day[-1][1], 5)

        self.controller.go_home()
        self.assertTrue(self.report.report.isVisible())
        self.assertEqual(self.report.tiles[SQL].value.text(), "1")
        self.assertEqual(self.report.tiles[SQL].failed.text(), "1 failed")

    def test_time_goes_to_the_open_part_of_the_app(self):
        clock = [1000.0]
        time = self.controller.usage_time
        with (
            mock.patch.object(usage_controller, "monotonic", lambda: clock[0]),
            mock.patch.object(type(time), "_app_is_in_front", staticmethod(lambda: self.in_front)),
        ):
            self.in_front = True
            time.note_area()
            self.usage._new.clear()
            self.open(self.csv)
            for seconds, move in (
                (30, self.controller.open_sql_editor),
                (50, lambda: self.controller.on_action_selected("Data Validation")),
                (20, lambda: self.controller.on_action_selected("Find & Replace")),
                (10, lambda: setattr(self, "in_front", False) or time.note_area()),
                (70, lambda: setattr(self, "in_front", True) or time.note_area()),
                (9999, self.controller.go_home),  # asleep
            ):
                clock[0] += seconds
                move()
        self.assertEqual(
            dict(self.usage.summary().area_seconds),
            {
                "SQL Editor": 50,
                "Data View": 30,
                "Data Validation": 20,
                "Find & Replace": 10 + time.LONGEST_STEP,
            },
        )

    def test_charts_follow_the_theme_and_have_tips(self):
        self.usage.add_time("SQL Editor", 600)
        self.usage.add_run(SQL, count=3)
        self.controller.go_home()
        for chart in (self.report.area_chart, self.report.day_chart):
            images = []
            for theme in ("dark", "light"):
                theme_manager.apply(theme)
                images.append(chart.grab().toImage())
            self.assertNotEqual(*images)
        bars = self.report.area_chart.grab().toImage()
        x, y = bars.width() // 2, bars.height() * (BarList.ROW - 6 - BarList.BAR // 2) // BarList.ROW
        self.assertEqual(bars.pixelColor(x, y).name(), theme_manager.colors.accent)  # no hole
        chart = self.report.day_chart
        last = chart._mark_at(QPointF(chart.width() - 3, 20))
        self.assertIn("3 runs", chart._mark_tip(last))
        self.assertEqual(chart._mark_at(QPointF(0, 20)), -1)
        self.assertIn("SQL Editor: 10 min", self.report.area_chart.accessibleDescription())

    def test_closing_saves_it_apart_from_the_databases(self):
        self.open(self.csv)
        self.window.close()
        path = self.folder / "home" / ".easyprep" / "usage.json"
        day = json.loads(path.read_text())["days"][date.today().isoformat()]
        self.assertEqual((day[DONE], day["app"]["sessions"]), ({IMPORT: 1}, 1))


class UsageLogTest(AppTestCase):
    def log(self) -> UsageLog:
        return UsageLog(self.folder / "usage.json")

    def test_two_windows_add_up(self):
        first, second = self.log(), self.log()
        first.add_run(SQL)
        second.add_run(SQL, count=2)
        self.assertTrue(first.save() and second.save() and first.save())
        self.assertEqual(self.log().summary().done, {SQL: 3})

    def test_old_days_are_dropped(self):
        old, recent = (str(date.today() - timedelta(days=n)) for n in (200, 40))
        self.log().path.write_text(
            json.dumps({"days": {old: {DONE: {SQL: 5}}, recent: {DONE: {SQL: 7}}}})
        )
        log = self.log()
        log.add_run(SQL)
        self.assertEqual(log.summary().done, {SQL: 1})  # only the last 30 days
        log.save()
        self.assertEqual(set(json.loads(log.path.read_text())["days"]), {recent, str(date.today())})

    def test_a_damaged_file_does_no_harm(self):
        today = str(date.today())
        for text in (
            "{", "[]", '{"days": 3}',
            json.dumps({"days": {"x": {}, today: {DONE: {SQL: "a", TOOL: 2}, FAILED: 4}}}),
        ):  # fmt: skip
            self.log().path.write_text(text)
            log = self.log()
            log.add_run(TOOL)
            self.assertIn(log.summary().done[TOOL], (1, 3))
            self.assertTrue(log.save())

    def test_duration_text(self):
        for seconds, text in ((0, "0 s"), (59, "59 s"), (90, "2 min"), (3599, "1 h 0 min"), (7500, "2 h 5 min")):
            self.assertEqual(duration_text(seconds), text)
