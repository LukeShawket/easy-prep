from pathlib import Path
from PyQt6.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QComboBox,
    QCheckBox,
    QPushButton,
    QFileDialog,
)

from services.export import Exporter


class ExportDialog(QDialog):
    FORMATS = {
        "Excel Workbook (.xlsx)": "xlsx",
        "CSV (Comma Delimited) (.csv)": "csv",
        "Parquet (.parquet)": "parquet",
        "Text (.txt)": "txt",
        "JSON (.json)": "json",
    }

    def __init__(self, df, default_name: str = "export", default_dir: str = "", parent=None):
        super().__init__(parent)
        self.setWindowTitle("Export Data")
        self.setFixedWidth(420)
        self.df = df
        self.exported_path: str | None = None
        self._default_dir = default_dir or str(Path.home() / "Downloads")
        self._build_ui(default_name)

    def _build_ui(self, default_name: str):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)

        summary = QLabel(f"Export current view ({len(self.df):,} rows × {len(self.df.columns)} cols)")
        summary.setObjectName("SectionTitle")
        layout.addWidget(summary)

        # File name
        layout.addWidget(QLabel("File Name"))
        self.name_input = QLineEdit(default_name)
        layout.addWidget(self.name_input)

        # Format
        layout.addWidget(QLabel("Format"))
        self.format_combo = QComboBox()
        self.format_combo.addItems(list(self.FORMATS.keys()))
        layout.addWidget(self.format_combo)

        # Options
        self.chk_header = QCheckBox("Include Column Headers")
        self.chk_header.setChecked(True)
        self.chk_index = QCheckBox("Include Row Index")
        self.chk_index.setChecked(False)
        layout.addWidget(self.chk_header)
        layout.addWidget(self.chk_index)

        # Destination folder
        layout.addWidget(QLabel("Destination Folder"))
        dest_row = QHBoxLayout()
        self.dest_input = QLineEdit(self._default_dir)
        btn_browse = QPushButton("Browse...")
        btn_browse.clicked.connect(self._browse_folder)
        dest_row.addWidget(self.dest_input, 1)
        dest_row.addWidget(btn_browse)
        layout.addLayout(dest_row)

        # Error label
        self.error_label = QLabel("")
        self.error_label.setStyleSheet("color: #f38ba8; font-size: 12px;")
        self.error_label.hide()
        layout.addWidget(self.error_label)

        # Buttons
        btn_row = QHBoxLayout()
        btn_row.addStretch()
        btn_cancel = QPushButton("Cancel")
        btn_cancel.clicked.connect(self.reject)
        btn_export = QPushButton("Export")
        btn_export.setObjectName("PrimaryButton")
        btn_export.clicked.connect(self._do_export)
        btn_row.addWidget(btn_cancel)
        btn_row.addWidget(btn_export)
        layout.addLayout(btn_row)

    def _browse_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Select Export Folder", self.dest_input.text())
        if folder:
            self.dest_input.setText(folder)

    def _do_export(self):
        file_name = self.name_input.text().strip()
        folder_path = self.dest_input.text().strip()

        if not file_name or not folder_path:
            self.error_label.setText("File name and destination folder are required.")
            self.error_label.show()
            return

        schema = {
            "file_name": file_name,
            "format": self.FORMATS[self.format_combo.currentText()],
            "include_header": self.chk_header.isChecked(),
            "include_index": self.chk_index.isChecked(),
            "folder_path": folder_path,
        }

        try:
            out_path = Exporter.export(self.df, schema)
            self.exported_path = str(out_path)
            self.accept()
        except Exception as e:
            self.error_label.setText(f"Export failed: {e}")
            self.error_label.show()