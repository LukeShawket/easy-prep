from PyQt6.QtCore import QEvent, QPoint, QSize, Qt
from PyQt6.QtGui import QTextCursor
from PyQt6.QtWidgets import QListWidget, QListWidgetItem

from models.completion import CompletionItem
from views.code_editor import CodeEditor, qt_length
from views.detail_delegate import DETAIL_ROLE, DetailDelegate
from views.icons import themed_icon

ITEM_ROLE = Qt.ItemDataRole.UserRole
# Kind of suggestion -> icon
ICONS = {
    "keyword": "code",
    "function": "sigma",
    "table": "table",
    "view": "eye",
    "schema": "folder",
    "alias": "table",
    "column": "columns-3",
}


class CompletionPopup(QListWidget):
    """List of suggestions under the cursor of a CodeEditor, which keeps the focus."""

    WIDTH = 380
    VISIBLE_ROWS = 9
    MOVES = (Qt.Key.Key_Up, Qt.Key.Key_Down, Qt.Key.Key_PageUp, Qt.Key.Key_PageDown)
    LEAVES = (Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Home, Qt.Key.Key_End)

    def __init__(self, editor: CodeEditor):
        super().__init__(editor)
        self.editor = editor
        self._typed = ""
        self.setObjectName("CompletionPopup")
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setItemDelegate(DetailDelegate(self))
        self.setUniformItemSizes(True)
        self.setIconSize(QSize(16, 16))
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.itemClicked.connect(self._accept)
        self.hide()
        editor.selectionChanged.connect(self._hide_for_selection)
        editor.installEventFilter(self)
        editor.viewport().installEventFilter(self)

    def show_items(self, items: list[CompletionItem], typed: str):
        """Offer suggestions that would replace the text typed just before the cursor."""
        self._typed = typed
        self.clear()
        for item in items:
            row = QListWidgetItem(themed_icon(ICONS[item.kind], "muted"), item.label, self)
            row.setData(ITEM_ROLE, item)
            row.setData(DETAIL_ROLE, item.detail)
        if not items or not self.editor.hasFocus():
            self.hide()
            return
        self.setCurrentRow(0)
        self._place()
        self.show()
        self.raise_()

    def _place(self):
        """Put the list below the current line, or above it if there is no room."""
        window = self.editor.window()
        if self.parent() is not window:
            self.setParent(window)  # so the edge of the editor doesn't cut it off
        rows = min(self.count(), self.VISIBLE_ROWS)
        self.resize(self.WIDTH, rows * self.sizeHintForRow(0) + 2 * self.frameWidth() + 8)

        line = self.editor.cursorRect()
        viewport = self.editor.viewport()
        below = viewport.mapTo(window, line.bottomLeft() + QPoint(0, 4))
        above = viewport.mapTo(window, line.topLeft()) - QPoint(0, self.height() + 4)
        spot = below if below.y() + self.height() <= window.height() else above
        spot.setX(max(0, min(spot.x(), window.width() - self.width())))
        self.move(spot)

    def _hide_for_selection(self):
        if self.editor.textCursor().hasSelection():
            self.hide()

    def _accept(self, row: QListWidgetItem):
        text = row.data(ITEM_ROLE).insert_text
        cursor = self.editor.textCursor()
        cursor.movePosition(
            QTextCursor.MoveOperation.PreviousCharacter,
            QTextCursor.MoveMode.KeepAnchor,
            qt_length(self._typed),
        )
        after = self.editor.neighbours()[1]
        cursor.beginEditBlock()
        cursor.insertText(text)
        if self._typed.startswith('"') and after == '"':
            cursor.deleteChar()  # the closing quote that was added while typing
        if text.endswith("("):
            cursor.insertText(")")
            cursor.movePosition(QTextCursor.MoveOperation.PreviousCharacter)
        cursor.endEditBlock()
        self.editor.setTextCursor(cursor)
        self.hide()

    def eventFilter(self, watched, event) -> bool:
        if not self.isVisible():
            return False
        if event.type() in (QEvent.Type.FocusOut, QEvent.Type.MouseButtonPress, QEvent.Type.Hide):
            self.hide()
        elif event.type() == QEvent.Type.Wheel:
            self.hide()
        elif event.type() == QEvent.Type.KeyPress:
            return self._handle_key(event)
        return False

    def _handle_key(self, event) -> bool:
        """React to a key pressed in the editor. True keeps it from the editor."""
        key = event.key()
        if key == Qt.Key.Key_Escape:
            self.hide()
            return True
        if key in self.MOVES:
            step = 1 if key in (Qt.Key.Key_Up, Qt.Key.Key_Down) else self.VISIBLE_ROWS - 1
            step = step if key in (Qt.Key.Key_Down, Qt.Key.Key_PageDown) else -step
            row = self.currentRow() + step
            if abs(step) == 1:
                row %= self.count()
            self.setCurrentRow(max(0, min(row, self.count() - 1)))
            return True
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Tab):
            is_written = (
                self.currentItem().data(ITEM_ROLE).insert_text.lower() == self._typed.lower()
            )
            if event.modifiers() & Qt.KeyboardModifier.ControlModifier or (
                is_written and key != Qt.Key.Key_Tab
            ):
                self.hide()  # nothing to complete: let Enter do its usual work
                return False
            self._accept(self.currentItem())
            return True
        if key in self.LEAVES:
            self.hide()
        return False
