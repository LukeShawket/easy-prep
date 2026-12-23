"""Uses the app as a person does: with mouse clicks, keys, menus and dialogs."""

import time
from collections.abc import Callable
from pathlib import Path

from PyQt6.QtCore import QPoint, Qt, QTimer
from PyQt6.QtGui import QContextMenuEvent, QKeySequence
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QAbstractButton, QApplication, QMenu, QWidget

from tests.helpers import AppTestCase, qt_app
from views.database_panel import NODE_ROLE

LEFT = Qt.MouseButton.LeftButton


class ClickTestCase(AppTestCase):
    """Starts with sales.csv: 250 rows, so three pages."""

    CITIES = ("Paris", "Rome", "Oslo")

    def setUp(self):
        super().setUp()
        self.dash = self.window.dashboard_page
        self.bar = self.window.title_bar
        self.csv = self.folder / "sales.csv"
        lines = [f"{i},{self.CITIES[i % 3]},{i * 2}" for i in range(1, 251)]
        self.csv.write_text("id,city,price\n" + "\n".join(lines), encoding="utf-8")

    def open_sales(self):
        self.open(self.csv)
        self.assertIs(self.window.stack.currentWidget(), self.dash)

    # --- Waiting and looking ---

    def settle(self):
        """Wait until no task runs and every queued event is handled."""
        for _ in range(3):
            qt_app.processEvents()
        self.wait_until(lambda: not self.controller._is_busy)
        for _ in range(3):
            qt_app.processEvents()

    @property
    def message(self) -> str:
        """The last message in the bar at the bottom."""
        return self.window.logs.last.message

    def table_names(self) -> list[str]:
        return [relation.name for relation in self.controller.work_space.tables()]

    def shown(self, view=None):
        """The page of rows that a table view shows."""
        return (view or self.dash.table_view).model.page

    @staticmethod
    def button(parent: QWidget, name: str) -> QAbstractButton:
        """The visible button with this text or tooltip."""
        found = [
            button
            for button in parent.findChildren(QAbstractButton)
            if button.isVisible() and name in (button.text(), button.toolTip())
        ]
        if len(found) != 1:
            raise AssertionError(f'{len(found)} visible buttons are called "{name}"')
        return found[0]

    # --- Using it ---

    def click(self, button: QAbstractButton):
        """Click a button that a person could click too."""
        self.assertTrue(button.isVisible(), f"{button.toolTip()} is hidden")
        self.assertTrue(button.isEnabled(), f"{button.toolTip()} is disabled")
        spot = button.rect().center()
        if button.metaObject().className() in ("QCheckBox", "QRadioButton"):
            spot = QPoint(10, button.height() // 2)
        QTest.mouseClick(button, LEFT, pos=spot)
        qt_app.processEvents()

    def press(self, widget: QWidget, keys: str):
        """Press a key combination in a widget, which gets the focus first."""
        self.window.activateWindow()
        widget.setFocus()
        qt_app.processEvents()
        QTest.keySequence(widget, QKeySequence(keys))
        qt_app.processEvents()

    def _when(self, find: Callable, act: Callable, cleanup: Callable, start: Callable):
        """Run `start`, which may block, and `act` on what `find` returns meanwhile."""
        done, errors, end = [], [], time.monotonic() + 20

        def look():
            target = find()
            if target is None and time.monotonic() < end:
                return
            timer.stop()
            try:
                if target is None:
                    raise AssertionError("Nothing opened")
                act(target)
            except BaseException as error:  # noqa: BLE001 - raised again below
                errors.append(error)
            finally:
                done.append(True)
                if target is not None:
                    cleanup(target)
                # processEvents() above may have used up the signal that ends the dialog's loop
                QTimer.singleShot(0, lambda: None)

        timer = QTimer()
        timer.timeout.connect(look)
        timer.start(5)
        start()
        self.wait_until(lambda: done)
        if errors:
            raise errors[0]

    def in_dialog(self, start: Callable, act: Callable):
        """Use the dialog that `start` opens. It is cancelled if `act` leaves it open."""
        before = QApplication.activeModalWidget()

        def find():
            dialog = QApplication.activeModalWidget()
            return dialog if dialog is not before and dialog and dialog.isVisible() else None

        self._when(find, act, lambda dialog: dialog.isVisible() and dialog.reject(), start)
        qt_app.processEvents()

    def in_menu(self, start: Callable, *labels: str):
        """Open a menu and click an item. More labels go into its submenus."""

        def act(menu: QMenu):
            for label in labels:
                texts = [action.text().replace("&&", "&") for action in menu.actions()]
                self.assertIn(label, texts)
                action = menu.actions()[texts.index(label)]
                self.assertTrue(action.isEnabled(), f"{label} is disabled")
                submenu = action.menu()
                QTest.mouseClick(menu, LEFT, pos=menu.actionGeometry(action).center())
                if submenu:
                    self.wait_until(submenu.isVisible)
                    menu = submenu

        self._when(self._open_menu, act, lambda menu: menu.close(), start)
        qt_app.processEvents()

    @staticmethod
    def _open_menu() -> QMenu | None:
        popup = QApplication.activePopupWidget()
        return popup if isinstance(popup, QMenu) else None

    @staticmethod
    def right_click(area, position: QPoint):
        viewport = area.viewport()
        event = QContextMenuEvent(
            QContextMenuEvent.Reason.Mouse, position, viewport.mapToGlobal(position)
        )
        QApplication.sendEvent(viewport, event)

    # --- The database tree and the tables ---

    def tree_item(self, name: str, kind: str | None = None):
        for _, item in self.dash.db_panel._walk():
            node = item.data(0, NODE_ROLE)
            if node.name == name and kind in (None, node.kind):
                return item
        raise AssertionError(f"{name} is not in the tree")

    def tree_menu(self, name: str, *labels: str, kind: str | None = None):
        tree = self.dash.db_panel.tree
        item = self.tree_item(name, kind)
        while (parent := item.parent()) is not None and not parent.isExpanded():
            parent.setExpanded(True)
        tree.scrollToItem(item)
        spot = tree.visualItemRect(item).center()
        self.in_menu(lambda: self.right_click(tree, spot), *labels)

    def tree_click(self, name: str, double: bool = False):
        tree = self.dash.db_panel.tree
        item = self.tree_item(name)
        tree.scrollToItem(item)
        spot = tree.visualItemRect(item).center()
        QTest.mouseClick(tree.viewport(), LEFT, pos=spot)
        if double:
            QTest.mouseDClick(tree.viewport(), LEFT, pos=spot)
        qt_app.processEvents()

    @staticmethod
    def header_spot(header, section: int) -> QPoint:
        start = header.sectionViewportPosition(section)
        middle = start + header.sectionSize(section) // 2
        if header.orientation() == Qt.Orientation.Horizontal:
            return QPoint(middle, header.height() // 2)
        return QPoint(header.width() // 2, middle)

    # --- SQL and tools ---

    def open_tab(self, label: str):
        """Click one of the tabs of the workspace."""
        tabs = self.dash.tabs
        index = [tabs.tabText(i) for i in range(tabs.count())].index(label)
        QTest.mouseClick(tabs, LEFT, pos=tabs.tabRect(index).center())
        qt_app.processEvents()
        self.assertEqual(tabs.currentIndex(), index)

    def open_sql(self, sql: str | None = None):
        if not self.dash.is_sql_view():
            self.open_tab("SQL Editor")
        if sql is not None:
            self.dash.sql_editor.set_sql(sql)

    def run_sql(self, sql: str):
        self.open_sql(sql)
        self.click(self.dash.btn_run)
        self.settle()

    def choose_tool(self, name: str):
        self.open_tab("Actions")
        self.in_menu(lambda: QTest.mouseClick(self.dash.btn_actions, LEFT), name)
        self.assertTrue(self.dash.is_tool_view())

    def field(self, field_id: str):
        """The input of a field in the open tool's form."""
        return self.dash.process_view._rows[field_id].input

    def tick(self, field_id: str, *names: str):
        """Click the boxes of a list with several choices."""
        self.tick_in(self.field(field_id).input.list, *names)

    def tick_in(self, box_list, *names: str):
        for name in names:
            item = next(
                item
                for item in (box_list.item(i) for i in range(box_list.count()))
                if item.text() == name
            )
            box_list.scrollToItem(item)
            rect = box_list.visualItemRect(item)
            before = item.checkState()
            box_list.window().repaint()
            for x in range(6, 30, 4):  # where the box is depends on the style
                QTest.mouseClick(
                    box_list.viewport(), LEFT, pos=QPoint(rect.x() + x, rect.center().y())
                )
                if item.checkState() != before:
                    break
            self.assertNotEqual(item.checkState(), before, f"{name} could not be ticked")

    def choose(self, combo, label: str):
        """Pick an option of a dropdown with the keyboard."""
        combo.setFocus()
        target = combo.findText(label)
        self.assertGreaterEqual(target, 0, f"{label} is not offered")
        while combo.currentIndex() != target:
            down = combo.currentIndex() < target
            QTest.keyClick(combo, Qt.Key.Key_Down if down else Qt.Key.Key_Up)

    def run_tool(self):
        self.click(self.dash.btn_run)
        self.settle()
        return self.shown(self.dash.tool_page.table_view).rows

    @staticmethod
    def file_dialog(answer: str | Path):
        """What the system's own file window would return."""
        return str(answer), ""
