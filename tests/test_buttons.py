"""Every button of the main window, clicked with the mouse."""

from unittest import mock

from PyQt6.QtCore import Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QDialog

from tests.clicks import LEFT, ClickTestCase
from tests.helpers import qt_app
from views.row_button import RowButton

OPEN_FILE = "controllers.app_controller.QFileDialog.getOpenFileName"
OPEN_FILES = "controllers.app_controller.QFileDialog.getOpenFileNames"
OPEN_FOLDER = "controllers.app_controller.QFileDialog.getExistingDirectory"
SAVE_FILE = "controllers.app_controller.QFileDialog.getSaveFileName"


class HomeButtonsTest(ClickTestCase):
    def test_open_file(self):
        with mock.patch(OPEN_FILE, return_value=self.file_dialog(self.csv)):
            self.click(self.window.home_page.btn_open_file)
        self.settle()
        self.assertEqual(self.table_names(), ["sales"])

    def test_open_folder(self):
        with mock.patch(OPEN_FOLDER, return_value=str(self.folder)):
            self.click(self.window.home_page.btn_open_folder)
        self.settle()
        self.assertEqual(self.table_names(), ["sales"])

    def test_a_recent_file_opens_again(self):
        self.window.memory.add_recent_file(str(self.csv))
        self.controller.go_home()
        qt_app.processEvents()
        self.click(self.window.home_page.findChild(RowButton))
        self.settle()
        self.assertEqual(self.table_names(), ["sales"])


