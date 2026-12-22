from PyQt6.QtWidgets import QHBoxLayout, QLabel

from models.import_item import ImportItem
from views.check_list import CheckList, CheckOption
from views.frameless_dialog import FramelessDialog
from views.icons import IconButton


class ImportDialog(FramelessDialog):
    """Lets the user pick which files, and which sheets of Excel files, to import."""

    MAX_ROWS = 12

    def __init__(self, name: str, items: list[ImportItem], parent=None):
        super().__init__("Choose What to Import", parent)
        self.setFixedWidth(560)

        title = QLabel(name)
        title.setObjectName("SectionTitle")
        title.setWordWrap(True)
        self.body.addWidget(title)
        prompt = QLabel("Every file or Excel sheet that is ticked becomes a table.")
        prompt.setObjectName("MutedText")
        prompt.setWordWrap(True)
        self.body.addWidget(prompt)

        self.check_list = CheckList(
            [CheckOption(item, item.label, item.detail, True) for item in items], self.MAX_ROWS
        )
        self.check_list.list.setAccessibleName("Files and sheets")
        self.check_list.changed.connect(self._update_import_button)
        self.body.addWidget(self.check_list)

        buttons = QHBoxLayout()
        buttons.addStretch()
        cancel = IconButton("x", "Close without importing anything", "Cancel")
        cancel.setAutoDefault(False)
        cancel.clicked.connect(self.reject)
        self.btn_import = IconButton("import", "Import what is ticked", "Import", primary=True)
        self.btn_import.setDefault(True)
        self.btn_import.clicked.connect(self.accept)
        buttons.addWidget(cancel)
        buttons.addWidget(self.btn_import)
        self.body.addSpacing(6)
        self.body.addLayout(buttons)

    def items(self) -> list[ImportItem]:
        """What is ticked."""
        return self.check_list.values()

    def _update_import_button(self):
        self.btn_import.setEnabled(bool(self.items()))
