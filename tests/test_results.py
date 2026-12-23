"""The log and the result table of the SQL editor and the tools, and the SQL tabs."""

from dataclasses import replace
from unittest import mock

from PyQt6.QtCore import QPoint
from PyQt6.QtWidgets import QFileDialog, QMenu

from tests.helpers import AppTestCase
from views.confirm_dialog import ConfirmDialog


class ResultsTestCase(AppTestCase):
    def setUp(self):
        super().setUp()
        self.csv = self.folder / "sales.csv"
        self.csv.write_text("city,price\nRome,5\nOslo,7\nRome,5\n")
        self.open(self.csv)
        self.dash = self.window.dashboard_page
        self.editor = self.dash.sql_editor
        self.controller.open_sql_editor()

    def run_sql(self, sql: str):
        self.controller.run_sql_query(sql)
        self.wait()

    def wait(self):
        self.wait_until(lambda: not self.window.log_bar.spinner.isVisible())

    def tabs(self, split) -> list[str]:
        """The tabs that can be opened. Both are always in sight, next to each other."""
        bar = split.tabs
        self.assertFalse(bar.usesScrollButtons())
        self.assertGreaterEqual(bar.width(), bar.sizeHint().width())
        for index in range(2):
            self.assertTrue(bar.isTabVisible(index))
            self.assertTrue(bar.rect().contains(bar.tabRect(index)))
        return [bar.tabText(i) for i in range(2) if bar.isTabEnabled(i)]

    def last_line(self, split) -> list[str]:
        log = split.log_view.log
        return [log.data(log.index(0, column)) for column in range(5)]

    def choose(self, view, action: str):
        def pick(menu, *_):
            next(a for a in menu.actions() if a.text() == action).trigger()

        with mock.patch.object(QMenu, "exec", pick):
            view._show_cell_menu(QPoint(5, 5))


class LogTest(ResultsTestCase):
    def test_a_query_with_rows_shows_both_tabs(self):
        self.run_sql("SELECT * FROM sales")
        split = self.dash.sql_page
        self.assertEqual(self.tabs(split), ["Log", "Result"])
        self.assertIs(split.pages.currentWidget(), split.table_view)
        _, status, duration, rows, message = self.last_line(split)
        self.assertEqual((status, rows), ("Success", "3 checked"))
        self.assertRegex(duration, r"\d+ ms|\d+\.\d\d s")
        self.assertIn("3 rows returned", message)
        log = split.log_view.log
        self.assertEqual(
            [log.headerData(i, split.log_view.horizontalHeader().orientation()) for i in range(5)],
            ["Execution Time", "Status", "Time Duration", "Rows Checked/Affected", "Message"],
        )

    def test_statements_without_rows_show_only_the_log(self):
        self.run_sql("SELECT * FROM sales")
        for sql, rows in (
            ("UPDATE sales SET price = 1 WHERE city = 'Rome'", "2 affected"),
            ("INSERT INTO sales VALUES ('Bern', 1); INSERT INTO sales VALUES ('Lima', 1)", "2 affected"),
            ("CREATE TABLE empty_one (a INT)", "—"),
            ("DROP TABLE empty_one", "—"),
            ("SET threads = 2", "—"),
        ):
            with self.subTest(sql):
                self.run_sql(sql)
                self.assertEqual(self.tabs(self.dash.sql_page), ["Log"])
                self.assertTrue(self.dash.sql_page.is_open)
                self.assertEqual(self.last_line(self.dash.sql_page)[3], rows)

    def test_changes_with_returning_and_queries_without_rows_keep_the_table(self):
        self.run_sql("DELETE FROM sales WHERE city = 'Oslo' RETURNING price")
        self.assertEqual(self.tabs(self.dash.sql_page), ["Log", "Result"])
        self.run_sql("SELECT * FROM sales WHERE price > 100")
        self.assertEqual(self.tabs(self.dash.sql_page), ["Log", "Result"])

    def test_the_result_tab_appears_without_hiding_the_log(self):
        """The row of tabs used to keep the width it had with only the log in it."""
        self.run_sql("CREATE TABLE a (b INT)")
        self.assertEqual(self.tabs(self.dash.sql_page), ["Log"])
        self.run_sql("SELECT * FROM sales")
        self.assertEqual(self.tabs(self.dash.sql_page), ["Log", "Result"])
        self.assertIs(type(self.dash.sql_page), type(self.dash.tool_page))

    def test_errors_go_to_the_log(self):
        self.run_sql("SELECT nope FROM sales")
        self.assertEqual(self.tabs(self.dash.sql_page), ["Log"])
        line = self.last_line(self.dash.sql_page)
        self.assertEqual(line[1], "Failed")
        self.assertIn("nope", line[4])

    def test_each_database_has_its_own_log(self):
        self.run_sql("SELECT 1")
        first = self.window.databases.items()[0][0]
        self.controller.open_temp_database()
        self.assertFalse(self.dash.sql_page.is_open)
        self.run_sql("CREATE TABLE a (b INT)")
        self.assertEqual(self.dash.sql_page.log_view.log.rowCount(), 1)
        self.controller.select_database(first)
        self.assertIn("SELECT 1", self.last_line(self.dash.sql_page)[4])
        self.assertEqual(self.tabs(self.dash.sql_page), ["Log", "Result"])

    def test_tools_have_a_log_too(self):
        self.controller.on_action_selected("Data Validation")
        self.controller.run_current_view()
        self.wait()
        split = self.dash.tool_page
        self.assertEqual(self.tabs(split), ["Log", "Result"])
        self.assertEqual(self.last_line(split)[1:4:2], ["Success", "3 checked"])
        with mock.patch.object(type(self.controller._plugin), "start_app", side_effect=KeyError("x")):
            self.controller.run_current_view()
            self.wait()
        self.assertEqual(self.tabs(split), ["Log"])
        self.assertEqual(self.last_line(split)[1], "Failed")


