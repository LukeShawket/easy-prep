from collections.abc import Callable

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QFileDialog, QFrame, QHBoxLayout, QLabel, QScrollArea, QVBoxLayout, QWidget

from models.plugin_changes import PluginChanges, PluginDraft, PluginRow
from views.confirm_dialog import ConfirmDialog
from views.elided_label import ElidedLabel
from views.frameless_dialog import FramelessDialog
from views.icons import IconButton, IconLabel


class _PluginRowWidget(QWidget):
    """One tool: its name, what will happen to it, and its buttons at the right end."""

    HEIGHT = 40

    def __init__(self, row: PluginRow, on_hide: Callable, on_drop: Callable):
        super().__init__()
        self.row = row
        self.setObjectName("FormInput")
        self.setFixedHeight(self.HEIGHT)
        is_active = not (row.is_hidden or row.is_dropped)

        self.title = QLabel(row.name)
        self.title.setTextFormat(Qt.TextFormat.PlainText)
        self.title.setObjectName("ItemTitle" if is_active else "MutedText")
        if row.is_dropped:
            font = self.title.font()
            font.setStrikeOut(True)
            self.title.setFont(font)
        self.detail = ElidedLabel(self._detail(row))
        self.detail.setObjectName("MutedText")

        # Both columns have a fixed place, so that the eyes are below each other
        self.btn_hide = IconButton(
            "eye-off" if row.is_hidden else "eye",
            f"Show {row.name} in the Actions menu"
            if row.is_hidden
            else f"Hide {row.name} from the Actions menu",
        )
        self.btn_hide.setEnabled(not row.is_dropped)
        self.btn_hide.clicked.connect(lambda: on_hide(row))
        self.btn_drop = None
        if row.can_drop:
            self.btn_drop = IconButton(
                "undo-2" if row.is_dropped else "minus",
                f"Keep {row.name}" if row.is_dropped else f"Remove {row.name} from the app",
            )
            self.btn_drop.clicked.connect(lambda: on_drop(row))

        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 0, 6, 0)
        layout.setSpacing(8)
        layout.addWidget(IconLabel("zap" if row.is_built_in else "file-code"))
        layout.addWidget(self.title)
        layout.addWidget(self.detail, 1)
        for button in (self.btn_hide, self.btn_drop):
            if button is None:
                layout.addSpacing(30 + layout.spacing())
                continue
            button.setObjectName("IconButton")
            button.setFixedSize(30, 28)
            button.setAutoDefault(False)
            layout.addWidget(button)

    @staticmethod
    def _detail(row: PluginRow) -> str:
        if row.is_dropped:
            return "Will be removed"
        if row.source:
            return "Will be added" if row.is_new else "Will be replaced by the file you picked"
        return "Hidden" if row.is_hidden else row.description


