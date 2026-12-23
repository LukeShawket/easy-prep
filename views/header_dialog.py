from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QHBoxLayout,
    QLabel,
    QRadioButton,
    QTableWidget,
    QTableWidgetItem,
)

from models.header_choice import DEMOTE, KEEP, PROMOTE, is_made_up, names_as_row, preview
from views.frameless_dialog import FramelessDialog
from views.icons import IconButton


class HeaderDialog(FramelessDialog):
    """Asks whether a table has a header row, and shows what each answer would make of it.

    After it is accepted, the answer is in `choice`.
    """

    def __init__(
        self,
        table: str,
        names: list[str],
        rows: list[list[str | None]],
        suggested: str | None = None,
        parent=None,
    ):
        super().__init__("Header Row", parent)
        self.setFixedWidth(620)
        self.table_name = table
        self._names, self._rows = names, rows

        question = QLabel(f'Does "{table}" have a header row with the column names?')
        question.setObjectName("ItemTitle")
        question.setTextFormat(Qt.TextFormat.PlainText)
        question.setWordWrap(True)
        self.body.addWidget(question)
        self._group = QButtonGroup(self)
        self.buttons: dict[str, QRadioButton] = {}
        for choice, text in (
            (KEEP, "Yes, and the column names are right"),
            (PROMOTE, "Yes, but it was read as the first row of data"),
            (DEMOTE, "No, the column names are really the first row of data"),
        ):
            button = QRadioButton(text)
            button.toggled.connect(self._show_preview)
            self._group.addButton(button)
            self.buttons[choice] = button
            self.body.addWidget(button)
        self.buttons[PROMOTE].setEnabled(bool(rows))
        self.buttons[DEMOTE].setEnabled(any(names_as_row(names)))

        caption = QLabel("This is what the table will look like:")
        caption.setObjectName("MutedText")
        self.table = QTableWidget()
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(28)
        self.table.setFixedHeight(200)
        self.body.addSpacing(4)
        self.body.addWidget(caption)
        self.body.addWidget(self.table)

        cancel = IconButton("x", "Close without changing anything", "Cancel")
        cancel.setAutoDefault(False)
        cancel.clicked.connect(self.reject)
        self.btn_ok = IconButton("check", "Confirm this answer", "Confirm", primary=True)
        self.btn_ok.setDefault(True)
        self.btn_ok.clicked.connect(self.accept)
        buttons = QHBoxLayout()
        buttons.addStretch()
        buttons.addWidget(cancel)
        buttons.addWidget(self.btn_ok)
        self.body.addLayout(buttons)

        # Names that were made up mean that no header was found
        if suggested is None and all(map(is_made_up, names)):
            suggested = PROMOTE
        is_possible = suggested is not None and self.buttons[suggested].isEnabled()
        self.buttons[suggested if is_possible else KEEP].setChecked(True)

    @property
    def choice(self) -> str:
        return next((c for c, button in self.buttons.items() if button.isChecked()), KEEP)

    def _show_preview(self, is_checked: bool):
        if not is_checked:  # the button that was switched off reports too
            return
        names, rows = preview(self._names, self._rows, self.choice)
        self.table.setColumnCount(len(names))
        self.table.setRowCount(len(rows))
        for column, name in enumerate(names):
            self.table.setHorizontalHeaderItem(column, QTableWidgetItem(name))
            for row, values in enumerate(rows):
                self.table.setItem(row, column, QTableWidgetItem(values[column] or ""))
