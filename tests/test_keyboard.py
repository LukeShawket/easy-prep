"""Every keyboard shortcut, suggestions while typing, and dropping files."""

from PyQt6.QtCore import QEvent, QMimeData, QPoint, QPointF, Qt, QUrl
from PyQt6.QtGui import QDragEnterEvent, QDragLeaveEvent, QDropEvent
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

from tests.clicks import LEFT, ClickTestCase


class TableKeysTest(ClickTestCase):
    def test_undo_and_redo(self):
        self.open_sales()
        table = self.dash.table_view.table
        self.controller.data.edit_cell(self.shown().row_ids[0], 1, "Lima")
        for keys, city in (
            ("Ctrl+Z", "Rome"), ("Ctrl+Y", "Lima"), ("Ctrl+Z", "Rome"), ("Ctrl+Shift+Z", "Lima")
        ):
            self.press(table, keys)
            self.settle()
            self.assertEqual(self.shown().rows.iloc[0, 1], city, keys)

    def test_enter_filters(self):
        self.open_sales()
        self.dash.table_view.filter_input.setText("id <= 5")
        self.press(self.dash.table_view.filter_input, "Return")
        self.assertEqual(self.shown().total_rows, 5)


class SqlKeysTest(ClickTestCase):
    def setUp(self):
        super().setUp()
        self.open_sales()
        self.open_sql("")
        self.tabs = self.dash.sql_editor

    @property
    def editor(self):
        return self.tabs.editor

    def test_ctrl_enter_runs(self):
        self.tabs.set_sql("SELECT 5 AS five")
        self.press(self.editor, "Ctrl+Return")
        self.settle()
        self.assertEqual(self.shown(self.dash.sql_page.table_view).rows.iloc[0, 0], 5)

    def test_tabs(self):
        self.press(self.editor, "Ctrl+T")
        self.assertEqual((self.tabs.bar.count(), self.tabs.current_index), (2, 1))
        self.press(self.editor, "Ctrl+Tab")
        self.assertEqual(self.tabs.current_index, 0)
        self.press(self.editor, "Ctrl+Shift+Tab")
        self.assertEqual(self.tabs.current_index, 1)
        self.press(self.editor, "Ctrl+W")
        self.assertEqual(self.tabs.bar.count(), 1)

    def test_find_bar(self):
        self.tabs.set_sql("one two one")
        self.press(self.editor, "Ctrl+F")
        bar = self.tabs.page.find_bar
        bar.find_input.setText("one")
        first = bar.count_label.text()
        self.press(bar.find_input, "Return")
        self.assertNotEqual(bar.count_label.text(), first)
        self.press(bar.find_input, "Shift+Return")
        self.assertEqual(bar.count_label.text(), first)
        self.press(bar.find_input, "Escape")
        self.assertFalse(bar.isVisible())

    def test_suggestions(self):
        self.tabs.set_sql("SELECT * FROM sal")
        self.editor.moveCursor(self.editor.textCursor().MoveOperation.End)
        self.press(self.editor, "Ctrl+Space")
        popup = self.tabs.completion_popup
        self.assertTrue(popup.isVisible())
        self.press(self.editor, "Down")
        self.press(self.editor, "Up")
        self.press(self.editor, "Return")
        self.assertFalse(popup.isVisible())
        self.assertIn("sales", self.tabs.get_sql())

        self.tabs.set_sql("SELECT * FROM sal")
        self.editor.moveCursor(self.editor.textCursor().MoveOperation.End)
        self.press(self.editor, "Ctrl+Space")
        self.press(self.editor, "Escape")
        self.assertFalse(popup.isVisible())
        self.press(self.editor, "Ctrl+Space")
        QTest.mouseClick(
            popup.viewport(), LEFT, pos=popup.visualItemRect(popup.item(0)).center()
        )
        self.assertIn("sales", self.tabs.get_sql())

    def test_editing(self):
        editor = self.editor
        editor.setFocus()
        QTest.keyClicks(editor, "(")
        self.assertEqual(editor.toPlainText(), "()")
        QTest.keyClick(editor, Qt.Key.Key_Backspace)
        self.assertEqual(editor.toPlainText(), "")

        self.tabs.set_sql("a\nb")
        editor.selectAll()
        QTest.keyClick(editor, Qt.Key.Key_Tab)
        self.assertTrue(all(line.startswith(" ") for line in editor.toPlainText().split("\n")))
        QTest.keyClick(editor, Qt.Key.Key_Backtab)
        self.assertEqual(editor.toPlainText(), "a\nb")
        self.press(editor, "Ctrl+/")
        self.assertEqual(editor.toPlainText(), "-- a\n-- b")
        self.press(editor, "Ctrl+/")
        self.assertEqual(editor.toPlainText(), "a\nb")

        self.tabs.set_sql("  a")
        editor.moveCursor(editor.textCursor().MoveOperation.End)
        QTest.keyClick(editor, Qt.Key.Key_Return)
        self.assertEqual(editor.toPlainText(), "  a\n  ")

    def test_undo_and_redo_typing(self):
        self.editor.setFocus()
        QTest.keyClicks(self.editor, "abc")
        self.click(self.dash.btn_undo)
        self.assertEqual(self.tabs.text(), "")
        self.click(self.dash.btn_redo)
        self.assertEqual(self.tabs.text(), "abc")


class DropFilesTest(ClickTestCase):
    def drop(self, *paths):
        data = QMimeData()
        data.setUrls([QUrl.fromLocalFile(str(path)) for path in paths])
        args = (Qt.DropAction.CopyAction, data, LEFT, Qt.KeyboardModifier.NoModifier)
        zone = self.window.home_page.drop_zone
        QApplication.sendEvent(self.window, QDragEnterEvent(QPoint(9, 9), *args))
        self.assertTrue(zone.property("dragging"))
        QApplication.sendEvent(self.window, QDragLeaveEvent())
        self.assertFalse(zone.property("dragging"))
        QApplication.sendEvent(self.window, QDragEnterEvent(QPoint(9, 9), *args))
        QApplication.sendEvent(
            self.window, QDropEvent(QPointF(9, 9), *args, QEvent.Type.Drop)
        )
        self.settle()

    def test_on_home_opens_and_in_a_workspace_adds(self):
        self.drop(self.csv)
        self.assertEqual(self.table_names(), ["sales"])
        more = self.folder / "more.csv"
        more.write_text("a\n1\n", encoding="utf-8")
        self.drop(more)
        self.assertCountEqual(self.table_names(), ["sales", "more"])