class ResultMenuTest(ResultsTestCase):
    def test_reload_runs_the_query_again(self):
        view = self.dash.sql_page.table_view
        self.run_sql("SELECT * FROM sales")
        self.editor.set_sql("SELECT 'something else'")
        self.controller.work_space.db.execute("INSERT INTO sales VALUES ('Bern', 9)")
        self.choose(view, "Reload")
        self.wait()
        self.assertEqual(view.model.page.total_rows, 4)

    def test_reload_shows_the_animation_however_quick_it_is(self):
        """The one that importing and running show, also if the bar is hidden otherwise."""
        self.controller.on_action_selected("Data Validation")
        self.controller.run_current_view()
        self.wait()
        self.run_sql("SELECT * FROM sales")
        settings = replace(self.window.memory.settings, show_log_bar=False)
        self.controller.change_settings(settings)
        bar = self.window.log_bar
        for split in (self.dash.sql_page, self.dash.tool_page):
            self.assertFalse(bar.isVisible())
            self.choose(split.table_view, "Reload")
            self.assertTrue(bar.spinner.isVisible())
            self.wait_until(lambda: not self.controller._is_busy)
            self.assertTrue(bar.spinner.isVisible())
            self.wait()
            self.wait_until(lambda: not bar.isVisible())

    def test_reload_asks_before_changing_tables_again(self):
        sql = "INSERT INTO sales VALUES ('Bern', 9); SELECT * FROM sales"
        self.run_sql(sql)
        view = self.dash.sql_page.table_view
        for answer, rows in ((False, 4), (True, 5)):
            with mock.patch.object(ConfirmDialog, "exec", return_value=answer) as asked:
                self.choose(view, "Reload")
                self.wait()
            asked.assert_called_once()
            self.assertEqual(view.model.page.total_rows, rows)

    def test_reload_of_a_tool(self):
        self.controller.on_action_selected("Clean & Remove Duplicates")
        self.controller.run_current_view()
        self.wait()
        view = self.dash.tool_page.table_view
        rows = view.model.page.total_rows
        self.controller.work_space.db.execute("INSERT INTO sales VALUES ('Bern', 9)")
        self.choose(view, "Reload")
        self.wait()
        self.assertEqual(view.model.page.total_rows, rows + 1)

    def test_export_and_print_are_those_of_the_title_bar(self):
        self.run_sql("SELECT * FROM sales")
        view = self.dash.sql_page.table_view
        with mock.patch("controllers.app_controller.ExportDialog") as dialog:
            dialog.return_value.exec.return_value = False
            self.choose(view, "Export...")
            self.assertIn("SQL result (3 rows)", dialog.call_args.kwargs["table_label"])
        with mock.patch("controllers.app_controller.PrintDialog") as dialog:
            dialog.return_value.exec.return_value = False
            self.choose(view, "Print...")
            self.assertEqual(dialog.call_args.args[1], "SQL result")


