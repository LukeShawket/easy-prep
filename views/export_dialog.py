from collections.abc import Callable
from pathlib import Path

from PyQt6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QRadioButton,
)

from models.export_request import ExportRequest
from views.confirm_dialog import ConfirmDialog
from views.frameless_dialog import FramelessDialog
from views.icons import IconButton


class ExportDialog(FramelessDialog):
    """Asks what to export and where to. After it is accepted, the answer is in `request`.

    `find_existing` returns the files that a request would replace, and raises
    ValueError if the request can't be used.
    """

    FORMATS = {
        "Excel Workbook (.xlsx)": "xlsx",
        "CSV (Comma Delimited) (.csv)": "csv",
        "Parquet (.parquet)": "parquet",
        "Text (.txt)": "txt",
        "JSON (.json)": "json",
    }
    TITLE = "Export Data"

    def __init__(
        self,
        table_label: str,
        table_name: str,
        database_name: str,
        table_count: int,
        find_existing: Callable[[ExportRequest], list[Path]],
        parent=None,
    ):
        """An empty table_label means that no table with rows is selected."""
        super().__init__(self.TITLE, parent)
        self.setFixedWidth(460)
        self.request: ExportRequest | None = None
        self._find_existing = find_existing
        self._default_names = {False: table_name, True: database_name}

        self._add_scope(table_label, database_name, table_count)
        self._add_format()
        self._add_target()
        self._add_buttons()
        self._on_scope_changed()

    # --- Building the form ---

    def _add_heading(self, text: str) -> QLabel:
        heading = QLabel(text)
        heading.setObjectName("SectionTitle")
        self.body.addWidget(heading)
        return heading

    def _add_scope(self, table_label: str, database_name: str, table_count: int):
        self.scope_heading = self._add_heading("What to export")
        self.radio_table = QRadioButton(f"Selected table: {table_label or 'none with rows'}")
        self.radio_table.setEnabled(bool(table_label))
        tables = "1 table" if table_count == 1 else f"{table_count:,} tables"
        self.radio_database = QRadioButton(f"Whole database: {database_name} ({tables})")
        self.radio_database.setEnabled(table_count > 0)
        self._add_choice(self.radio_table, self.radio_database, is_first=bool(table_label))
        self.radio_database.toggled.connect(self._on_scope_changed)

    def _add_choice(self, first: QRadioButton, second: QRadioButton, is_first: bool):
        """Two options of which one is chosen."""
        group = QButtonGroup(self)
        for button in (first, second):
            group.addButton(button)
            self.body.addWidget(button)
        (first if is_first else second).setChecked(True)

    def _add_format(self):
        self._add_heading("Format")
        self.format_combo = QComboBox()
        self.format_combo.setAccessibleName("Format")
        for label, extension in self.FORMATS.items():
            self.format_combo.addItem(label, extension)
        self.format_combo.currentIndexChanged.connect(self._on_format_changed)
        self.body.addWidget(self.format_combo)

        self.files_heading = self._add_heading("Files")
        self.radio_one_file = QRadioButton()
        self.radio_many_files = QRadioButton("One file per table, in a new folder")
        self._add_choice(self.radio_one_file, self.radio_many_files, is_first=True)
        self.radio_one_file.toggled.connect(self._update_name_label)

        self.chk_header = QCheckBox("Include Column Headers")
        self.chk_header.setChecked(True)
        self.chk_index = QCheckBox("Include Row Index")
        self.body.addWidget(self.chk_header)
        self.body.addWidget(self.chk_index)

    def _add_target(self):
        self.name_label = QLabel()
        self.body.addWidget(self.name_label)
        self.name_input = QLineEdit()
        self.body.addWidget(self.name_input)

        self.body.addWidget(QLabel("Destination Folder"))
        self.dest_input = QLineEdit(str(Path.home() / "Downloads"))
        self.dest_input.setAccessibleName("Destination Folder")
        browse = IconButton("folder-open", "Choose the folder to export to", "Browse...")
        browse.setAutoDefault(False)
        browse.clicked.connect(self._browse_folder)
        row = QHBoxLayout()
        row.addWidget(self.dest_input, 1)
        row.addWidget(browse)
        self.body.addLayout(row)

    def _add_buttons(self):
        self.error_label = QLabel()
        self.error_label.setObjectName("ErrorText")
        self.error_label.setWordWrap(True)
        self.error_label.hide()
        self.body.addWidget(self.error_label)

        cancel = IconButton("x", "Close without exporting", "Cancel")
        cancel.setAutoDefault(False)
        cancel.clicked.connect(self.reject)
        self.btn_export = IconButton("file-output", "Export the data", "Export", primary=True)
        self.btn_export.setDefault(True)
        self.btn_export.clicked.connect(self._confirm)
        buttons = QHBoxLayout()
        buttons.addStretch()
        buttons.addWidget(cancel)
        buttons.addWidget(self.btn_export)
        self.body.addLayout(buttons)

    # --- Keeping the options in step ---

    def _on_scope_changed(self):
        whole_database = self.radio_database.isChecked()
        if self.name_input.text() in ("", *self._default_names.values()):
            self.name_input.setText(self._default_names[whole_database])
        for widget in (self.files_heading, self.radio_one_file, self.radio_many_files):
            widget.setVisible(whole_database)
        self._on_format_changed()
        self.adjustSize()

    def _on_format_changed(self):
        extension = self.format_combo.currentData()
        can_share = extension in ExportRequest.MULTI_TABLE_FORMATS
        self.radio_one_file.setText(
            "All tables in one file, one sheet per table"
            if extension == "xlsx"
            else "All tables in one file" + ("" if can_share else " (only Excel and JSON)")
        )
        self.radio_one_file.setEnabled(can_share)
        if not can_share:
            self.radio_many_files.setChecked(True)
        has_layout = extension != "json"  # JSON always names every value
        self.chk_header.setEnabled(has_layout and extension != "parquet")
        self.chk_index.setEnabled(has_layout)
        self._update_name_label()

    def _update_name_label(self):
        self.name_label.setText("File Name" if self._is_one_file() else "New Folder Name")
        self.name_input.setAccessibleName(self.name_label.text())

    def _is_one_file(self) -> bool:
        return not self.radio_database.isChecked() or self.radio_one_file.isChecked()

    def _browse_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Select Export Folder", self.dest_input.text())
        if folder:
            self.dest_input.setText(folder)

    # --- Finishing ---

    def _confirm(self):
        folder = self.dest_input.text().strip()
        if not folder:
            self._show_error("Choose a destination folder.")
            return
        request = ExportRequest(
            name=self.name_input.text().strip(),
            folder=Path(folder),
            format=self.format_combo.currentData(),
            whole_database=self.radio_database.isChecked(),
            one_file=self._is_one_file(),
            include_header=self.chk_header.isChecked(),
            include_index=self.chk_index.isChecked(),
        )
        try:
            existing = self._find_existing(request)
        except (ValueError, OSError) as e:
            self._show_error(str(e))
            return
        if existing and not self._may_replace(existing):
            return
        self.request = request
        self.accept()

    def _may_replace(self, existing: list[Path]) -> bool:
        what = f'"{existing[0].name}"' if len(existing) == 1 else f"{len(existing)} files"
        return ConfirmDialog.ask(
            self,
            "Replace Files",
            f"This replaces {what} already in {existing[0].parent}.",
            "Replace",
        )

    def _show_error(self, message: str):
        self.error_label.setText(message)
        self.error_label.show()


class TableExportDialog(ExportDialog):
    """Asks how to export one table, which is chosen already."""

    FORMATS = {
        label: extension for label, extension in ExportDialog.FORMATS.items() if extension != "txt"
    }
    TITLE = "Export Table"

    def __init__(
        self,
        table_name: str,
        file_name: str,
        find_existing: Callable[[ExportRequest], list[Path]],
        parent=None,
    ):
        super().__init__(table_name, file_name, "", 0, find_existing, parent)
        self.chk_index.hide()
        self.adjustSize()

    def _add_scope(self, table_label: str, database_name: str, table_count: int):
        super()._add_scope(table_label, database_name, table_count)
        self.scope_heading.setText(f"Table: {table_label}")
        self.radio_table.hide()
        self.radio_database.hide()
