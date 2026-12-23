"""Every control of the dialogs."""

import json
from unittest import mock

import duckdb
from PyQt6.QtCore import Qt
from PyQt6.QtTest import QTest

from models.app_memory import AppMemory
from tests.clicks import ClickTestCase
from tests.helpers import qt_app
from views.message_dialog import MessageDialog
from views.theme import theme_manager

BROWSE = "views.export_dialog.QFileDialog.getExistingDirectory"


class ImportDialogTest(ClickTestCase):
    def setUp(self):
        super().setUp()
        mock.patch.stopall()  # this is about the real dialog
        (self.folder / "more.csv").write_text("a\n1\n", encoding="utf-8")

    def drop(self, use):
        self.in_dialog(lambda: self.controller.open_files([str(self.folder)]), use)
        self.settle()

    def test_select_all_deselect_all_and_import(self):
        def use(dialog):
            self.click(dialog.check_list.btn_none)
            self.assertEqual(dialog.items(), [])
            self.assertFalse(dialog.btn_import.isEnabled())
            self.click(dialog.check_list.btn_all)
            self.assertEqual(len(dialog.items()), 2)
            self.tick_in(dialog.check_list.list, "more.csv")
            self.click(dialog.btn_import)

        self.drop(use)
        self.assertEqual(self.table_names(), ["sales"])

    def test_cancel(self):
        self.drop(lambda dialog: self.click(self.button(dialog, "Cancel")))
        self.assertIsNone(self.controller.work_space.db)


class ExportDialogTest(ClickTestCase):
    def setUp(self):
        super().setUp()
        self.open_sales()
        self.controller.work_space.db.execute("CREATE TABLE other AS SELECT 7 AS seven")
        self.controller.refresh_catalog()
        self.out = self.folder / "out"
        self.out.mkdir()

    def export(self, use):
        def fill_in(dialog):
            dialog.dest_input.setText(str(self.out))
            use(dialog)
            if dialog.isVisible():
                self.click(dialog.btn_export)

        self.in_dialog(self.controller.open_export_dialog, fill_in)
        self.settle()
        return sorted(str(p.relative_to(self.out)) for p in self.out.rglob("*") if p.is_file())

    def test_every_format(self):
        for label, name in (
            ("Excel Workbook (.xlsx)", "sales.xlsx"),
            ("CSV (Comma Delimited) (.csv)", "sales.csv"),
            ("Parquet (.parquet)", "sales.parquet"),
            ("Text (.txt)", "sales.txt"),
            ("JSON (.json)", "sales.json"),
        ):
            with self.subTest(label):
                files = self.export(lambda dialog: self.choose(dialog.format_combo, label))
                self.assertIn(name, files)
        count = duckdb.sql(f"SELECT count(*) FROM '{(self.out / 'sales.parquet').as_posix()}'")
        self.assertEqual(count.fetchall(), [(250,)])
        self.assertEqual(len(json.loads((self.out / "sales.json").read_text())), 250)

    def test_header_and_index(self):
        def use(dialog):
            self.choose(dialog.format_combo, "CSV (Comma Delimited) (.csv)")
            self.click(dialog.chk_header)
            self.click(dialog.chk_index)

        self.export(use)
        first = (self.out / "sales.csv").read_text().splitlines()[0]
        self.assertEqual(first.split(",")[-3:], ["1", "Rome", "2"])
        self.assertEqual(len(first.split(",")), 4)

    def test_whole_database(self):
        def one_file(dialog):
            self.click(dialog.radio_database)
            self.click(dialog.radio_many_files)
            self.click(dialog.radio_one_file)
            dialog.name_input.setText("all")

        self.assertEqual(self.export(one_file), ["all.xlsx"])

        def many_files(dialog):
            self.click(dialog.radio_database)
            self.click(dialog.radio_table)
            self.click(dialog.radio_database)
            self.click(dialog.radio_many_files)
            self.choose(dialog.format_combo, "CSV (Comma Delimited) (.csv)")
            dialog.name_input.setText("each")

        files = [name.replace("\\", "/") for name in self.export(many_files)]
        self.assertEqual(files, ["all.xlsx", "each/other.csv", "each/sales.csv"])

    def test_browse_and_cancel(self):
        chosen = []

        def use(dialog):
            with mock.patch(BROWSE, return_value=str(self.folder)):
                self.click(self.button(dialog, "Browse..."))
            chosen.append(dialog.dest_input.text())
            self.click(self.button(dialog, "Cancel"))

        self.assertEqual(self.export(use), [])
        self.assertEqual(chosen, [str(self.folder)])

    def test_replacing_a_file_asks_first(self):
        target = self.out / "sales.xlsx"
        target.write_text("old")

        def refuse(dialog):
            self.in_dialog(
                lambda: self.click(dialog.btn_export),
                lambda question: self.click(self.button(question, "Cancel")),
            )
            self.assertTrue(dialog.isVisible())
            self.click(self.button(dialog, "Cancel"))

        self.export(refuse)
        self.assertEqual(target.read_text(), "old")

        self.export(
            lambda dialog: self.in_dialog(
                lambda: self.click(dialog.btn_export),
                lambda question: self.click(self.button(question, "Replace")),
            )
        )
        self.assertTrue(target.read_bytes().startswith(b"PK"))

    def test_an_imported_file_is_never_replaced(self):
        before = self.csv.read_bytes()

        def use(dialog):
            self.choose(dialog.format_combo, "CSV (Comma Delimited) (.csv)")
            dialog.dest_input.setText(str(self.folder))
            self.click(dialog.btn_export)
            self.assertTrue(dialog.error_label.isVisible())
            self.click(self.button(dialog, "Cancel"))

        self.export(use)
        self.assertEqual(self.csv.read_bytes(), before)


