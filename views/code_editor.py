from PyQt6.QtCore import QRect, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QPainter, QTextCursor, QTextFormat
from PyQt6.QtWidgets import QPlainTextEdit, QTextEdit, QWidget

from services.sql_tokenizer import SQLTokenizer
from views.theme import theme_manager

INDENT = " " * 4
COMMENT = "--"
BRACKETS = {"(": ")", "[": "]", "{": "}"}
QUOTES = {"'", '"'}
CLOSERS = {closer: opener for opener, closer in BRACKETS.items()}


def qt_length(text: str) -> int:
    """Length as Qt counts it: characters such as emoji take two positions."""
    return len(text.encode("utf-16-le")) // 2


class _LineNumbers(QWidget):
    """Strip at the left of the editor that shows the line numbers."""

    def __init__(self, editor: "CodeEditor"):
        super().__init__(editor)
        self.editor = editor

    def sizeHint(self) -> QSize:
        return QSize(self.editor.gutter_width(), 0)

    def paintEvent(self, event):
        self.editor.paint_gutter(event)


class CodeEditor(QPlainTextEdit):
    """Plain text editor with the usual conveniences for writing code."""

    edited_by_key = pyqtSignal(str)  # the character typed, or "" for other changes

    GUTTER_PADDING = 10

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self._found: list[QTextCursor] = []

        self.gutter = _LineNumbers(self)
        self.blockCountChanged.connect(self._reserve_gutter)
        self.updateRequest.connect(self._scroll_gutter)
        self.cursorPositionChanged.connect(self._refresh_highlights)
        self.textChanged.connect(self._refresh_highlights)
        theme_manager.changed.connect(self._refresh_highlights)
        theme_manager.changed.connect(self._reserve_gutter)  # the text size may differ
        self._reserve_gutter()
        self._refresh_highlights()

    # --- Text ---

    def canInsertFromMimeData(self, source) -> bool:
        """Leave dropped files to the window, instead of typing their address."""
        if source.hasUrls() and not source.hasFormat("text/plain"):
            return False
        return super().canInsertFromMimeData(source)

    def replace_text(self, text: str):
        """Replace everything as one step, so Undo can bring the old text back."""
        if text == self.toPlainText():
            return
        cursor = QTextCursor(self.document())
        cursor.select(QTextCursor.SelectionType.Document)
        cursor.insertText(text)
        self.moveCursor(QTextCursor.MoveOperation.End)

    def text_before_cursor(self) -> str:
        cursor = QTextCursor(self.document())
        cursor.setPosition(self.textCursor().position(), QTextCursor.MoveMode.KeepAnchor)
        return cursor.selection().toPlainText()

    # --- Line numbers ---

    def gutter_width(self) -> int:
        digits = max(2, len(str(self.blockCount())))
        return self.fontMetrics().horizontalAdvance("9") * digits + 2 * self.GUTTER_PADDING

    def _reserve_gutter(self):
        self.setViewportMargins(self.gutter_width(), 0, 0, 0)
        self._place_gutter()

    def _place_gutter(self):
        area = self.contentsRect()
        self.gutter.setGeometry(
            QRect(area.left(), area.top(), self.gutter_width(), area.height())
        )

    def _scroll_gutter(self, area: QRect, dy: int):
        if dy:
            self.gutter.scroll(0, dy)
        else:
            self.gutter.update()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._place_gutter()

    def showEvent(self, event):
        super().showEvent(event)
        self._reserve_gutter()  # the stylesheet's font is known only now

    def paint_gutter(self, event):
        colors = theme_manager.colors
        painter = QPainter(self.gutter)
        painter.fillRect(event.rect(), QColor(colors.surface))
        painter.setFont(self.font())
        # The gutter starts at the frame, the text at the viewport inside it
        offset = self.contentOffset()
        offset.setY(offset.y() + self.viewport().y() - self.gutter.y())
        width = self.gutter.width() - self.GUTTER_PADDING
        current = self.textCursor().blockNumber()

        block = self.firstVisibleBlock()
        while block.isValid():
            area = self.blockBoundingGeometry(block).translated(offset)
            if area.top() > event.rect().bottom():
                break
            is_current = block.blockNumber() == current
            painter.setPen(QColor(colors.text if is_current else colors.muted))
            painter.drawText(
                QRect(0, round(area.top()), width, self.fontMetrics().height()),
                Qt.AlignmentFlag.AlignRight,
                str(block.blockNumber() + 1),
            )
            block = block.next()

    # --- Highlights: current line, matching brackets, search results ---

    def set_found(self, cursors: list[QTextCursor]):
        """Mark these pieces of text as search results."""
        self._found = cursors
        self._refresh_highlights()

    def _refresh_highlights(self):
        colors = theme_manager.colors
        line = self._highlight(self.textCursor(), colors.row_alt)
        line.cursor.clearSelection()
        line.format.setProperty(QTextFormat.Property.FullWidthSelection, True)

        highlights = [line]
        highlights += [self._highlight(cursor, colors.found) for cursor in self._found]
        for position in self._matching_pair():
            cursor = QTextCursor(self.document())
            cursor.setPosition(position)
            cursor.movePosition(
                QTextCursor.MoveOperation.NextCharacter, QTextCursor.MoveMode.KeepAnchor
            )
            highlights.append(self._highlight(cursor, colors.border_strong))
        self.setExtraSelections(highlights)
        self.gutter.update()

    @staticmethod
    def _highlight(cursor: QTextCursor, color: str) -> QTextEdit.ExtraSelection:
        highlight = QTextEdit.ExtraSelection()
        highlight.cursor = QTextCursor(cursor)
        highlight.format.setBackground(QColor(color))
        return highlight

    def _matching_pair(self) -> list[int]:
        """Positions of the bracket or quote at the cursor and of its partner."""
        text = self.toPlainText()
        before = len(self.text_before_cursor())
        pairs = SQLTokenizer.find_pairs(text)
        for index in (before, before - 1):
            if index in pairs:
                return [qt_length(text[:i]) for i in (index, pairs[index])]
        return []

    # --- Typing ---

    def keyPressEvent(self, event):
        revision = self.document().revision()
        self._handle_key(event)
        if self.document().revision() != revision:
            # Ctrl alone means a command, such as Ctrl+/. With Alt it is AltGr, which types.
            modifiers = event.modifiers()
            is_command = (
                modifiers & Qt.KeyboardModifier.ControlModifier
                and not modifiers & Qt.KeyboardModifier.AltModifier
            )
            is_text = event.text().isprintable() and not is_command
            self.edited_by_key.emit(event.text() if is_text else "")

    def _handle_key(self, event):
        ctrl = event.modifiers() & Qt.KeyboardModifier.ControlModifier
        key, text = event.key(), event.text()
        if ctrl and key == Qt.Key.Key_Slash:
            self.toggle_comment()
        elif key == Qt.Key.Key_Backtab:
            self.outdent()
        elif key == Qt.Key.Key_Tab and not ctrl:
            self.indent()
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not ctrl:
            self._new_line()
        elif key == Qt.Key.Key_Backspace and not ctrl and self._delete_empty_pair():
            pass
        elif text and self._type_pair(text):
            pass
        else:
            super().keyPressEvent(event)

    def neighbours(self) -> tuple[str, str]:
        """Characters just before and after the cursor, "" at either end of a line."""
        cursor = self.textCursor()
        line, column = cursor.block().text(), cursor.positionInBlock()
        units = line.encode("utf-16-le")
        before = units[: column * 2].decode("utf-16-le", "ignore")
        after = units[column * 2 :].decode("utf-16-le", "ignore")
        return before[-1:], after[:1]

    def _type_pair(self, char: str) -> bool:
        """Handle a typed bracket or quote. Returns False to type it normally."""
        cursor = self.textCursor()
        closer = BRACKETS.get(char) or (char if char in QUOTES else None)

        if cursor.hasSelection():
            if closer is None:
                return False
            start, end = cursor.selectionStart(), cursor.selectionEnd()
            cursor.beginEditBlock()
            cursor.setPosition(end)
            cursor.insertText(closer)
            cursor.setPosition(start)
            cursor.insertText(char)
            cursor.endEditBlock()
            cursor.setPosition(start + 1)
            cursor.setPosition(end + 1, QTextCursor.MoveMode.KeepAnchor)
            self.setTextCursor(cursor)
            return True

        before, after = self.neighbours()
        if after == char and (char in CLOSERS or char in QUOTES):
            self.moveCursor(QTextCursor.MoveOperation.NextCharacter)  # type over it
            return True
        if closer is None or (after and not after.isspace() and after not in ")]},;"):
            return False
        if char in QUOTES and (before.isalnum() or before in ("_", char)) and before:
            return False  # an apostrophe, or the end of a string
        cursor.insertText(char + closer)
        self.moveCursor(QTextCursor.MoveOperation.PreviousCharacter)
        return True

    def _delete_empty_pair(self) -> bool:
        cursor = self.textCursor()
        before, after = self.neighbours()
        is_pair = before in BRACKETS and BRACKETS[before] == after
        is_quotes = before in QUOTES and before == after
        if cursor.hasSelection() or not (is_pair or is_quotes):
            return False
        cursor.beginEditBlock()
        cursor.deletePreviousChar()
        cursor.deleteChar()
        cursor.endEditBlock()
        return True

    def _new_line(self):
        """Start a line with the same indentation as the current one."""
        cursor = self.textCursor()
        before = cursor.block().text()[: cursor.positionInBlock()]
        cursor.insertText("\n" + before[: len(before) - len(before.lstrip())])
        self.ensureCursorVisible()

    # --- Commands on whole lines ---

    def indent(self):
        cursor = self.textCursor()
        if cursor.hasSelection():
            self._edit_lines(lambda line: INDENT + line if line.strip() else line)
        else:
            cursor.insertText(" " * (len(INDENT) - cursor.positionInBlock() % len(INDENT)))

    def outdent(self):
        def remove_indent(line: str) -> str:
            if line.startswith("\t"):
                return line[1:]
            return line[min(len(line) - len(line.lstrip(" ")), len(INDENT)) :]

        self._edit_lines(remove_indent)

    def toggle_comment(self):
        lines = [block.text() for block in self._selected_blocks()]
        lines = [line for line in lines if line.strip()] or lines
        if all(line.lstrip().startswith(COMMENT) for line in lines):
            self._edit_lines(self._uncomment)
        else:
            margin = min(len(line) - len(line.lstrip()) for line in lines)
            skip_blank = any(line.strip() for line in lines)
            self._edit_lines(
                lambda line: line
                if skip_blank and not line.strip()
                else f"{line[:margin]}{COMMENT} {line[margin:]}"
            )

    @staticmethod
    def _uncomment(line: str) -> str:
        margin, found, rest = line.partition(COMMENT)
        return margin + rest.removeprefix(" ") if found else line

    def _selected_blocks(self) -> list:
        cursor = self.textCursor()
        document = self.document()
        block = document.findBlock(cursor.selectionStart())
        last = document.findBlock(cursor.selectionEnd())
        if last != block and last.position() == cursor.selectionEnd():
            last = last.previous()  # the selection stops before this line's text
        blocks = [block]
        while block != last:
            block = block.next()
            blocks.append(block)
        return blocks

    def _edit_lines(self, edit):
        """Apply a function to the start of every selected line, as one undo step."""
        cursor = QTextCursor(self.document())
        cursor.beginEditBlock()
        for block in self._selected_blocks():
            old, new = block.text(), edit(block.text())
            if new == old:
                continue
            # Change only the part that differs, so the selection stays in place
            kept = 0
            while kept < min(len(old), len(new)) and old[-1 - kept] == new[-1 - kept]:
                kept += 1
            cursor.setPosition(block.position())
            cursor.setPosition(
                block.position() + qt_length(old[: len(old) - kept]),
                QTextCursor.MoveMode.KeepAnchor,
            )
            cursor.insertText(new[: len(new) - kept])
        cursor.endEditBlock()
