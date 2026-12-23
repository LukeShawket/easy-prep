"""The Plugins window: adding, hiding and removing tools, which happens only after Apply."""

import json
import sys
from collections.abc import Callable
from pathlib import Path
from unittest import mock

from PyQt6.QtTest import QTest

from models.app_memory import AppMemory
from services import plugin_loader
from tests.clicks import LEFT, ClickTestCase
from views.plugins_window import PluginsWindow

OPEN_FILES = "views.plugins_window.QFileDialog.getOpenFileNames"
TRASH = "services.plugin_installer.DatabaseFiles.move_to_trash"
MESSAGE = "controllers.app_controller.MessageDialog.show_message"
PLUGIN = """
class Tool:
    b_name = "{name}"
    title = "{name}"
    input_schema = []

    def start_app(self, df=None, db=None):
        return df.head({rows})
"""


class PluginsTestCase(ClickTestCase):
    def setUp(self):
        super().setUp()
        # A folder that is imported as a package too, instead of the app's own apps/
        self.apps = self.folder / "test_apps"
        self.apps.mkdir()
        for patch in (
            mock.patch.object(plugin_loader, "APPS_DIR", self.apps),
            mock.patch.object(sys, "path", [str(self.folder), *sys.path]),
            mock.patch.dict(sys.modules),
            mock.patch(TRASH, side_effect=Path.unlink),
        ):
            patch.start()
            self.addCleanup(patch.stop)
        self.built_in = [plugin.b_name for plugin in self.controller.apps]

    def write(self, file: str, name: str = "My Tool", rows: int = 3, text: str = "") -> Path:
        path = self.folder / file
        path.write_text(text or PLUGIN.format(name=name, rows=rows), encoding="utf-8")
        return path

    def in_window(self, act: Callable, start: Callable | None = None):
        """Open the window from the title bar and do something in it."""
        self.in_dialog(start or (lambda: self.click(self.bar.btn_add_plugins)), act)
        self.settle()

    def pick(self, window: PluginsWindow, *paths: Path):
        with mock.patch(OPEN_FILES, return_value=([str(path) for path in paths], "")):
            self.click(window.btn_add)

    def add(self, *paths: Path):
        def act(window):
            self.pick(window, *paths)
            self.click(window.btn_apply)

        self.in_window(act)

    @staticmethod
    def row(window: PluginsWindow, name: str):
        return next(row for row in window.row_widgets() if row.row.name == name)

    def names(self) -> list[str]:
        return [plugin.b_name for plugin in self.controller.apps]

    def menu(self) -> list[str]:
        """The tools in the Actions menu."""
        actions = self.dash.actions_menu.actions()
        return [action.data() for action in actions if action.data()]