class TitleBarButtonsTest(ClickTestCase):
    def test_home_and_back(self):
        self.open_sales()
        self.click(self.bar.btn_home)
        self.assertIs(self.window.stack.currentWidget(), self.window.home_page)
        self.click(self.bar.btn_back)
        self.assertIs(self.window.stack.currentWidget(), self.dash)

    def test_recent(self):
        self.window.memory.add_recent_file(str(self.csv))
        self.click(self.bar.btn_recent)
        self.settle()
        self.assertEqual(self.table_names(), ["sales"])
        self.assertFalse(self.bar.btn_recent.isVisible())

    def test_open_menu_opens_a_file(self):
        with mock.patch(OPEN_FILE, return_value=self.file_dialog(self.csv)):
            self.in_menu(lambda: QTest.mouseClick(self.bar.btn_open, LEFT), "File or Database...")
            self.settle()
        self.assertEqual(self.table_names(), ["sales"])

    def test_open_menu_opens_a_folder(self):
        with mock.patch(OPEN_FOLDER, return_value=str(self.folder)):
            self.in_menu(lambda: QTest.mouseClick(self.bar.btn_open, LEFT), "Folder...")
            self.settle()
        self.assertEqual(self.table_names(), ["sales"])

    def test_open_menu_makes_a_temporary_database(self):
        self.in_menu(lambda: QTest.mouseClick(self.bar.btn_open, LEFT), "New Empty Temp DB")
        self.settle()
        self.assertTrue(self.controller.work_space.is_temp)
        self.assertEqual(self.table_names(), [])

    def test_open_menu_makes_a_saved_database(self):
        def fill_in(dialog):
            QTest.keyClicks(dialog.name_input, "shop")
            self.click(self.button(dialog, "Create"))

        self.controller.DATABASES_DIR = self.folder / "databases"
        self.in_dialog(
            lambda: self.in_menu(
                lambda: QTest.mouseClick(self.bar.btn_open, LEFT), "New Saved DB..."
            ),
            fill_in,
        )
        self.assertTrue((self.folder / "databases" / "shop.duckdb").exists())
        self.assertEqual(self.controller.work_space.db_name, "shop")

    def test_import_menu_adds_files(self):
        self.open_sales()
        more = self.folder / "more.csv"
        more.write_text("a\n1\n", encoding="utf-8")
        with mock.patch(OPEN_FILES, return_value=([str(more)], "")):
            self.in_menu(lambda: QTest.mouseClick(self.bar.btn_import, LEFT), "Files...")
            self.settle()
        self.assertCountEqual(self.table_names(), ["sales", "more"])

    def test_import_menu_adds_a_folder(self):
        self.open_sales()
        folder = self.folder / "extra"
        folder.mkdir()
        (folder / "more.csv").write_text("a\n1\n", encoding="utf-8")
        with mock.patch(OPEN_FOLDER, return_value=str(folder)):
            self.in_menu(lambda: QTest.mouseClick(self.bar.btn_import, LEFT), "Folder...")
            self.settle()
        self.assertCountEqual(self.table_names(), ["sales", "more"])

    def test_export_menu_exports_data(self):
        self.open_sales()

        def export(dialog):
            self.choose(dialog.format_combo, "CSV (Comma Delimited) (.csv)")
            dialog.dest_input.setText(str(self.folder / "out"))
            self.click(self.button(dialog, "Export"))

        (self.folder / "out").mkdir()
        self.in_dialog(
            lambda: self.in_menu(lambda: QTest.mouseClick(self.bar.btn_export, LEFT), "Data..."),
            export,
        )
        self.settle()
        lines = (self.folder / "out" / "sales.csv").read_text().splitlines()
        self.assertEqual((lines[0], len(lines)), ("id,city,price", 251))

    def test_export_menu_exports_the_logs(self):
        target = self.folder / "log.txt"
        self.controller.log.error("Something broke")
        with mock.patch(
            "controllers.log_controller.QFileDialog.getSaveFileName",
            return_value=self.file_dialog(target),
        ):
            self.in_menu(
                lambda: QTest.mouseClick(self.bar.btn_export, LEFT), "Logs and Errors..."
            )
        self.assertIn("Something broke", target.read_text(encoding="utf-8"))

    def test_print(self):
        self.open_sales()
        titles = []
        self.in_dialog(
            lambda: self.click(self.bar.btn_print),
            lambda dialog: titles.append(dialog.document.toPlainText()),
        )
        self.assertIn("sales", titles[0])
        self.assertIn("250 rows", titles[0])

    def test_settings(self):
        opened = []
        self.in_dialog(lambda: self.click(self.bar.btn_settings), opened.append)
        self.assertEqual(type(opened[0]).__name__, "SettingsWindow")

    def test_maximize_and_minimize(self):
        self.click(self.bar.btn_max)
        self.assertTrue(self.window.isMaximized())
        self.click(self.bar.btn_max)
        self.assertFalse(self.window.isMaximized())
        self.click(self.bar.btn_min)
        self.assertTrue(self.window.isMinimized())

    def test_double_click_on_the_bar_maximizes(self):
        spot = self.bar.btn_settings.geometry().topLeft()
        spot.setX(spot.x() - 60)  # the empty part
        QTest.mouseDClick(self.bar, LEFT, pos=spot)
        self.assertTrue(self.window.isMaximized())

    def test_close(self):
        self.open_sales()
        self.click(self.bar.btn_close)
        self.assertFalse(self.window.isVisible())
        self.assertIsNone(self.controller.work_space.db)


