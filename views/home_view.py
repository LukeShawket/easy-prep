from pathlib import Path
from PyQt6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QFrame,
    QFileDialog,
)
from PyQt6.QtCore import Qt, pyqtSignal


class DropZoneFrame(QFrame):
    file_dropped = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("DropZone")
        self.setAcceptDrops(True)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
            self.setProperty("dragging", True)
            self.style().unpolish(self)
            self.style().polish(self)
        else:
            event.ignore()

    def dragLeaveEvent(self, event):
        self.setProperty("dragging", False)
        self.style().unpolish(self)
        self.style().polish(self)

    def dropEvent(self, event):
        self.setProperty("dragging", False)
        self.style().unpolish(self)
        self.style().polish(self)

        urls = event.mimeData().urls()
        if urls:
            local_path = urls[0].toLocalFile()
            if local_path:
                self.file_dropped.emit(local_path)


class HomeView(QWidget):
    file_selected = pyqtSignal(str)
    folder_selected = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._build_ui()

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(48, 32, 48, 32)
        root.setSpacing(24)

        # Hero
        hero = QVBoxLayout()
        hero.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hero.setSpacing(6)

        title = QLabel("Easy Prep")
        title.setObjectName("HeroTitle")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)

        subtitle = QLabel("Import CSV, Excel, Parquet, JSON, or text files to begin.")
        subtitle.setObjectName("MutedText")
        subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)

        hero.addWidget(title)
        hero.addWidget(subtitle)
        root.addLayout(hero)

        # Drop Zone
        self.drop_zone = DropZoneFrame()
        self.drop_zone.file_dropped.connect(self.file_selected.emit)

        dz_layout = QVBoxLayout(self.drop_zone)
        dz_layout.setContentsMargins(32, 40, 32, 40)
        dz_layout.setSpacing(10)
        dz_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        icon_label = QLabel("📄")
        icon_label.setStyleSheet("font-size: 38px; background: transparent;")
        icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        dz_title = QLabel("Drop files or a folder here")
        dz_title.setStyleSheet("font-size: 18px; font-weight: 600; background: transparent;")
        dz_title.setAlignment(Qt.AlignmentFlag.AlignCenter)

        dz_hint = QLabel("CSV • XLSX • XLS • PARQUET • JSON • TXT")
        dz_hint.setObjectName("MutedText")
        dz_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        btn_row.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.btn_open_file = QPushButton("Open File")
        self.btn_open_file.setObjectName("PrimaryButton")
        self.btn_open_file.setMinimumWidth(160)
        self.btn_open_file.clicked.connect(self._browse_file)

        self.btn_open_folder = QPushButton("Open Folder")
        self.btn_open_folder.setMinimumWidth(160)
        self.btn_open_folder.clicked.connect(self._browse_folder)

        btn_row.addWidget(self.btn_open_file)
        btn_row.addWidget(self.btn_open_folder)

        dz_layout.addWidget(icon_label)
        dz_layout.addWidget(dz_title)
        dz_layout.addWidget(dz_hint)
        dz_layout.addSpacing(12)
        dz_layout.addLayout(btn_row)

        root.addWidget(self.drop_zone)

        # Bottom Section (Recent Files + Quick Actions)
        bottom = QHBoxLayout()
        bottom.setSpacing(20)

        bottom.addWidget(self._build_recent_files(), 1)
        bottom.addWidget(self._build_quick_actions(), 1)

        root.addLayout(bottom, 1)

    def _build_recent_files(self) -> QFrame:
        card = QFrame()
        card.setObjectName("Card")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)

        heading = QLabel("Recent Files")
        heading.setObjectName("SectionTitle")
        layout.addWidget(heading)

        # Placeholder rows (we'll wire real persistence later)
        self.recent_container = QVBoxLayout()
        self.recent_container.setSpacing(8)
        layout.addLayout(self.recent_container)

        placeholder = [
            ("inventory.xlsx", "Today"),
            ("parts_master.csv", "Yesterday"),
            ("pricing_update.xlsx", "2 days ago"),
        ]
        for filename, when in placeholder:
            row = QHBoxLayout()
            name_lbl = QLabel(f"📄 {filename}")
            date_lbl = QLabel(when)
            date_lbl.setObjectName("MutedText")
            row.addWidget(name_lbl)
            row.addStretch()
            row.addWidget(date_lbl)
            self.recent_container.addLayout(row)

        layout.addStretch()
        return card

    def _build_quick_actions(self) -> QFrame:
        card = QFrame()
        card.setObjectName("Card")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)

        heading = QLabel("Quick Actions")
        heading.setObjectName("SectionTitle")
        layout.addWidget(heading)

        actions = [
            ("🧹 Clean Data", "Remove blanks, whitespace, and duplicates"),
            ("🔀 Split Columns", "Delimiter-based column splitting"),
            ("💻 SQL Query", "Query loaded sheets locally with DuckDB"),
        ]
        for title_text, desc_text in actions:
            item = QVBoxLayout()
            item.setSpacing(2)
            t = QLabel(title_text)
            t.setStyleSheet("font-weight: 600;")
            d = QLabel(desc_text)
            d.setObjectName("MutedText")
            item.addWidget(t)
            item.addWidget(d)
            layout.addLayout(item)

        layout.addStretch()
        return card

    def _browse_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Open Data File",
            str(Path.home() / "Downloads"),
            "Data Files (*.csv *.xlsx *.xls *.parquet *.pq *.json *.txt);;All Files (*)",
        )
        if path:
            self.file_selected.emit(path)

    def _browse_folder(self):
        folder = QFileDialog.getExistingDirectory(
            self,
            "Open Folder",
            str(Path.home() / "Downloads"),
        )
        if folder:
            self.folder_selected.emit(folder)