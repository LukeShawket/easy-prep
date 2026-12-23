"""Adding plugins from the title bar and the Actions menu."""

import sys
from pathlib import Path
from unittest import mock

from PyQt6.QtTest import QTest

from services import plugin_loader
from tests.clicks import LEFT, ClickTestCase

OPEN_FILES = "controllers.app_controller.QFileDialog.getOpenFileNames"
PLUGIN = """
class Tool:
    b_name = "{name}"
    title = "{name}"
    input_schema = []

    def start_app(self, df=None, db=None):
        return df.head({rows})
"""


class AddPluginsTest(ClickTestCase):
    def setUp(self):
        super().setUp()
        # A folder that is imported as a package too, instead of the app's own apps/
        self.apps = self.folder / "test_apps"
        self.apps.mkdir()
        for patch in (
            mock.patch.object(plugin_loader, "APPS_DIR", self.apps),
            mock.patch.object(sys, "path", [str(self.folder), *sys.path]),
            mock.patch.dict(sys.modules),
        ):
            patch.start()
            self.addCleanup(patch.stop)
        self.built_in = [plugin.b_name for plugin in self.controller.apps]

    def write(self, file: str, name: str = "My Tool", rows: int = 3, text: str = "") -> Path:
        path = self.folder / file
        path.write_text(text or PLUGIN.format(name=name, rows=rows), encoding="utf-8")
        return path

    def add(self, *paths: Path):
        with mock.patch(OPEN_FILES, return_value=([str(path) for path in paths], "")):
            self.click(self.bar.btn_add_plugins)
            self.settle()

    def names(self) -> list[str]:
        return [plugin.b_name for plugin in self.controller.apps]

    def assert_refused(self, path: Path, reason: str):
        self.in_dialog(lambda: self.add(path), lambda dialog: None)
        self.assertIn(reason, self.message)
        self.assertEqual(self.names(), self.built_in)
        self.assertEqual(list(self.apps.glob("*.py")), [])

    def test_from_the_title_bar_on_home(self):
        source = self.write("my_tool.py")
        self.add(source)
        self.assertIn("My Tool", self.names())
        self.assertEqual((self.apps / "my_tool.py").read_bytes(), source.read_bytes())
        self.open_sales()
        self.choose_tool("My Tool")
        self.assertEqual(len(self.run_tool()), 3)

    def test_from_the_bottom_of_the_actions_menu(self):
        self.open_sales()
        self.assertEqual(self.dash.actions_menu.actions()[-1].text(), "Add Plugins...")
        source = self.write("my_tool.py")
        with mock.patch(OPEN_FILES, return_value=([str(source)], "")):
            self.in_menu(lambda: QTest.mouseClick(self.dash.btn_actions, LEFT), "Add Plugins...")
            self.settle()
        self.choose_tool("My Tool")
        self.assertEqual(self.dash.actions_menu.actions()[-1].text(), "Add Plugins...")

    def test_cancel(self):
        self.add()
        self.assertEqual(self.names(), self.built_in)

    def test_replacing_asks_first_and_updates_the_open_tool(self):
        self.add(self.write("my_tool.py", rows=3))
        self.open_sales()
        self.choose_tool("My Tool")
        source = self.write("my_tool.py", rows=5)
        self.in_dialog(lambda: self.add(source), lambda dialog: self.click(dialog.btn_cancel))
        self.assertEqual(len(self.run_tool()), 3)
        self.in_dialog(lambda: self.add(source), lambda dialog: self.click(dialog.btn_ok))
        self.assertTrue(self.dash.is_tool_view())
        self.assertEqual(len(self.run_tool()), 5)
        self.assertEqual(self.names().count("My Tool"), 1)

    def test_replacing_the_open_tool_by_one_with_another_name(self):
        self.add(self.write("my_tool.py"))
        self.open_sales()
        self.choose_tool("My Tool")
        source = self.write("my_tool.py", name="Other")
        self.in_dialog(lambda: self.add(source), lambda dialog: self.click(dialog.btn_ok))
        self.assertFalse(self.dash.is_tool_view())
        self.assertNotIn("My Tool", self.names())
        self.assertIn("Other", self.names())

    def test_a_broken_version_keeps_the_old_one(self):
        self.add(self.write("my_tool.py"))
        old = (self.apps / "my_tool.py").read_bytes()
        source = self.write("my_tool.py", text="class Tool:\n    b_name = 'x'\n")
        with mock.patch("controllers.app_controller.ConfirmDialog.ask", return_value=True):
            self.in_dialog(lambda: self.add(source), lambda dialog: None)
        self.assertIn("has no title", self.message)
        self.assertEqual((self.apps / "my_tool.py").read_bytes(), old)
        self.open_sales()
        self.choose_tool("My Tool")
        self.assertEqual(len(self.run_tool()), 3)

    def test_files_that_are_no_plugin(self):
        for text, reason in (
            ("x = 1\n", "no class"),
            ("class Broken(:\n", "invalid syntax"),
            ("import no_such_package\nclass A: pass\n", "no_such_package"),
            ("import sys\nsys.exit()\nclass A: pass\n", "SystemExit"),
            (PLUGIN.format(name=self.built_in[0], rows=1), "already is a tool"),
        ):
            with self.subTest(reason):
                self.assert_refused(self.write("bad.py", text=text), reason)
        with self.subTest("dot"):
            self.assert_refused(self.write("my.tool.py"), "dot")

    def test_good_files_are_added_next_to_a_bad_one(self):
        good, bad = self.write("good.py", name="Good"), self.write("bad.py", text="x = 1\n")
        self.in_dialog(lambda: self.add(bad, good), lambda dialog: None)
        self.assertIn("Good", self.names())
        self.assertEqual([path.name for path in self.apps.glob("*.py")], ["good.py"])