class SqlTabsTest(ResultsTestCase):
    def titles(self) -> list[str]:
        return [self.editor.bar.tabText(i) for i in range(self.editor.bar.count())]

    def test_tabs_keep_their_own_text_and_undo(self):
        first = self.editor.text()
        self.editor.btn_new.click()
        self.assertEqual((self.titles(), self.editor.text()), (["Query 1", "Query 2"], ""))
        self.editor.set_sql("SELECT 2")
        self.controller.undo()
        self.assertEqual(self.editor.text(), "")
        self.editor.bar.setCurrentIndex(0)
        self.assertEqual(self.editor.text(), first)

    def test_run_uses_the_open_tab(self):
        self.editor.add_script()
        self.editor.set_sql("SELECT 42 AS answer")
        self.controller.run_current_view()
        self.wait()
        self.assertEqual(self.dash.sql_page.table_view.model.page.rows.iat[0, 0], 42)

    def test_closing_asks_only_if_something_would_be_lost(self):
        self.editor.add_script()
        with mock.patch.object(ConfirmDialog, "exec", return_value=False) as asked:
            self.editor.close_script(1)
            asked.assert_not_called()
            self.editor.close_script(0)
            asked.assert_called_once()
        self.assertEqual(self.titles(), ["Query 1"])
        with mock.patch.object(ConfirmDialog, "exec", return_value=True):
            self.editor.close_script(0)
        self.assertEqual((self.titles(), self.editor.text()), (["Query 1"], ""))

    def test_closing_a_tab_before_the_open_one_keeps_it_open(self):
        for number in (2, 3):
            self.editor.add_script()
            self.editor.set_sql(f"SELECT {number}")
        with mock.patch.object(ConfirmDialog, "exec", return_value=True):
            self.editor.close_script(0)
            self.assertEqual((self.titles(), self.editor.text()), (["Query 2", "Query 3"], "SELECT 3"))
            self.editor.close_script(1)
            self.assertEqual(self.editor.text(), "SELECT 2")

    def test_databases_keep_their_tabs(self):
        self.editor.add_script()
        self.editor.set_sql("SELECT 'second'")
        first = self.window.databases.items()[0][0]
        self.controller.open_temp_database()
        self.assertEqual((self.titles(), self.editor.text()), (["Query 1"], ""))
        self.controller.select_database(first)
        self.assertEqual((self.titles(), self.editor.text()), (["Query 1", "Query 2"], "SELECT 'second'"))

    def test_loading_and_saving_a_script(self):
        path = self.folder / "report.sql"
        path.write_bytes("\ufeffSELECT 'é'\r\nAS a".encode("utf-8"))
        with mock.patch.object(QFileDialog, "getOpenFileName", return_value=(str(path), "")):
            self.dash.btn_load_sql.click()
        self.assertEqual((self.titles(), self.editor.text()), (["Query 1", "report.sql"], "SELECT 'é'\nAS a"))
        self.editor.set_sql("SELECT 2")
        self.assertEqual(self.titles()[1], "report.sql •")
        with mock.patch.object(QFileDialog, "getSaveFileName", return_value=(str(path), "")) as ask:
            self.controller.save_sql_file()
        self.assertEqual(ask.call_args.args[2], str(path))
        self.assertEqual((self.titles()[1], path.read_text().strip()), ("report.sql", "SELECT 2"))

    def test_an_empty_tab_is_used_for_a_loaded_script(self):
        path = self.folder / "report.sql"
        path.write_text("SELECT 1")
        self.editor.set_sql("")
        with mock.patch.object(QFileDialog, "getOpenFileName", return_value=(str(path), "")):
            self.controller.load_sql_file()
        self.assertEqual(self.titles(), ["report.sql"])
