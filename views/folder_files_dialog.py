from PyQt6.QtWidgets import QHBoxLayout, QLabel

from models.data_file import DataFile
from views.check_list import CheckList, CheckOption
from views.frameless_dialog import FramelessDialog
from views.icons import IconButton


class FolderFilesDialog(FramelessDialog):
    """Lets the user pick which data files of a folder to import."""

    MAX_ROWS = 12

    def __init__(self, folder_name: str, files: list[DataFile], parent=None):
        super().__init__("Import Folder", parent)
        self.setFixedWidth(520)

        title = QLabel(folder_name)
        title.setObjectName("SectionTitle")
        title.setWordWrap(True)
        self.body.addWidget(title)
        prompt = QLabel("Choose the files to import. Each file or Excel sheet becomes a table.")
        prompt.setObjectName("MutedText")
        prompt.setWordWrap(True)
        self.body.addWidget(prompt)

        self.check_list = CheckList(
            [CheckOption(file.path, file.name, file.size_text, True) for file in files],
            self.MAX_ROWS,
        )
        self.check_list.list.setAccessibleName("Files in the folder")
        self.check_list.changed.connect(self._update_import_button)
        self.body.addWidget(self.check_list)

        buttons = QHBoxLayout()
        buttons.addStretch()
        cancel = IconButton("x", "Close without importing anything", "Cancel")
        cancel.setAutoDefault(False)
        cancel.clicked.connect(self.reject)
        self.btn_import = IconButton("import", "Import the ticked files", "Import", primary=True)
        self.btn_import.setDefault(True)
        self.btn_import.clicked.connect(self.accept)
        buttons.addWidget(cancel)
        buttons.addWidget(self.btn_import)
        self.body.addSpacing(6)
        self.body.addLayout(buttons)

    def paths(self) -> list[str]:
        """The files that are ticked."""
        return self.check_list.values()

    def _update_import_button(self):
        self.btn_import.setEnabled(bool(self.paths()))
