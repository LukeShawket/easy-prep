from PyQt6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QPlainTextEdit,
    QPushButton,
    QLabel,
)
from PyQt6.QtGui import (
    QSyntaxHighlighter,
    QTextCharFormat,
    QColor,
    QFont,
    QKeySequence,
    QShortcut,
)
from PyQt6.QtCore import pyqtSignal

from services.sql_tokenizer import SQLTokenizer


class _SQLHighlighter(QSyntaxHighlighter):
    def __init__(self, document):
        super().__init__(document)
        self.formats = {
            "KEYWORD": self._make_fmt("#569CD6", bold=True),
            "PAGINATION": self._make_fmt("#4EC9B0", bold=True),
            "CONTROL_FLOW": self._make_fmt("#C586C0", bold=True),
            "FUNCTION": self._make_fmt("#DCDCAA", bold=True),
            "LOGICAL": self._make_fmt("#9CDCFE"),
            "STRING": self._make_fmt("#CE9178"),
            "COMMENT": self._make_fmt("#6A9955", italic=True),
            "NUMBER": self._make_fmt("#B5CEA8"),
            "OPERATOR": self._make_fmt("#D4D4D4"),
        }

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

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Easy Prep — SQL Editor")
        self.resize(720, 280)
        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.editor = QPlainTextEdit()
        self.editor.setFont(QFont("Consolas", 11))
        self.editor.setPlaceholderText('SELECT *\nFROM "table_name"\nLIMIT 100')
        self.editor.setStyleSheet(
            """
            QPlainTextEdit {
                background-color: #181825;
                color: #e2e8f0;
                border: 1px solid #313244;
                border-radius: 6px;
                padding: 8px;
                selection-background-color: #3b82f6;
            }
            """
        )

        self.highlighter = _SQLHighlighter(self.editor.document())

        shortcut = QShortcut(QKeySequence("Ctrl+Return"), self.editor)
        shortcut.activated.connect(self._emit_run)

        layout.addWidget(self.editor, 1)

    def set_sql(self, sql: str):
        self.editor.setPlainText(sql)

    def get_sql(self) -> str:
        return self.editor.toPlainText().strip()

    def _emit_run(self):
        sql = self.get_sql()
        if sql:
            self.run_requested.emit(sql)

    def get_selected_or_current_block(self) -> str:
        cursor = self.editor.textCursor()
        if cursor.hasSelection():
            return cursor.selectedText().replace("\u2029", "\n").strip()

        # No selection: grab the SQL statement delimited by ';' around the cursor
        text = self.editor.toPlainText()
        pos = cursor.position()
        start = text.rfind(";", 0, pos) + 1
        end = text.find(";", pos)
        if end == -1:
            end = len(text)
        return text[start:end].strip()

    def format_sql(self):
        import re
        sql = self.editor.toPlainText()
        keywords = (
            "select", "from", "where", "join", "left join", "right join",
            "inner join", "outer join", "on", "group by", "order by",
            "having", "limit", "offset", "union", "all", "as", "and", "or",
        )
        for kw in sorted(keywords, key=len, reverse=True):
            sql = re.sub(rf"\b{kw}\b", kw.upper(), sql, flags=re.IGNORECASE)
        self.editor.setPlainText(sql.strip())