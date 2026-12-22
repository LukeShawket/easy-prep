"""Files that data was imported from are never changed, moved or deleted."""

import hashlib
from unittest import mock

import duckdb
import pandas as pd
from PyQt6.QtWidgets import QFileDialog

from models.catalog import Relation
from tests.helpers import AppTestCase
from views.confirm_dialog import ConfirmDialog
from views.export_dialog import ExportDialog


class OriginalFilesTest(AppTestCase):
    def setUp(self):
        super().setUp()
        self.data = self.folder / "data"
        self.data.mkdir()
        frame = pd.DataFrame({"id": [1, 2, 3], "city": ["Rome", None, "Oslo"]})
        frame.to_csv(self.data / "a.csv", index=False)
        frame.to_csv(self.data / "e.txt", index=False, sep="|")
        frame.to_json(self.data / "c.json", orient="records")
        frame.to_excel(self.data / "d.xlsx", index=False)
        target = (self.data / "b.parquet").as_posix()
        duckdb.connect().execute(f"COPY (SELECT 1 AS id, 'x' AS city) TO '{target}'")
        self.before = self.snapshot()
        self.controller.open_files([str(path) for path in sorted(self.data.iterdir())])
        self.wait()

    def snapshot(self) -> dict:
        return {
            path.name: (hashlib.sha256(path.read_bytes()).hexdigest(), path.stat().st_mtime_ns)
            for path in self.data.iterdir()
        }

    def wait(self):
        self.wait_until(lambda: not self.window.log_bar.spinner.isVisible())

    def tearDown(self):
        self.assertEqual(self.snapshot(), self.before)

    def test_changing_and_dropping_tables(self):
        work_space, data = self.controller.work_space, self.controller.data
        with mock.patch.object(ConfirmDialog, "exec", return_value=True):
            for name in ("a", "b", "c", "d", "e"):
                relation = Relation(work_space.db_name, "main", name)
                self.controller.open_relation(relation)
                data.edit_cell(data.view.model.page.row_ids[0], 1, "changed")
                data.rename_column(1, "town")
                data.undo()
                self.controller.run_sql_query(f"DELETE FROM {name}; DROP TABLE IF EXISTS zz")
                self.wait()
                self.controller.drop_table(relation, "table")
            self.assertEqual(work_space.entries, {})
            self.controller.drop_database(self.window.databases.items()[0][0])

    def test_closing_the_app(self):
        self.window.close()

    def try_export(self, extension: str, name: str, whole: bool = False, one_file: bool = True):
        def fill_in(dialog):
            self.dialog = dialog
            dialog.format_combo.setCurrentIndex(dialog.format_combo.findData(extension))
            if whole:
                dialog.radio_database.setChecked(True)
                (dialog.radio_one_file if one_file else dialog.radio_many_files).setChecked(True)
            dialog.name_input.setText(name)
            dialog.dest_input.setText(str(self.data if one_file else self.folder))
            dialog.btn_export.click()
            return dialog.request is not None

        with (
            mock.patch.object(ExportDialog, "exec", fill_in),
            mock.patch.object(ConfirmDialog, "exec", return_value=True),
        ):
            self.controller.open_export_dialog()
            self.wait()

    def test_exports_refuse_to_replace_them(self):
        for extension, name, whole, one_file in (
            ("csv", "a", False, True),
            ("csv", "A", False, True),  # Windows ignores the case of names
            ("xlsx", "d", True, True),
            ("json", "c", True, True),
            ("parquet", "data", True, False),  # a folder that has one of them
        ):
            with self.subTest(extension=extension, name=name):
                self.try_export(extension, name, whole, one_file)
                self.assertIsNone(self.dialog.request)
                self.assertIn("original file", self.dialog.error_label.text())

    def test_exports_refuse_even_after_the_database_was_dropped(self):
        with mock.patch.object(ConfirmDialog, "exec", return_value=True):
            self.controller.drop_database(self.window.databases.items()[0][0])
        other = self.folder / "other.csv"
        other.write_text("x\n1\n")
        self.open(other)
        self.try_export("csv", "a")
        self.assertIsNone(self.dialog.request)

    def test_queries_and_logs_refuse_to_replace_them(self):
        self.window.dashboard_page.sql_editor.set_sql("SELECT 1")
        for save in (self.controller.save_sql_file, self.controller.log.open_export_dialog):
            with mock.patch.object(
                QFileDialog, "getSaveFileName", return_value=(str(self.data / "e.txt"), "")
            ):
                save()
            self.assertIn("original file", self.window.log_bar.message.full_text())
