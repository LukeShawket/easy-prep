"""What the other tests don't reach: less common ways to use a feature, and failures."""

import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path
from unittest import mock

import pandas as pd
from PyQt6.QtCore import QEvent, QMimeData, QPoint, QPointF, Qt, QUrl
from PyQt6.QtGui import QHelpEvent
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QLineEdit, QTableView, QToolTip

from models.workspace import WorkSpace
from tests.clicks import LEFT, ClickTestCase
from tests.helpers import qt_app
from views.charts import BarList
from views.row_button import RowButton


class ReadOnlyResultsTest(ClickTestCase):
    """What a query or tool returned can't be edited, unlike a table of the database."""

    def check_read_only(self, view, grid):
        before = self.shown(view).rows.copy()
        cell = view.model.index(0, 0)
        self.assertEqual(view.table.editTriggers(), QTableView.EditTrigger.NoEditTriggers)
        self.assertFalse(view.model.flags(cell) & Qt.ItemFlag.ItemIsEditable)
        self.assertFalse(view.model.setData(cell, "changed"))
        spot = view.table.visualRect(cell).center()
        QTest.mouseClick(view.table.viewport(), LEFT, pos=spot)
        QTest.mouseDClick(view.table.viewport(), LEFT, pos=spot)
        QTest.keyClicks(view.table, "changed")
        self.assertEqual(view.table.viewport().findChildren(QLineEdit), [])
        grid.edit_cell(0, 0, "changed")
        grid.rename_column(0, "changed")
        with self.assertRaisesRegex(ValueError, "not results"):
            self.controller.work_space.edit_cell(grid.state.content, 0, 0, "changed")
        pd.testing.assert_frame_equal(self.shown(view).rows, before)

    def test_sql(self):
        self.open_sales()
        self.run_sql("SELECT * FROM sales")
        self.check_read_only(self.dash.sql_page.table_view, self.controller.sql_result)

    def test_tool(self):
        self.open_sales()
        self.choose_tool("Data Validation")
        self.run_tool()
        self.check_read_only(self.dash.tool_page.table_view, self.controller.tool_result)

    def test_tables_stay_editable(self):
        self.open_sales()
        view = self.dash.table_view
        self.assertNotEqual(view.table.editTriggers(), QTableView.EditTrigger.NoEditTriggers)
        self.assertTrue(view.model.flags(view.model.index(0, 1)) & Qt.ItemFlag.ItemIsEditable)


class FailuresTest(ClickTestCase):
    def test_opening_fails(self):
        with mock.patch.object(WorkSpace, "load_from_source", side_effect=OSError("disk full")):
            self.controller.open_files([str(self.csv)])
            self.settle()
        self.assertIn("disk full", self.message)
        self.assertTrue(self.window.centralWidget().isEnabled())

    def test_importing_fails(self):
        self.open_sales()
        with mock.patch.object(WorkSpace, "import_files", side_effect=OSError("disk full")):
            self.controller.import_files([str(self.csv)])
            self.settle()
        self.assertIn("disk full", self.message)
        self.assertEqual(self.table_names(), ["sales"])

    def test_wrong_sql(self):
        self.open_sales()
        self.run_sql("SELEC 1")
        self.assertIn("SQL error", self.message)
        self.assertFalse(self.dash.sql_page.has_table)


class ExcelTextsTest(ClickTestCase):
    """Excel keeps texts in a shared list, which files written by pandas don't have."""

    NS = "http://schemas.openxmlformats.org/"

    def write_workbook(self, path: Path):
        main, office = self.NS + "spreadsheetml/2006/main", self.NS + "officeDocument/2006/"
        types, package = "application/vnd.openxmlformats-", self.NS + "package/2006/"
        sheet_type = types + "officedocument.spreadsheetml."
        parts = {
            "[Content_Types].xml": f'<Types xmlns="{package}content-types">'
            f'<Default Extension="rels" ContentType="{types}package.relationships+xml"/>'
            f'<Override PartName="/xl/workbook.xml" ContentType="{sheet_type}sheet.main+xml"/>'
            f'<Override PartName="/xl/sheet.xml" ContentType="{sheet_type}worksheet+xml"/>'
            f'<Override PartName="/xl/texts.xml" ContentType="{sheet_type}sharedStrings+xml"/>'
            "</Types>",
            "_rels/.rels": f'<Relationships xmlns="{package}relationships"><Relationship Id="a" '
            f'Type="{office}relationships/officeDocument" Target="xl/workbook.xml"/>'
            "</Relationships>",
            "xl/workbook.xml": f'<workbook xmlns="{main}" xmlns:r="{office}relationships">'
            '<sheets><sheet name="People" sheetId="1" r:id="a"/></sheets></workbook>',
            "xl/_rels/workbook.xml.rels": f'<Relationships xmlns="{package}relationships">'
            f'<Relationship Id="a" Type="{office}relationships/worksheet" Target="sheet.xml"/>'
            f'<Relationship Id="b" Type="{office}relationships/sharedStrings" '
            'Target="texts.xml"/></Relationships>',
            "xl/texts.xml": f'<sst xmlns="{main}"><si><t>name</t></si><si><t>Ann</t></si>'
            "<si><r><t>B</t></r><r><t>ob</t></r></si></sst>",
            "xl/sheet.xml": f'<worksheet xmlns="{main}"><sheetData>'
            + "".join(
                f'<row r="{row}"><c r="A{row}" t="s"><v>{row - 1}</v></c></row>'
                for row in (1, 2, 3)
            )
            + "</sheetData></worksheet>",
        }
        with zipfile.ZipFile(path, "w") as file:
            for name, text in parts.items():
                file.writestr(name, text)

    def test_shared_texts(self):
        path = self.folder / "people.xlsx"
        self.write_workbook(path)
        self.open(path)
        self.assertEqual(self.shown().rows["name"].tolist(), ["Ann", "Bob"])