class PluginsWindowTest(PluginsTestCase):
    def test_both_entry_points_open_the_window_and_no_file_dialog(self):
        self.open_sales()
        self.open_tab("Actions")
        seen = []
        with mock.patch(OPEN_FILES, side_effect=AssertionError):
            self.in_window(lambda window: seen.append(type(window)))
            self.in_window(
                lambda window: seen.append(type(window)),
                lambda: self.in_menu(
                    lambda: QTest.mouseClick(self.dash.btn_actions, LEFT), "Add Plugins..."
                ),
            )
        self.assertEqual(seen, [PluginsWindow, PluginsWindow])

    def test_only_the_users_own_tools_can_be_dropped(self):
        self.add(self.write("my_tool.py"))

        def look(window):
            self.assertEqual({r.row.name for r in window.row_widgets()}, {*self.built_in, "My Tool"})
            for row in window.row_widgets():
                self.assertTrue(row.btn_hide.isVisible())
                self.assertEqual(row.row.is_built_in, row.row.name != "My Tool")
                self.assertEqual(row.btn_drop is None, row.row.is_built_in)
            mine = self.row(window, "My Tool")
            self.assertLess(mine.btn_hide.x(), mine.btn_drop.x())
            self.assertEqual(mine.btn_drop._icon_name, "minus")
            # The eyes are in one column, with and without a button next to them
            self.assertEqual(len({row.btn_hide.x() for row in window.row_widgets()}), 1)

        self.in_window(look)

    def test_hide_and_show(self):
        self.open_sales()
        name = self.built_in[0]

        def toggle(before: str, after: str):
            def act(window):
                self.assertFalse(window.btn_apply.isEnabled())
                self.assertEqual(self.row(window, name).btn_hide._icon_name, before)
                self.click(self.row(window, name).btn_hide)
                self.assertEqual(self.row(window, name).btn_hide._icon_name, after)
                self.click(window.btn_apply)

            return act

        self.in_window(toggle("eye", "eye-off"))
        self.assertEqual(self.menu(), self.built_in[1:])
        self.assertEqual(self.names(), self.built_in)  # still in the app
        self.assertEqual(AppMemory().hidden_plugins, {plugin_loader.plugin_key(self.controller.apps[0])})
        self.in_window(toggle("eye-off", "eye"))
        self.assertEqual(self.menu(), self.built_in)
        self.assertEqual(AppMemory().hidden_plugins, frozenset())

    def test_nothing_happens_without_apply(self):
        self.add(self.write("my_tool.py"))
        self.open_sales()
        other = self.write("other.py", name="Other")
        for close in (lambda w: self.click(w.btn_cancel), lambda w: w.close()):

            def act(window, close=close):
                self.click(self.row(window, self.built_in[0]).btn_hide)
                self.click(self.row(window, "My Tool").btn_drop)
                self.pick(window, other)
                self.assertTrue(window.btn_apply.isEnabled())
                self.assertIn("Will be added", self.row(window, "Other").detail.full_text())
                self.assertEqual(self.menu(), sorted([*self.built_in, "My Tool"], key=str.lower))
                self.assertFalse((self.apps / "other.py").exists())
                close(window)

            self.in_window(act)
            self.assertEqual(self.menu(), sorted([*self.built_in, "My Tool"], key=str.lower))
            self.assertEqual([path.name for path in self.apps.glob("*.py")], ["my_tool.py"])
            self.assertEqual(AppMemory().hidden_plugins, frozenset())

    def test_drop_can_be_taken_back_before_apply(self):
        self.add(self.write("my_tool.py"))

        def act(window):
            self.click(self.row(window, "My Tool").btn_drop)
            self.assertEqual(self.row(window, "My Tool").detail.full_text(), "Will be removed")
            self.assertTrue(window.btn_apply.isEnabled())
            self.click(self.row(window, "My Tool").btn_drop)
            self.assertFalse(window.btn_apply.isEnabled())
            self.pick(window, self.write("new.py", name="New"))
            self.click(self.row(window, "New").btn_drop)  # it only just came
            self.assertNotIn("New", [row.row.name for row in window.row_widgets()])

        self.in_window(act)

    def test_dropping_the_open_tool(self):
        source = self.write("my_tool.py")
        self.add(source)
        self.open_sales()
        self.choose_tool("My Tool")

        def act(window):
            self.click(self.row(window, "My Tool").btn_drop)
            self.click(window.btn_apply)

        self.in_window(act)
        self.assertFalse(self.dash.is_tool_view())
        self.assertEqual(self.menu(), self.built_in)
        self.assertEqual(list(self.apps.glob("*.py")), [])
        self.assertTrue(source.exists())
        self.add(source)  # and it can come back
        self.assertIn("My Tool", self.menu())

    def test_hiding_the_open_tool_closes_it(self):
        self.open_sales()
        self.choose_tool(self.built_in[0])

        def act(window):
            self.click(self.row(window, self.built_in[0]).btn_hide)
            self.click(window.btn_apply)

        self.in_window(act)
        self.assertFalse(self.dash.is_tool_view())

    def test_a_file_that_can_not_be_removed(self):
        self.add(self.write("my_tool.py"))

        def act(window):
            self.click(self.row(window, "My Tool").btn_drop)
            self.click(window.btn_apply)

        with mock.patch(TRASH, side_effect=OSError("in use")), mock.patch(MESSAGE) as message:
            self.in_window(act)
        message.assert_called_once()
        self.assertIn("in use", self.message)
        self.assertIn("My Tool", self.menu())

    def test_damaged_settings(self):
        path = self.folder / "damaged.json"
        for value in ("x", [1, None], {"a": 1}):
            path.write_text(json.dumps({"hidden_plugins": value}))
            self.assertEqual(AppMemory(path).hidden_plugins, frozenset())


