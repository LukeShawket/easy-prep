from PyQt6.QtWidgets import QVBoxLayout, QWidget
from PyQt6.QtGui import (
    QSyntaxHighlighter,
    QTextCharFormat,
    QColor,
    QFont,
    QKeySequence,
    QShortcut,
)
from PyQt6.QtCore import Qt, pyqtSignal

from models.brand import APP_NAME
from models.completion import CompletionItem
from services.sql_tokenizer import SQLTokenizer
from views.code_editor import CodeEditor
from views.completion_popup import CompletionPopup
from views.find_bar import FindBar
from views.theme import theme_manager


class _SQLHighlighter(QSyntaxHighlighter):
    _BOLD = ("KEYWORD", "PAGINATION", "CONTROL_FLOW", "FUNCTION")

    def __init__(self, document):
        super().__init__(document)
        self._load_formats()
        theme_manager.changed.connect(self._on_theme_changed)

    def _load_formats(self):
        self.formats = {
            token_type: self._make_fmt(
                color, bold=token_type in self._BOLD, italic=token_type == "COMMENT"
            )
            for token_type, color in theme_manager.colors.syntax.items()
        }

    def _on_theme_changed(self):
        self._load_formats()
        self.rehighlight()

    def _make_fmt(self, color: str, bold: bool = False, italic: bool = False) -> QTextCharFormat:
        fmt = QTextCharFormat()
        fmt.setForeground(QColor(color))
        if bold:
            fmt.setFontWeight(QFont.Weight.Bold)
        if italic:
            fmt.setFontItalic(True)
        return fmt

    def highlightBlock(self, text: str):
        for token_type, start_col, end_col in SQLTokenizer.get_line_tokens(text):
            fmt = self.formats.get(token_type)
            if fmt:
                self.setFormat(start_col, end_col - start_col, fmt)


class SQLEditor(QWidget):
    run_requested = pyqtSignal(str)
    # Text of the editor, cursor position, and whether the user asked with Ctrl+Space
    completion_requested = pyqtSignal(str, int, bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"{APP_NAME} — SQL Editor")
        self.resize(720, 280)
        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.editor = CodeEditor()
        self.editor.setPlaceholderText('SELECT *\nFROM "table_name"\nLIMIT 100')
        self.editor.setObjectName("SqlText")

        self.highlighter = _SQLHighlighter(self.editor.document())
        self.find_bar = FindBar(self.editor)

        self.completion_popup = CompletionPopup(self.editor)
        self.editor.edited_by_key.connect(self._on_key_edit)

        for keys, action in (
            ("Ctrl+Return", self._emit_run),
            ("Ctrl+F", self.find_bar.open_bar),
            ("Ctrl+Space", lambda: self._request_completion(explicit=True)),
        ):
            shortcut = QShortcut(QKeySequence(keys), self)
            shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            shortcut.activated.connect(action)

        layout.addWidget(self.find_bar)
        layout.addWidget(self.editor, 1)

    def set_sql(self, sql: str):
        self.completion_popup.hide()
        self.editor.replace_text(sql)

    def text(self) -> str:
        return self.editor.toPlainText()

    def switch_text(self, text: str):
        """Show the query of another database. Undo can't go back to the previous one."""
        self.completion_popup.hide()
        if text != self.text():
            self.editor.setPlainText(text)

    def get_sql(self) -> str:
        return self.editor.toPlainText().strip()

    def get_sql_to_run(self) -> str:
        """The selected SQL, or the whole query if nothing is selected."""
        selected = self.editor.textCursor().selection().toPlainText().strip()
        return selected or self.get_sql()

    def show_completions(self, items: list[CompletionItem], typed: str):
        self.completion_popup.show_items(items, typed)

    def _on_key_edit(self, char: str):
        # After a deletion, only update suggestions that are already on screen
        if char or self.completion_popup.isVisible():
            self._request_completion(explicit=False)

    def _request_completion(self, explicit: bool):
        self.completion_requested.emit(
            self.editor.toPlainText(), len(self.editor.text_before_cursor()), explicit
        )

    def _emit_run(self):
        self.completion_popup.hide()
        sql = self.get_sql_to_run()
        if sql:
            self.run_requested.emit(sql)

    def format_sql(self):
        self.set_sql(SQLTokenizer.capitalize_keywords(self.get_sql()))