class ToolbarButtonsTest(ClickTestCase):
    def setUp(self):
        super().setUp()
        self.open_sales()

    def page(self):
        return self.dash.center_stack.currentWidget()

    def test_the_tabs_switch_the_view(self):
        tabs = self.dash.tabs
        labels = [tabs.tabText(i) for i in range(tabs.count())]
        self.assertEqual(labels, ["Data View", "Schema", "SQL Editor", "Actions"])
        self.assertGreaterEqual(tabs.width(), tabs.sizeHint().width())
        self.open_tab("SQL Editor")
        self.assertIn('"sales"', self.dash.sql_editor.get_sql())
        self.open_tab("Schema")
        self.assertIs(self.page(), self.dash.schema_page)
        schema = self.shown(self.dash.schema_page.table_view).rows
        self.assertEqual(list(schema["Column"]), ["id", "city", "price"])
        self.open_tab("Actions")
        self.assertIs(self.page(), self.dash.tool_page)
        self.click(self.button(self.dash.process_view, "Open Data Validation"))
        self.assertEqual(self.dash.process_view.title.text(), "Data Validation")
        self.open_tab("Data View")
        self.assertIs(self.page(), self.dash.table_view)

    def test_every_view_keeps_what_is_in_it(self):
        self.controller.data.filter_rows("city = 'Paris'")
        self.run_sql("SELECT 42 AS answer")
        self.choose_tool("Find & Replace")
        self.field("find").input.setText("Rome")
        self.open_tab("Schema")
        self.controller.schema.filter_rows("\"Column\" = 'city'")
        for label in ("Data View", "SQL Editor", "Actions", "Schema") * 2:
            self.open_tab(label)
        self.assertEqual(self.shown(self.dash.schema_page.table_view).total_rows, 1)
        self.assertEqual(self.shown().total_rows, 83)
        self.assertEqual(self.dash.sql_editor.get_sql(), "SELECT 42 AS answer")
        self.assertEqual(self.shown(self.dash.sql_page.table_view).rows.iloc[0, 0], 42)
        self.assertEqual(self.field("find").value(), "Rome")

    def test_schema_and_tool_follow_the_open_table(self):
        self.controller.work_space.db.execute("CREATE TABLE other AS SELECT 1 AS id, 2 AS size")
        self.controller.refresh_catalog()
        self.open_tab("Schema")
        self.choose_tool("Clean & Remove Duplicates")
        process = self.dash.process_view
        columns = next(f for f in process._fields if f.options == "columns" and f.type == "multiselect")
        self.tick(columns.id, "id", "city")
        self.tree_menu("other", "Open Data")
        self.open_tab("Actions")
        self.assertEqual(process.target.text(), "Table: other")
        self.assertEqual(self.field(columns.id).value(), ["id"])  # there is no city here
        self.open_tab("Schema")
        shown = self.shown(self.dash.schema_page.table_view)
        self.assertEqual(list(shown.rows["Column"]), ["id", "size"])
        self.tree_menu("sales", "Table Schema")  # asked for by name, so it stays
        self.open_tab("Data View")
        self.open_tab("Schema")
        self.assertEqual(self.dash.schema_page.title.full_text(), "Schema: sales")

    def test_another_database_opens_in_the_same_view(self):
        first = self.window.databases.items()[0][0]
        self.controller.open_temp_database()
        for label in ("Schema", "SQL Editor", "Actions"):
            self.open_tab(label)
            page = self.page()
            self.controller.select_database(first)
            self.assertIs(self.page(), page)
            self.controller.select_database(first + 1)

    def test_run_sql(self):
        self.run_sql('SELECT city, sum(price) AS total FROM "sales" GROUP BY city ORDER BY city')
        rows = self.shown(self.dash.sql_page.table_view).rows
        self.assertEqual(list(rows["city"]), ["Oslo", "Paris", "Rome"])
        self.assertEqual(sum(rows["total"]), 2 * sum(range(1, 251)))

    def test_run_uses_only_the_selected_sql(self):
        self.open_sql("SELECT 1 AS a;\nSELECT 2 AS b")
        editor = self.dash.sql_editor.editor
        cursor = editor.textCursor()
        cursor.setPosition(0)
        cursor.setPosition(13, cursor.MoveMode.KeepAnchor)
        editor.setTextCursor(cursor)
        self.click(self.dash.btn_run)
        self.settle()
        rows = self.shown(self.dash.sql_page.table_view).rows
        self.assertEqual(list(rows.columns), ["a"])

    def test_format(self):
        self.open_sql("select 1 as a")
        self.click(self.dash.btn_format_sql)
        self.assertEqual(self.dash.sql_editor.get_sql(), "SELECT 1 AS a")

    def test_load_and_save_sql(self):
        script, saved = self.folder / "query.sql", self.folder / "saved.sql"
        script.write_text("SELECT 42", encoding="utf-8")
        self.open_sql("")
        with mock.patch(OPEN_FILE, return_value=self.file_dialog(script)):
            self.click(self.dash.btn_load_sql)
        self.assertEqual(self.dash.sql_editor.get_sql(), "SELECT 42")
        with mock.patch(SAVE_FILE, return_value=self.file_dialog(saved)):
            self.click(self.dash.btn_save_sql)
        self.assertEqual(saved.read_text(encoding="utf-8").strip(), "SELECT 42")

    def test_clear_resets_a_tool(self):
        self.choose_tool("Find & Replace")
        self.field("find").input.setText("Paris")
        self.click(self.dash.btn_clear)
        self.assertEqual(self.field("find").value(), "")

    def test_undo_and_redo(self):
        self.controller.data.edit_cell(self.shown().row_ids[0], 1, "Lima")
        self.assertEqual(self.shown().rows.iloc[0, 1], "Lima")
        self.click(self.dash.btn_undo)
        self.settle()
        self.assertEqual(self.shown().rows.iloc[0, 1], "Rome")
        self.click(self.dash.btn_redo)
        self.settle()
        self.assertEqual(self.shown().rows.iloc[0, 1], "Lima")

    def test_save_makes_a_copy(self):
        self.in_dialog(
            lambda: self.click(self.dash.btn_save),
            lambda dialog: self.click(self.button(dialog, "Save Sheet")),
        )
        self.settle()
        self.assertCountEqual(self.table_names(), ["sales", "sales_copy"])


