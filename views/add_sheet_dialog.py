from PyQt6.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
)


class AddSheetDialog(QDialog):
    def __init__(self, existing_names: list[str], default_name: str = "", parent=None):
        super().__init__(parent)
        self.setWindowTitle("Save as New Sheet")
        self.setFixedWidth(360)
        self.existing_names = set(existing_names)
        self.sheet_name: str | None = None
        self._build_ui(default_name)

    def _build_ui(self, default_name: str):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)

        lbl = QLabel("Enter a name for the new sheet:")
        lbl.setObjectName("SectionTitle")
        layout.addWidget(lbl)

        self.name_input = QLineEdit(default_name)
        self.name_input.setPlaceholderText("e.g. filtered_orders")
        self.name_input.selectAll()
        self.name_input.returnPressed.connect(self._confirm)
        layout.addWidget(self.name_input)

        self.error_label = QLabel("")
        self.error_label.setStyleSheet("color: #f38ba8; font-size: 12px;")
        self.error_label.hide()
        layout.addWidget(self.error_label)

        btn_row = QHBoxLayout()
        btn_row.addStretch()

        btn_cancel = QPushButton("Cancel")
        btn_cancel.clicked.connect(self.reject)

        btn_save = QPushButton("Save Sheet")
        btn_save.setObjectName("PrimaryButton")
        btn_save.clicked.connect(self._confirm)

        btn_row.addWidget(btn_cancel)
        btn_row.addWidget(btn_save)
        layout.addLayout(btn_row)

    def _confirm(self):
        name = self.name_input.text().strip()
        if not name:
            self.error_label.setText("Sheet name cannot be empty.")
            self.error_label.show()
            return
        if name in self.existing_names:
            self.error_label.setText(f'"{name}" already exists. Pick another name.')
            self.error_label.show()
            return

        self.sheet_name = name
        self.accept()