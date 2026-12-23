from collections.abc import Callable

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QSpinBox,
    QWidget,
)

from models.db_connection import DbConnection, split_password
from models.db_engine import ENGINES, Engine
from services.driver_info import DriverInfo
from views.icons import IconButton
from views.password_dialog import REMEMBER_TEXT, REMEMBER_TIP


class ConnectionForm(QWidget):
    """The details of a connection to fill in. Shows the fields that its kind of database has."""

    kind_changed = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.setObjectName("FormInput")
        self._id: str | None = None  # of the connection that is edited

        self.name = QLineEdit()
        self.name.setPlaceholderText("e.g. Shop database")
        self.kind = QComboBox()
        self.kind.setMaxVisibleItems(len(ENGINES))
        for kind, engine in ENGINES.items():
            self.kind.addItem(engine.label, kind)
        self.port = QSpinBox()
        self.port.setRange(1, 65535)
        self.port.setGroupSeparatorShown(False)
        self.host, self.database, self.user = QLineEdit(), QLineEdit(), QLineEdit()
        self.url, self.options, self.path = QLineEdit(), QLineEdit(), QLineEdit()
        self.password = QLineEdit()
        self.password.setEchoMode(QLineEdit.EchoMode.Password)
        self.url.editingFinished.connect(self._move_password)
        browse = IconButton("folder-open", "Browse for a database file", "Browse")
        browse.setAutoDefault(False)
        browse.clicked.connect(self._browse)
        file_row = QWidget()
        file_row.setObjectName("FormInput")
        file_layout = QHBoxLayout(file_row)
        file_layout.setContentsMargins(0, 0, 0, 0)
        file_layout.addWidget(self.path, 1)
        file_layout.addWidget(browse)

        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setHorizontalSpacing(14)
        self._grid.setVerticalSpacing(8)
        self._grid.setColumnStretch(1, 1)
        self._add_row("Name", self.name)
        self._add_row("Type", self.kind)
        self._rows: dict[str, tuple[QLabel, QWidget]] = {
            field: (self._add_row("", widget), widget)
            for field, widget in (
                ("path", file_row),
                ("url", self.url),
                ("host", self.host),
                ("port", self.port),
                ("database", self.database),
                ("user", self.user),
                ("password", self.password),
                ("options", self.options),
            )
        }
        self.remember = QCheckBox(REMEMBER_TEXT)
        self.remember.setToolTip(REMEMBER_TIP)
        self._grid.addWidget(self.remember, self._grid.rowCount(), 1)
        self._grid.addWidget(self._build_driver_hint(), self._grid.rowCount(), 0, 1, 2)
        self.kind.currentIndexChanged.connect(self._on_kind_changed)

    def _add_row(self, text: str, widget: QWidget) -> QLabel:
        label = QLabel(text)
        widget.setAccessibleName(text)
        row = self._grid.rowCount()
        self._grid.addWidget(label, row, 0)
        self._grid.addWidget(widget, row, 1)
        return label

    def _build_driver_hint(self) -> QWidget:
        """Says which driver is missing, and has the command that installs it."""
        self.driver_hint = QWidget()
        self.driver_hint.setObjectName("FormInput")
        self.driver_text = QLabel()
        self.driver_text.setObjectName("WarningText")
        self.driver_text.setWordWrap(True)
        self.btn_copy = IconButton("copy", "Copy the command that installs it", "Copy Command")
        self.btn_copy.setAutoDefault(False)
        self.btn_copy.clicked.connect(
            lambda: QApplication.clipboard().setText(self._install_command)
        )
        self._install_command = ""
        layout = QHBoxLayout(self.driver_hint)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.driver_text, 1)
        layout.addWidget(self.btn_copy)
        return self.driver_hint

    @property
    def engine(self) -> Engine:
        return ENGINES[self.kind.currentData()]

    def show_connection(self, connection: DbConnection | None):
        """Fill the form with a connection, or empty it for a new one."""
        self._id = connection.id if connection else None
        shown = connection or DbConnection("")
        self.name.setText(shown.name)
        self.kind.setCurrentIndex(self.kind.findData(shown.kind))
        self._on_kind_changed()
        if shown.port:
            self.port.setValue(shown.port)
        for field, value in (
            (self.host, shown.host),
            (self.database, shown.database),
            (self.user, shown.user),
            (self.path, shown.path),
            (self.url, shown.url),
            (self.options, shown.options),
            (self.password, ""),
        ):
            field.setText(value)
        self.remember.setChecked(shown.remember)
        self.password.setPlaceholderText("Leave empty to keep the saved one" if connection else "")
        self.name.setFocus()

    def connection(self) -> DbConnection:
        """What is filled in, without the password."""
        self._move_password()
        inputs = {
            "host": self.host, "database": self.database, "user": self.user, "path": self.path,
            "url": self.url, "options": self.options,
        }  # fmt: skip
        fields = self.engine.fields
        values = {key: field.text().strip() for key, field in inputs.items() if key in fields}
        if "port" in fields:
            values["port"] = self.port.value()
        if "password" in fields:
            values["remember"] = self.remember.isChecked()
        if self._id is not None:
            values["id"] = self._id
        return DbConnection(self.name.text().strip(), self.engine.kind, **values)

    def new_password(self) -> str | None:
        """None if a saved password has to stay as it is."""
        if "password" not in self.engine.fields:
            return None
        return self.password.text() or (None if self._id is not None else "")

    def error(self, is_taken: Callable[[str], bool] | None = None) -> str:
        """What still has to be filled in, "" if nothing. `is_taken` is asked about the name."""
        connection, engine = self.connection(), self.engine
        if is_taken is not None:
            if not connection.name:
                return "Give the connection a name."
            if is_taken(connection.name):
                return f'There already is a connection called "{connection.name}".'
        for field in engine.required:
            if not getattr(connection, field):
                if field == "path":
                    return "Choose a file."
                return f"Fill in the {engine.label_of(field).lower()}."
        if connection.has_visible_secret:
            return "Put the password in the field for it, so it isn't saved as plain text."
        return ""

    def _move_password(self):
        """A pasted URL often has the password in it, which belongs in the field for that."""
        if "url" not in self.engine.fields:
            return
        url, password = split_password(self.url.text().strip())
        if password:
            self.url.setText(url)
            self.password.setText(password)

    def _on_kind_changed(self):
        engine = self.engine
        for field, (label, widget) in self._rows.items():
            is_shown = field in engine.fields
            label.setVisible(is_shown)
            widget.setVisible(is_shown)
            text = engine.label_of(field)
            label.setText(text)
            widget.setAccessibleName(text)
        usual = {"host": "e.g. localhost or db.example.com", "path": f"Choose a {engine.label} file"}
        for field in ("host", "database", "user", "url", "options", "path"):
            getattr(self, field).setPlaceholderText(engine.hints.get(field, usual.get(field, "")))
        self.remember.setVisible("password" in engine.fields)
        if engine.port:
            self.port.setValue(engine.port)
        self.show_driver_hint()
        self.kind_changed.emit()

    def show_driver_hint(self):
        packages = DriverInfo.missing(self.engine.kind)
        self.driver_hint.setVisible(bool(packages))
        if packages:
            self._install_command = DriverInfo.install_command(packages)
            self.driver_text.setText(
                f"{self.engine.label} needs a driver that isn't installed yet: "
                f"{', '.join(packages)}. Copy the command, run it in a terminal, and try again."
            )

    def _browse(self):
        path, _ = QFileDialog.getOpenFileName(
            self, f"Choose a {self.engine.label} File", self.path.text(), self.engine.file_filter
        )
        if path:
            self.path.setText(path)