class TableButtonsTest(ClickTestCase):
    def setUp(self):
        super().setUp()
        self.open_sales()
        self.view = self.dash.table_view

    def test_filter_and_clear(self):
        self.view.filter_input.setText("city = 'Paris'")
        self.click(self.button(self.view, "Filter"))
        self.assertEqual(self.shown().total_rows, 83)
        self.click(self.button(self.view, "Clear the filter and show every row"))
        self.assertEqual(self.shown().total_rows, 250)

    def test_a_wrong_filter_is_explained(self):
        self.view.filter_input.setText("nothing = 1")
        self.click(self.button(self.view, "Filter"))
        self.assertTrue(self.view.filter_error.isVisible())
        self.assertEqual(self.shown().total_rows, 250)

    def test_next_and_previous_page(self):
        self.click(self.view.btn_next)
        self.assertEqual(self.shown().rows.iloc[0, 0], 101)
        self.click(self.view.btn_next)
        self.assertEqual(len(self.shown().rows), 50)
        self.assertFalse(self.view.btn_next.isEnabled())
        self.click(self.view.btn_previous)
        self.assertEqual(self.shown().page, 1)

    def test_header_click_sorts_up_down_and_not(self):
        header = self.view.table.horizontalHeader()
        firsts = []
        for _ in range(3):
            QTest.mouseClick(header.viewport(), LEFT, pos=self.header_spot(header, 2))
            QTest.qWait(QApplication.doubleClickInterval() + 20)
            firsts.append(self.shown().rows.iloc[0, 2])
        self.assertEqual(firsts, [2, 500, 2])
        self.assertIsNone(self.controller.data.state.content.order_by)

    def test_header_double_click_renames(self):
        header = self.view.table.horizontalHeader()

        def rename(dialog):
            dialog.name_input.setText("town")
            self.click(self.button(dialog, "Rename"))

        self.in_dialog(
            lambda: QTest.mouseDClick(
                header.viewport(), LEFT, pos=self.header_spot(header, 1)
            ),
            rename,
        )
        self.settle()
        self.assertEqual(list(self.shown().rows.columns), ["id", "town", "price"])

    def test_typing_in_a_cell_changes_the_table(self):
        table = self.view.table
        index = table.model().index(0, 1)
        table.setCurrentIndex(index)
        table.edit(index)
        editor = table.indexWidget(index) or table.viewport().focusWidget()
        editor.selectAll()
        QTest.keyClicks(editor, "Lima")
        QTest.keyClick(editor, Qt.Key.Key_Return)
        self.settle()
        db = self.controller.work_space.db
        self.assertEqual(db.execute('SELECT city FROM "sales" WHERE id = 1').fetchone(), ("Lima",))
        self.assertIn("1,Rome,2", self.csv.read_text())  # the file stays as it was


