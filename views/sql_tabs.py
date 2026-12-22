from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QKeySequence, QShortcut
from PyQt6.QtWidgets import QHBoxLayout, QStackedWidget, QTabBar, QVBoxLayout, QWidget

from models.completion import CompletionItem
from models.sql_script import SqlScript
from views.confirm_dialog import ConfirmDialog
from views.icons import IconButton
from views.sql_editor_view import SQLEditor


class SqlTabs(QWidget):
    """The SQL editor: one or more scripts, with a tab for each along the top.

    What isn't about tabs works on the script that is open.
    """

    run_requested = pyqtSignal(str)
    completion_requested = pyqtSignal(str, int, bool)  # the same as in SQLEditor
    undo_changed = pyqtSignal()  # another script is open, or what it can undo changed

    def __init__(self, parent=None):
        super().__init__(parent)
        self._scripts: list[SqlScript] = []

        self.bar = QTabBar()
        self.bar.setObjectName("ViewTabs")
        self.bar.setDrawBase(False)
        self.bar.setExpanding(False)
        self.bar.setUsesScrollButtons(True)
        self.bar.setElideMode(Qt.TextElideMode.ElideRight)
        self.bar.currentChanged.connect(self._on_tab_changed)
        self.btn_new = IconButton("plus", "New SQL tab (Ctrl+T)")
        self.btn_new.setObjectName("BarButton")
        self.btn_new.setFixedSize(28, 28)
        self.btn_new.clicked.connect(lambda: self.add_script())
        self.pages = QStackedWidget()

        top = QHBoxLayout()
        top.setSpacing(4)
        top.addWidget(self.bar)
        top.addWidget(self.btn_new)
        top.addStretch()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        layout.addLayout(top)
        layout.addWidget(self.pages, 1)

        for keys, action in (
            ("Ctrl+T", lambda: self.add_script()),
            ("Ctrl+W", lambda: self.close_script(self.bar.currentIndex())),
            ("Ctrl+Tab", lambda: self._step(1)),
            ("Ctrl+Shift+Tab", lambda: self._step(-1)),
        ):
            shortcut = QShortcut(QKeySequence(keys), self)
            shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            shortcut.activated.connect(action)
        self.set_scripts([], 0)

    # --- Tabs ---

    @property
    def page(self) -> SQLEditor:
        """The editor of the script that is open."""
        return self.pages.currentWidget()

    @property
    def script(self) -> SqlScript:
        return self.scripts()[self.bar.currentIndex()]

    @property
    def current_index(self) -> int:
        return self.bar.currentIndex()

    def scripts(self) -> list[SqlScript]:
        """Every script, with its text as it is now."""
        for index, script in enumerate(self._scripts):
            script.text = self.pages.widget(index).text()
        return list(self._scripts)

    def set_scripts(self, scripts: list[SqlScript], index: int):
        """Show the scripts of another database instead."""
        self.bar.blockSignals(True)
        while self.bar.count():
            self._remove(0)
        for script in scripts or [SqlScript(self._unused_title())]:
            self._append(script)
        self.bar.blockSignals(False)
        self._open(index if 0 <= index < len(self._scripts) else 0)

    def add_script(self, script: SqlScript | None = None):
        """Open a script in a new tab. Without one, the tab starts empty."""
        self._append(script or SqlScript(self._unused_title()))
        self._open(len(self._scripts) - 1)
        self.page.editor.setFocus()

    def load_script(self, script: SqlScript):
        """Open a script, in the current tab if nothing was written there."""
        if self.get_sql() or self.script.path:
            self.add_script(script)
            return
        index = self.bar.currentIndex()
        self._scripts[index] = script
        self.page.switch_text(script.text)
        self._update_title(index)
        self.page.editor.setFocus()

    def mark_saved(self, path: str, title: str):
        """Remember the file that the open script was saved to."""
        script = self.script
        script.path, script.title, script.saved_text = path, title, script.text
        self._update_title(self.bar.currentIndex())

    def close_script(self, index: int):
        """Close a tab, after a question if its text isn't in a file. One tab always stays."""
        if not 0 <= index < len(self._scripts):
            return
        script = self.scripts()[index]
        if script.is_changed and not ConfirmDialog.ask(
            self.window(),
            "Close Tab",
            f'"{script.title}" has SQL that is not saved to a file. Closing the tab discards it.',
            "Close Tab",
            "x",
        ):
            return
        if len(self._scripts) == 1:
            self.set_scripts([], 0)
            return
        current = self.bar.currentIndex()
        self.bar.blockSignals(True)
        self._remove(index)
        self.bar.blockSignals(False)
        self._open(min(current - (index < current), len(self._scripts) - 1))

    def _append(self, script: SqlScript):
        page = SQLEditor()
        page.switch_text(script.text)
        page.run_requested.connect(self.run_requested)
        page.completion_requested.connect(self.completion_requested)
        page.editor.undoAvailable.connect(lambda _: self.undo_changed.emit())
        page.editor.redoAvailable.connect(lambda _: self.undo_changed.emit())
        page.editor.textChanged.connect(lambda: self._update_title(self.pages.indexOf(page)))
        self._scripts.append(script)
        self.pages.addWidget(page)

        close = IconButton("x", "Close this tab (Ctrl+W)")
        close.setObjectName("TabClose")
        close.setFixedSize(18, 18)
        close.clicked.connect(lambda: self.close_script(self.pages.indexOf(page)))
        index = self.bar.addTab("")
        self.bar.setTabButton(index, QTabBar.ButtonPosition.RightSide, close)
        self._update_title(index)

    def _remove(self, index: int):
        page = self.pages.widget(index)
        self._scripts.pop(index)
        self.pages.removeWidget(page)
        self.bar.removeTab(index)
        page.hide()
        page.deleteLater()  # later, as its shortcut or button may be what closes it

    def _open(self, index: int):
        self.bar.setCurrentIndex(index)
        self._on_tab_changed(index)

    def _on_tab_changed(self, index: int):
        if 0 <= index < self.pages.count():
            if self.page is not None:
                self.page.completion_popup.hide()
            self.pages.setCurrentIndex(index)
            self.undo_changed.emit()

    def _step(self, by: int):
        self._open((self.bar.currentIndex() + by) % self.bar.count())

    def _update_title(self, index: int):
        """A dot marks a script from a file that was changed since."""
        if not 0 <= index < min(len(self._scripts), self.bar.count()):
            return
        script = self._scripts[index]
        text = self.pages.widget(index).text().strip()
        is_changed = script.path is not None and text != script.saved_text.strip()
        self.bar.setTabText(index, (script.title + (" •" if is_changed else "")).replace("&", "&&"))
        self.bar.setTabToolTip(index, script.path or script.title)

    def _unused_title(self) -> str:
        taken = {script.title for script in self._scripts}
        number = 1
        while f"Query {number}" in taken:
            number += 1
        return f"Query {number}"

    # --- The script that is open ---

    @property
    def editor(self):
        return self.page.editor

    @property
    def completion_popup(self):
        return self.page.completion_popup

    def set_sql(self, sql: str):
        self.page.set_sql(sql)

    def text(self) -> str:
        return self.page.text()

    def get_sql(self) -> str:
        return self.page.get_sql()

    def get_sql_to_run(self) -> str:
        return self.page.get_sql_to_run()

    def show_completions(self, items: list[CompletionItem], typed: str):
        self.page.show_completions(items, typed)

    def format_sql(self):
        self.page.format_sql()
