from pathlib import Path
from PyQt6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QFrame,
    QScrollArea,
)
from PyQt6.QtCore import Qt, pyqtSignal

from models.brand import APP_NAME
from views.icons import IconButton, IconLabel
from views.row_button import RowButton
from views.usage_report import UsageReport


class HomeView(QWidget):
    open_file_requested = pyqtSignal()
    open_folder_requested = pyqtSignal()
    recent_selected = pyqtSignal(str)
    server_selected = pyqtSignal(str)  # id of a connection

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

        title = QLabel(APP_NAME)
        title.setObjectName("HeroTitle")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)

        subtitle = QLabel("Import CSV, Excel, Parquet, JSON, or text files to begin.")
        subtitle.setObjectName("MutedText")
        subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)

        hero.addWidget(title)
        hero.addWidget(subtitle)
        root.addLayout(hero)

        # Drop Zone
        self.drop_zone = QFrame()
        self.drop_zone.setObjectName("DropZone")

        dz_layout = QVBoxLayout(self.drop_zone)
        dz_layout.setContentsMargins(32, 40, 32, 40)
        dz_layout.setSpacing(10)
        dz_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        icon_label = IconLabel("file-text", size=44)
        icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        dz_title = QLabel("Drop files or a folder here")
        dz_title.setObjectName("DropTitle")
        dz_title.setAlignment(Qt.AlignmentFlag.AlignCenter)

        dz_hint = QLabel("CSV • XLSX • XLS • PARQUET • JSON • TXT")
        dz_hint.setObjectName("MutedText")
        dz_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        btn_row.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.btn_open_file = IconButton(
            "file-text", "Open a data file or database", "Open File", primary=True
        )
        self.btn_open_file.setMinimumWidth(160)
        self.btn_open_file.clicked.connect(lambda: self.open_file_requested.emit())

        self.btn_open_folder = IconButton(
            "folder-open", "Choose data files from a folder", "Open Folder"
        )
        self.btn_open_folder.setMinimumWidth(160)
        self.btn_open_folder.clicked.connect(lambda: self.open_folder_requested.emit())

        btn_row.addWidget(self.btn_open_file)
        btn_row.addWidget(self.btn_open_folder)

        dz_layout.addWidget(icon_label)
        dz_layout.addWidget(dz_title)
        dz_layout.addWidget(dz_hint)
        dz_layout.addSpacing(12)
        dz_layout.addLayout(btn_row)

        root.addWidget(self.drop_zone)

        # Bottom Section (Recently Opened + Usage Report)
        bottom = QHBoxLayout()
        bottom.setSpacing(20)

        bottom.addWidget(self._build_recent(), 1)
        bottom.addWidget(self._build_usage_report(), 1)

        root.addLayout(bottom, 1)

    def set_dragging(self, is_dragging: bool):
        """Light up the drop area while files are held over the window."""
        self.drop_zone.setProperty("dragging", is_dragging)
        self.drop_zone.style().unpolish(self.drop_zone)
        self.drop_zone.style().polish(self.drop_zone)

    def show_recent(self, recent: list[tuple[str, str]], servers: list[tuple[str, str, str, str]]):
        """List the files, folders and databases that were opened last, and when that was.

        Below them come the saved servers, as (id, name, address, kind of database).
        """
        while (item := self._recent_rows.takeAt(0)) is not None:
            item.widget().hide()
            item.widget().deleteLater()  # later, as one of them may just have been clicked

        for path, opened in recent:
            target = Path(path)
            row = RowButton(
                self._recent_icon(target),
                target.name or path,
                str(target.parent),
                f"Open {path}",
                trailing=opened,
            )
            row.clicked.connect(lambda _, chosen=path: self.recent_selected.emit(chosen))
            self._recent_rows.addWidget(row)
        for connection_id, name, address, kind in servers:
            row = RowButton("plug", name, address, f"Connect to {name}", trailing=kind)
            row.clicked.connect(lambda _, chosen=connection_id: self.server_selected.emit(chosen))
            self._recent_rows.addWidget(row)
        self._no_recent.setVisible(not (recent or servers))
        self._recent_scroll.setVisible(bool(recent or servers))

    @staticmethod
    def _recent_icon(path: Path) -> str:
        if path.suffix.lower() == ".duckdb":
            return "database"
        return "file-text" if path.suffix else "folder"

    def _build_recent(self) -> QFrame:
        card, layout = self._build_card("Recently Opened")

        self._no_recent = QLabel("Files, databases and servers you open will be listed here.")
        self._no_recent.setObjectName("MutedText")
        self._no_recent.setWordWrap(True)
        self._no_recent.setContentsMargins(10, 0, 10, 0)
        layout.addWidget(self._no_recent)

        container = QWidget()
        container.setObjectName("FormContainer")
        column = QVBoxLayout(container)
        column.setContentsMargins(0, 0, 0, 0)
        self._recent_rows = QVBoxLayout()
        self._recent_rows.setSpacing(2)
        column.addLayout(self._recent_rows)
        column.addStretch()

        self._recent_scroll = QScrollArea()
        self._recent_scroll.setObjectName("FormScroll")
        self._recent_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._recent_scroll.setWidgetResizable(True)
        self._recent_scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self._recent_scroll.setWidget(container)
        layout.addWidget(self._recent_scroll, 1)
        layout.addStretch()
        return card

    def _build_usage_report(self) -> QFrame:
        card, layout = self._build_card("Usage Report")
        self.usage_report = UsageReport()
        layout.addWidget(self.usage_report, 1)
        return card

    @staticmethod
    def _build_card(title: str) -> tuple[QFrame, QVBoxLayout]:
        card = QFrame()
        card.setObjectName("Card")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(12, 14, 12, 12)
        layout.setSpacing(4)

        heading = QLabel(title)
        heading.setObjectName("SectionTitle")
        heading.setContentsMargins(10, 0, 0, 4)
        layout.addWidget(heading)
        return card, layout