class DatabasePanelButtonsTest(ClickTestCase):
    def setUp(self):
        super().setUp()
        self.open_sales()
        self.panel = self.dash.db_panel

    def test_save(self):
        target = self.folder / "kept.duckdb"
        self.controller.DATABASES_DIR = self.folder / "databases"
        with mock.patch(SAVE_FILE, return_value=self.file_dialog(target)):
            self.click(self.panel.btn_save)
            self.settle()
        self.assertTrue(target.exists())
        self.assertFalse(self.controller.work_space.is_temp)
        self.assertFalse(self.panel.btn_save.isVisible())

    def test_refresh(self):
        self.controller.work_space.db.execute("CREATE TABLE behind_its_back (a INTEGER)")
        self.click(self.button(self.panel, "Refresh the database tree"))
        self.tree_item("behind_its_back")

    def test_double_click_opens_a_table(self):
        self.controller.work_space.db.execute("CREATE TABLE other AS SELECT 7 AS seven")
        self.controller.refresh_catalog()
        self.tree_click("other", double=True)
        self.assertEqual(list(self.shown().rows.columns), ["seven"])

    def test_click_switches_the_database(self):
        first = self.controller.work_space
        self.controller.open_temp_database()
        self.assertIsNot(self.controller.work_space, first)
        self.tree_click(first.db_name)
        self.settle()
        self.assertIs(self.controller.work_space, first)


class SqlButtonsTest(ClickTestCase):
    def setUp(self):
        super().setUp()
        self.open_sales()
        self.open_sql("one two one Two")
        self.tabs = self.dash.sql_editor

    def test_new_and_close_tab(self):
        self.click(self.tabs.btn_new)
        self.assertEqual(self.tabs.bar.count(), 2)
        close = self.tabs.bar.tabButton(1, self.tabs.bar.ButtonPosition.RightSide)
        self.click(close)
        self.assertEqual(self.tabs.bar.count(), 1)
        self.assertEqual(self.tabs.get_sql(), "one two one Two")

    def test_closing_a_tab_with_sql_asks_first(self):
        close = self.tabs.bar.tabButton(0, self.tabs.bar.ButtonPosition.RightSide)
        self.in_dialog(
            lambda: self.click(close), lambda dialog: self.click(self.button(dialog, "Cancel"))
        )
        self.assertEqual(self.tabs.get_sql(), "one two one Two")
        self.in_dialog(
            lambda: self.click(close), lambda dialog: self.click(self.button(dialog, "Close Tab"))
        )
        self.assertEqual(self.tabs.get_sql(), "")

    def find_bar(self, text: str):
        bar = self.tabs.page.find_bar
        self.press(self.tabs.editor, "Ctrl+F")
        self.assertTrue(bar.isVisible())
        bar.find_input.setText(text)
        return bar

    def test_find_next_previous_and_close(self):
        bar = self.find_bar("one")
        first = bar.count_label.text()
        self.click(self.button(bar, "Next match (Enter)"))
        second = bar.count_label.text()
        self.click(self.button(bar, "Previous match (Shift+Enter)"))
        self.assertEqual({first, second}, {"1 of 2", "2 of 2"})
        self.assertEqual(bar.count_label.text(), first)
        self.click(self.button(bar, "Close (Esc)"))
        self.assertFalse(bar.isVisible())

    def test_match_case(self):
        bar = self.find_bar("two")
        self.assertIn("2", bar.count_label.text())
        self.click(bar.match_case)
        self.assertEqual(bar.count_label.text(), "1 of 1")

    def test_replace_and_replace_all(self):
        self.tabs.set_sql("a one b one c one")
        bar = self.find_bar("one")
        bar.replace_input.setText("X")
        self.click(self.button(bar, "Replace"))
        self.assertEqual(self.tabs.get_sql().count("X"), 1)
        self.click(self.button(bar, "Replace All"))
        self.assertEqual(self.tabs.get_sql(), "a X b X c X")

    def test_collapse_and_expand_the_results(self):
        self.run_sql("SELECT 1 AS a")
        page = self.dash.sql_page
        self.click(page.btn_toggle)
        self.wait_until(lambda: not page.pages.isVisible())
        self.assertFalse(page.is_open)
        self.click(page.btn_toggle)
        self.wait_until(page.pages.isVisible)
        self.assertTrue(page.is_open)

    def test_result_tabs(self):
        self.run_sql("SELECT 1 AS a")
        page = self.dash.sql_page
        QTest.mouseClick(page.tabs, LEFT, pos=page.tabs.tabRect(page.LOG_TAB).center())
        self.assertIs(page.pages.currentWidget(), page.log_view)
        QTest.mouseClick(page.tabs, LEFT, pos=page.tabs.tabRect(page.TABLE_TAB).center())
        self.assertIs(page.pages.currentWidget(), page.table_view)


