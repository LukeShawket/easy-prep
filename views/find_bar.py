from PyQt6.QtCore import Qt
from PyQt6.QtGui import QKeySequence, QShortcut, QTextCursor, QTextDocument
from PyQt6.QtWidgets import QCheckBox, QGridLayout, QLabel, QLineEdit, QWidget

from views.code_editor import CodeEditor
from views.icons import IconButton


class FindBar(QWidget):
    """Find and replace for a CodeEditor. Hidden until it is opened."""

    MAX_MATCHES = 5000  # keeps typing smooth when a letter appears everywhere

    def __init__(self, editor: CodeEditor, parent=None):
        super().__init__(parent)
        self.editor = editor
        self._matches: list[QTextCursor] = []

        self.find_input = QLineEdit()
        self.find_input.setPlaceholderText("Find")
        self.replace_input = QLineEdit()
        self.replace_input.setPlaceholderText("Replace with")
        self.match_case = QCheckBox("Match case")
        self.count_label = QLabel()
        self.count_label.setObjectName("MutedText")
        self.count_label.setMinimumWidth(80)

        previous = IconButton("chevron-up", "Previous match (Shift+Enter)")
        following = IconButton("chevron-down", "Next match (Enter)")
        close = IconButton("x", "Close (Esc)")
        replace = IconButton("pencil", "Replace this match and go to the next", "Replace")
        replace_all = IconButton("check", "Replace every match", "Replace All")

        layout = QGridLayout(self)
        layout.setContentsMargins(0, 0, 0, 8)
        layout.setSpacing(6)
        layout.setColumnStretch(0, 1)
        for column, widget in enumerate(
            (self.find_input, self.match_case, self.count_label, previous, following, close)
        ):
            layout.addWidget(widget, 0, column)
        layout.addWidget(self.replace_input, 1, 0)
        layout.addWidget(replace, 1, 1)
        layout.addWidget(replace_all, 1, 2, 1, 2)

        self.find_input.textChanged.connect(lambda: self._search(select=True))
        self.match_case.toggled.connect(lambda: self._search(select=True))
        self.find_input.returnPressed.connect(self.find_next)
        self.replace_input.returnPressed.connect(self.replace)
        previous.clicked.connect(self.find_previous)
        following.clicked.connect(self.find_next)
        close.clicked.connect(self.close_bar)
        replace.clicked.connect(self.replace)
        replace_all.clicked.connect(self.replace_all)
        editor.textChanged.connect(self._on_text_changed)
        for keys, action in (("Shift+Return", self.find_previous), ("Escape", self.close_bar)):
            shortcut = QShortcut(QKeySequence(keys), self)
            shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            shortcut.activated.connect(action)
        self.hide()

    def open_bar(self):
        selected = self.editor.textCursor().selection().toPlainText()
        self.show()
        if selected and "\n" not in selected:
            self.find_input.setText(selected)
        self.find_input.selectAll()
        self.find_input.setFocus()
        self._search()

    def close_bar(self):
        self.hide()
        self.editor.set_found([])
        self.editor.setFocus()

    # --- Finding ---

    def _on_text_changed(self):
        if self.isVisible():
            self._search()

    def _search(self, select: bool = False):
        """Find every match, and optionally select the first one from the cursor on."""
        self._matches = self._find_all()
        self.editor.set_found(self._matches)
        if select and self._matches:
            start = self.editor.textCursor().selectionStart()
            self._select(next((m for m in self._matches if m.selectionStart() >= start), None))
        self._update_count()

    def _find_all(self) -> list[QTextCursor]:
        text = self.find_input.text()
        if not text:
            return []
        flags = QTextDocument.FindFlag(0)
        if self.match_case.isChecked():
            flags = QTextDocument.FindFlag.FindCaseSensitively
        document = self.editor.document()
        matches = []
        cursor = document.find(text, 0, flags)
        while not cursor.isNull() and len(matches) < self.MAX_MATCHES:
            matches.append(cursor)
            cursor = document.find(text, cursor, flags)
        return matches

    def find_next(self):
        end = self.editor.textCursor().selectionEnd()
        self._select(next((m for m in self._matches if m.selectionStart() >= end), None))

    def find_previous(self):
        start = self.editor.textCursor().selectionStart()
        earlier = [m for m in self._matches if m.selectionEnd() <= start]
        self._select((earlier or self._matches or [None])[-1])

    def _select(self, match: QTextCursor | None):
        """Select a match. Past the last one, start again from the first."""
        if match is None:
            if not self._matches:
                return
            match = self._matches[0]
        self.editor.setTextCursor(match)
        self._update_count()

    def _current_index(self) -> int | None:
        cursor = self.editor.textCursor()
        span = (cursor.selectionStart(), cursor.selectionEnd())
        for index, match in enumerate(self._matches):
            if (match.selectionStart(), match.selectionEnd()) == span:
                return index
        return None

    def _update_count(self):
        if not self.find_input.text():
            self.count_label.clear()
        elif not self._matches:
            self.count_label.setText("No results")
        else:
            index = self._current_index()
            position = "" if index is None else f"{index + 1} of "
            self.count_label.setText(f"{position}{len(self._matches):,}")

    # --- Replacing ---

    def replace(self):
        """Replace the selected match, or select one first if none is selected."""
        if self._current_index() is not None:
            self.editor.textCursor().insertText(self.replace_input.text())
        self.find_next()

    def replace_all(self):
        cursor = QTextCursor(self.editor.document())
        cursor.beginEditBlock()
        for match in reversed(self._matches):
            cursor.setPosition(match.selectionStart())
            cursor.setPosition(match.selectionEnd(), QTextCursor.MoveMode.KeepAnchor)
            cursor.insertText(self.replace_input.text())
        cursor.endEditBlock()