class PluginsWindow(FramelessDialog):
    """Shows, hides, adds and drops tools. After Apply, what to do is in `changes`.

    Until then nothing happens, and closing the window forgets it.
    `inspect` takes a picked file and returns its key and name, or raises ValueError.
    """

    MAX_LIST_HEIGHT = 440

    def __init__(
        self,
        rows: list[PluginRow],
        inspect: Callable[[str], tuple[str, str]],
        start_dir: str = "",
        parent=None,
    ):
        super().__init__("Plugins Management", parent)
        self.setFixedWidth(620)
        self.changes: PluginChanges | None = None
        self._draft = PluginDraft(rows)
        self._inspect = inspect
        self._start_dir = start_dir

        intro = QLabel(
            "Plugins are the tools in the Actions menu. Hidden ones stay in the app, but are "
            "left out of the menu. Only add files you trust: they can do anything Python can."
        )
        intro.setObjectName("MutedText")
        intro.setWordWrap(True)
        self.body.addWidget(intro)

        self.list = QVBoxLayout()
        self.list.setContentsMargins(4, 4, 4, 4)
        self.list.setSpacing(0)
        content = QWidget()
        content.setObjectName("FormContainer")
        content.setLayout(self.list)
        self.scroll = QScrollArea()
        self.scroll.setObjectName("FormScroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setWidget(content)
        card = QFrame()
        card.setObjectName("Card")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(4, 4, 4, 4)
        card_layout.addWidget(self.scroll)
        self.body.addWidget(card)

        self.error = QLabel()
        self.error.setObjectName("ErrorText")
        self.error.setTextFormat(Qt.TextFormat.PlainText)
        self.error.setWordWrap(True)
        self.error.hide()
        self.body.addWidget(self.error)

        self.btn_add = IconButton("plus", "Pick Python files to add as tools", "Add Plugin")
        self.btn_add.setAutoDefault(False)
        self.btn_add.clicked.connect(self.pick_files)
        self.btn_cancel = IconButton("x", "Close without changing anything", "Cancel")
        self.btn_cancel.setAutoDefault(False)
        self.btn_cancel.clicked.connect(self.reject)
        self.btn_apply = IconButton("check", "Make these changes", "Apply", primary=True)
        self.btn_apply.setDefault(True)
        self.btn_apply.clicked.connect(self._apply)
        buttons = QHBoxLayout()
        buttons.addWidget(self.btn_add)
        buttons.addStretch()
        buttons.addWidget(self.btn_cancel)
        buttons.addWidget(self.btn_apply)
        self.body.addSpacing(4)
        self.body.addLayout(buttons)
        self._show_rows()

    # --- The list ---

    def row_widgets(self) -> list[_PluginRowWidget]:
        widgets = (self.list.itemAt(i).widget() for i in range(self.list.count()))
        return [widget for widget in widgets if isinstance(widget, _PluginRowWidget)]

    def _show_rows(self):
        position = self.scroll.verticalScrollBar().value()
        while self.list.count():
            widget = self.list.takeAt(0).widget()
            if widget is not None:
                widget.hide()
                widget.deleteLater()
        groups = (
            ("Your plugins", [row for row in self._draft.rows if not row.is_built_in]),
            ("Built-in", [row for row in self._draft.rows if row.is_built_in]),
        )
        height = 8
        for title, rows in groups:
            heading = QLabel(title)
            heading.setObjectName("SectionTitle")
            heading.setFixedHeight(32)
            heading.setIndent(10)
            self.list.addWidget(heading)
            height += 32
            for row in rows:
                self.list.addWidget(_PluginRowWidget(row, self._toggle_hidden, self._toggle_dropped))
                height += _PluginRowWidget.HEIGHT
            if not rows:
                empty = QLabel("None yet. Add a Python file to make it a tool.")
                empty.setObjectName("MutedText")
                empty.setFixedHeight(_PluginRowWidget.HEIGHT)
                empty.setIndent(10)
                self.list.addWidget(empty)
                height += _PluginRowWidget.HEIGHT
        self.list.addStretch()
        self.scroll.setFixedHeight(min(height, self.MAX_LIST_HEIGHT))
        self.scroll.verticalScrollBar().setValue(position)
        self.btn_apply.setEnabled(self._draft.is_changed)

    def _toggle_hidden(self, row: PluginRow):
        self._draft.toggle_hidden(row)
        self._show_rows()

    def _toggle_dropped(self, row: PluginRow):
        self._draft.toggle_dropped(row)
        self._show_rows()

    # --- Adding ---

    def pick_files(self):
        paths, _ = QFileDialog.getOpenFileNames(
            self, "Add Plugins", self._start_dir, "Python Files (*.py)"
        )
        if paths:
            self._stage(paths)

    def _stage(self, paths: list[str]):
        problems = []
        for path in paths:
            try:
                key, name = self._inspect(path)
            except (OSError, ValueError) as e:
                problems.append(str(e))
                continue
            old = self._draft.find(key)
            if old is None or old.is_new or old.is_dropped or self._may_replace(old):
                self._draft.add(key, name, path)
        self.error.setText("\n".join(problems))
        self.error.setVisible(bool(problems))
        self._show_rows()

    def _may_replace(self, old: PluginRow) -> bool:
        return ConfirmDialog.ask(
            self,
            "Replace Plugin",
            f'The app already has {old.key}.py, which is the tool "{old.name}". '
            "Adding this file replaces that version once you apply the changes.",
            "Replace",
            "refresh-cw",
        )

    def _apply(self):
        self.changes = self._draft.changes()
        self.accept()