class MessageBarButtonsTest(ClickTestCase):
    def test_copy_an_error(self):
        self.controller.log.error("Something broke")
        self.click(self.window.log_bar.btn_copy)
        self.assertIn("Something broke", QApplication.clipboard().text())
        self.assertEqual(self.window.log_bar.btn_copy.toolTip(), "Copied")

    def test_cancel_a_query(self):
        self.open_sales()
        self.open_sql("SELECT count(*) FROM range(10000000) a, range(10000000) b")
        self.click(self.dash.btn_run)
        self.wait_until(self.window.log_bar.btn_cancel.isVisible)
        self.click(self.window.log_bar.btn_cancel)
        self.settle()
        self.assertEqual(self.message, "Cancelled")
        self.assertTrue(self.window.centralWidget().isEnabled())


class PrintDialogButtonsTest(ClickTestCase):
    def test_every_button(self):
        self.open_sales()
        pdf = self.folder / "printed.pdf"

        def use(dialog):
            self.assertGreater(dialog.preview.pageCount(), 1)
            self.click(self.button(dialog, "Next page"))
            self.assertEqual(dialog.preview.currentPage(), 2)
            self.click(self.button(dialog, "Previous page"))
            self.assertEqual(dialog.preview.currentPage(), 1)
            zoom = dialog.preview.zoomFactor()
            self.click(self.button(dialog, "Zoom in"))
            closer = dialog.preview.zoomFactor()
            self.assertGreater(closer, zoom)
            self.click(self.button(dialog, "Zoom out"))
            self.assertLess(dialog.preview.zoomFactor(), closer)
            self.click(self.button(dialog, "Landscape"))
            self.assertEqual(dialog.printer.pageLayout().orientation().name, "Landscape")
            self.click(self.button(dialog, "Portrait"))
            self.assertEqual(dialog.printer.pageLayout().orientation().name, "Portrait")
            dialog.printer.setOutputFileName(str(pdf))  # instead of a real printer
            with mock.patch(
                "views.print_dialog.QPrintDialog.exec", return_value=QDialog.DialogCode.Accepted
            ), mock.patch("views.print_dialog.QPrintDialog.__init__", return_value=None):
                self.click(self.button(dialog, "Print..."))

        self.in_dialog(lambda: self.click(self.bar.btn_print), use)
        self.assertTrue(pdf.read_bytes().startswith(b"%PDF"))
        self.assertEqual(self.message, "Sent to the printer")

    def test_cancel(self):
        self.open_sales()
        self.in_dialog(
            lambda: self.click(self.bar.btn_print),
            lambda dialog: self.click(self.button(dialog, "Cancel")),
        )
        self.assertNotEqual(self.message, "Sent to the printer")