class LogsAndPrintingTest(ClickTestCase):
    def test_logs_as_json(self):
        target = self.folder / "log.json"
        self.controller.log.error("Something broke")
        with mock.patch(
            "controllers.log_controller.QFileDialog.getSaveFileName",
            return_value=self.file_dialog(target),
        ):
            self.bar.act_export_logs.trigger()
        entries = json.loads(target.read_text(encoding="utf-8"))
        self.assertEqual(entries[-1]["message"], "Something broke")

    def test_printing_the_query(self):
        self.open_sales()
        self.open_sql("SELECT 'only this'")
        texts = []
        self.in_dialog(
            lambda: self.click(self.bar.btn_print),
            lambda dialog: texts.append(dialog.document.toPlainText()),
        )
        self.assertIn("SELECT 'only this'", texts[0])


class SqlDetailsTest(ClickTestCase):
    def suggestions(self, sql: str) -> list[str]:
        self.dash.sql_editor.set_sql(sql)
        editor = self.dash.sql_editor.editor
        editor.moveCursor(editor.textCursor().MoveOperation.End)
        self.press(editor, "Ctrl+Space")
        popup = self.dash.sql_editor.completion_popup
        if not popup.isVisible():
            return []
        return [popup.item(row).text() for row in range(popup.count())]

    def test_suggestions_after_a_dot_and_inside_text(self):
        self.open_sales()
        self.open_sql("")
        self.assertCountEqual(
            self.suggestions("SELECT * FROM sales s WHERE s."), ["id", "city", "price"]
        )
        self.assertEqual(self.suggestions("SELECT 'sal"), [])

    def test_a_dropped_file_is_not_typed(self):
        data = QMimeData()
        data.setUrls([QUrl.fromLocalFile(str(self.csv))])
        self.assertFalse(self.dash.sql_editor.editor.canInsertFromMimeData(data))
        data = QMimeData()
        data.setText("SELECT 1")
        self.assertTrue(self.dash.sql_editor.editor.canInsertFromMimeData(data))


class HoverTest(ClickTestCase):
    def test_charts(self):
        self.controller.usage.add_time("Data View", 300)
        self.controller.usage.add_time("SQL Editor", 60)
        self.controller.go_home()
        qt_app.processEvents()
        chart = self.window.home_page.findChild(BarList)
        self.assertTrue(chart.isVisible())
        spot = QPoint(20, chart.ROW + chart.ROW // 2)
        QTest.mouseMove(chart, spot)
        self.assertEqual(chart._hovered, 1)
        QApplication.sendEvent(
            chart, QHelpEvent(QEvent.Type.ToolTip, spot, chart.mapToGlobal(spot))
        )
        self.assertIn("SQL Editor", QToolTip.text())
        QApplication.sendEvent(chart, QEvent(QEvent.Type.Leave))
        self.assertEqual(chart._hovered, -1)

    def test_recent_files(self):
        self.window.memory.add_recent_file(str(self.csv))
        self.controller.go_home()
        qt_app.processEvents()
        row = self.window.home_page.findChild(RowButton)
        QTest.mouseMove(row, QPoint(20, 10))
        self.assertTrue(row.is_highlighted())


class _OldPlugin:
    b_name = title = "Old Style"
    input_items = [{"id": 1, "type": "text", "frame_name": "Word", "default_text": "hi"}]

    def start_app(self, df=None, db=None):
        return pd.DataFrame({"inputs": [str(vars(self))]})


class ToolDetailsTest(ClickTestCase):
    def test_a_plugin_of_the_older_kind(self):
        self.open_sales()
        self.controller.apps.append(_OldPlugin())
        self.dash.set_actions([plugin.b_name for plugin in self.controller.apps])
        self.choose_tool("Old Style")
        self.assertEqual(self.field(1).value(), "hi")
        self.assertIn("hi", self.run_tool()["inputs"][0])

    def test_words_become_true_and_false(self):
        self.csv.write_text("a\nyes\nN\nmaybe\n", encoding="utf-8")
        self.open(self.csv)
        self.choose_tool("Change Types & Rename")
        self.tick("columns", "a")
        self.choose(self.field("type").input, "True or false")
        self.click(self.button(self.field("on_error"), "Leave the cell empty"))
        rows = self.run_tool()
        self.assertEqual(
            [None if pd.isna(value) else bool(value) for value in rows["a"]], [True, False, None]
        )


class MainTest(ClickTestCase):
    def test_the_program_starts_and_ends(self):
        """Runs main.py in a process of its own, and closes its window."""
        code = (
            "import app, main\n"
            "from PyQt6.QtCore import QTimer\n"
            "show = app.EasyPrepWindow.open\n"
            "def open(window):\n"
            "    show(window)\n"
            "    QTimer.singleShot(300, lambda: print(window.isVisible(), window.close()))\n"
            "app.EasyPrepWindow.open = open\n"
            "main.main()\n"
        )
        done = subprocess.run(
            [sys.executable, "-c", code],
            capture_output=True,
            text=True,
            timeout=60,
            cwd=Path(__file__).parent.parent,
            env=dict(os.environ),
        )
        self.assertEqual((done.returncode, done.stdout.strip()), (0, "True True"), done.stderr)