class SettingsTest(ClickTestCase):
    def setUp(self):
        super().setUp()
        self.addCleanup(theme_manager.apply, theme_manager.name)
        self.addCleanup(theme_manager.set_editor_font_size, theme_manager.editor_font_size)

    def change(self, use):
        self.in_dialog(lambda: self.click(self.bar.btn_settings), use)
        return AppMemory()  # what the next start reads

    def test_theme(self):
        old = self.window.memory.get_theme()
        new = "light" if old == "dark" else "dark"
        memory = self.change(lambda dialog: self.choose(dialog.theme_combo, new.capitalize()))
        self.assertEqual((memory.get_theme(), theme_manager.name), (new, new))

    def test_text_size(self):
        size = self.window.memory.settings.editor_font_size

        def use(dialog):
            dialog.font_size.setFocus()
            QTest.keyClick(dialog.font_size, Qt.Key.Key_Up)

        self.assertEqual(self.change(use).settings.editor_font_size, size + 1)
        self.assertEqual(theme_manager.editor_font_size, size + 1)

    def test_start_window(self):
        memory = self.change(lambda dialog: self.choose(dialog.start_window, "Maximized"))
        self.assertEqual(memory.settings.start_window, "maximized")

    def test_rows_per_page(self):
        self.open_sales()
        memory = self.change(lambda dialog: self.choose(dialog.page_rows, "50"))
        self.assertEqual(memory.settings.page_rows, 50)
        self.assertEqual(len(self.shown().rows), 50)

    def test_message_bar(self):
        def use(dialog):
            self.click(dialog.show_log_bar)
            self.click(dialog.log_bar_on_error)

        before = self.window.memory.settings.log_bar_on_error
        settings = self.change(use).settings
        self.assertFalse(settings.show_log_bar)
        self.assertEqual(settings.log_bar_on_error, not before)
        self.assertFalse(self.window.status_bar.isVisible())


class SmallDialogsTest(ClickTestCase):
    def test_message(self):
        closed = []

        def use(dialog):
            self.click(self.button(dialog, "OK"))
            closed.append(not dialog.isVisible())

        self.in_dialog(lambda: MessageDialog.show_message(self.window, "Title", "Text"), use)
        self.assertEqual(closed, [True])

    def test_name_is_checked_and_can_be_cancelled(self):
        self.open_sales()
        errors = []

        def use(dialog):
            for name in ("", "sales"):
                dialog.name_input.setText(name)
                self.click(self.button(dialog, "Save Sheet"))
                errors.append(dialog.error_label.text())
            self.click(self.button(dialog, "Cancel"))

        self.in_dialog(lambda: self.click(self.dash.btn_save), use)
        self.assertEqual(len([error for error in errors if error]), 2)
        self.assertEqual(self.table_names(), ["sales"])

    def test_close_button_of_a_dialog(self):
        self.in_dialog(
            lambda: self.click(self.bar.btn_settings),
            lambda dialog: self.click(self.button(dialog, "Close")),
        )
        qt_app.processEvents()
        self.assertTrue(self.window.centralWidget().isEnabled())