class AddPluginsTest(PluginsTestCase):
    def test_from_the_title_bar_on_home(self):
        source = self.write("my_tool.py")
        self.add(source)
        self.assertIn("My Tool", self.names())
        self.assertEqual((self.apps / "my_tool.py").read_bytes(), source.read_bytes())
        self.open_sales()
        self.choose_tool("My Tool")
        self.assertEqual(len(self.run_tool()), 3)
        self.assertEqual(self.dash.actions_menu.actions()[-1].text(), "Add Plugins...")

    def test_added_and_hidden_at_once(self):
        def act(window):
            self.pick(window, self.write("my_tool.py"))
            self.click(self.row(window, "My Tool").btn_hide)
            self.click(window.btn_apply)

        self.in_window(act)
        self.assertIn("My Tool", self.names())
        self.assertNotIn("My Tool", self.menu())

    def replace(self, source: Path, answer: str):
        def act(window):
            self.in_dialog(
                lambda: self.pick(window, source),
                lambda dialog: self.click(getattr(dialog, answer)),
            )
            if window.btn_apply.isEnabled():
                self.click(window.btn_apply)

        self.in_window(act)

    def test_replacing_asks_first_and_updates_the_open_tool(self):
        self.add(self.write("my_tool.py", rows=3))
        self.open_sales()
        self.choose_tool("My Tool")
        source = self.write("my_tool.py", rows=5)
        self.replace(source, "btn_cancel")
        self.assertEqual(len(self.run_tool()), 3)
        self.replace(source, "btn_ok")
        self.assertTrue(self.dash.is_tool_view())
        self.assertEqual(len(self.run_tool()), 5)
        self.assertEqual(self.names().count("My Tool"), 1)

    def test_replacing_the_open_tool_by_one_with_another_name(self):
        self.add(self.write("my_tool.py"))
        self.open_sales()
        self.choose_tool("My Tool")
        self.replace(self.write("my_tool.py", name="Other"), "btn_ok")
        self.assertFalse(self.dash.is_tool_view())
        self.assertNotIn("My Tool", self.names())
        self.assertIn("Other", self.names())

    def apply_with_problems(self, *paths: Path):
        """Add files of which some are only found to be wrong when they are loaded."""

        def act(window):
            with mock.patch("views.plugins_window.ConfirmDialog.ask", return_value=True):
                self.pick(window, *paths)
            self.click(window.btn_apply)

        with mock.patch(MESSAGE) as message:
            self.in_window(act)
        message.assert_called_once()

    def test_a_broken_version_keeps_the_old_one(self):
        self.add(self.write("my_tool.py"))
        old = (self.apps / "my_tool.py").read_bytes()
        self.apply_with_problems(self.write("my_tool.py", text="class Tool:\n    b_name = 'x'\n"))
        self.assertIn("has no title", self.message)
        self.assertEqual((self.apps / "my_tool.py").read_bytes(), old)
        self.open_sales()
        self.choose_tool("My Tool")
        self.assertEqual(len(self.run_tool()), 3)

    def test_files_that_can_not_be_plugins_are_refused_at_once(self):
        for file, text, reason in (
            ("bad.py", "x = 1\n", "no class"),
            ("bad.py", "class Broken(:\n", "invalid syntax"),
            ("my.tool.py", "", "dot"),
            ("clean_data.py", "", "built-in"),
        ):
            with self.subTest(reason):

                def act(window, file=file, text=text, reason=reason):
                    self.pick(window, self.write(file, text=text))
                    self.assertTrue(window.error.isVisible())
                    self.assertIn(reason, window.error.text())
                    self.assertFalse(window.btn_apply.isEnabled())

                self.in_window(act)
                self.assertEqual(self.names(), self.built_in)

    def test_files_that_fail_when_they_are_loaded(self):
        for text, reason in (
            ("import no_such_package\nclass A: pass\n", "no_such_package"),
            ("import sys\nsys.exit()\nclass A: pass\n", "SystemExit"),
            (PLUGIN.format(name=self.built_in[0], rows=1), "already is a tool"),
        ):
            with self.subTest(reason):
                self.apply_with_problems(self.write("bad.py", text=text))
                self.assertIn(reason, self.message)
                self.assertEqual(self.names(), self.built_in)
                self.assertEqual(list(self.apps.glob("*.py")), [])

    def test_good_files_are_added_next_to_a_bad_one(self):
        good = self.write("good.py", name="Good")
        self.apply_with_problems(self.write("bad.py", text="class A: pass\n"), good)
        self.assertIn("Good", self.names())
        self.assertEqual([path.name for path in self.apps.glob("*.py")], ["good.py"])
