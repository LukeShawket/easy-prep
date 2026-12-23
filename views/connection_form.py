from collections.abc import Callable

from PyQt6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QSpinBox,
    QWidget,
)

from models.db_connection import DEFAULT_PORTS, KINDS, SQLITE, DbConnection
from views.icons import IconButton


class ConnectionForm(QWidget):
    """The details of a connection to fill in."""

    def __init__(self):
        super().__init__()
        self.setObjectName("FormInput")
        self._id: str | None = None  # of the connection that is edited

        self.name = QLineEdit()
        self.name.setPlaceholderText("e.g. Shop database")
        self.kind = QComboBox()
        for kind, label in KINDS.items():
            self.kind.addItem(label, kind)
        self.host = QLineEdit()
        self.host.setPlaceholderText("e.g. localhost or db.example.com")
        self.port = QSpinBox()
        self.port.setRange(1, 65535)
        self.port.setGroupSeparatorShown(False)
        self.database = QLineEdit()
        self.user = QLineEdit()
        self.password = QLineEdit()
        self.password.setEchoMode(QLineEdit.EchoMode.Password)
        self.path = QLineEdit()
        self.path.setPlaceholderText("Choose a SQLite file")
        browse = IconButton("folder-open", "Browse for a SQLite file", "Browse")
        browse.setAutoDefault(False)
        browse.clicked.connect(self._browse)
        file_row = QWidget()
        file_row.setObjectName("FormInput")
        file_layout = QHBoxLayout(file_row)
        file_layout.setContentsMargins(0, 0, 0, 0)
        file_layout.addWidget(self.path, 1)
        file_layout.addWidget(browse)

        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(10)
        grid.setColumnStretch(1, 1)
        self._server_widgets: list[QWidget] = []
        self._file_widgets: list[QWidget] = []
        for row, (text, widget, group) in enumerate(
            (
                ("Name", self.name, None),
                ("Type", self.kind, None),
                ("Host", self.host, self._server_widgets),
                ("Port", self.port, self._server_widgets),
                ("Database", self.database, self._server_widgets),
                ("User", self.user, self._server_widgets),
                ("Password", self.password, self._server_widgets),
                ("File", file_row, self._file_widgets),
            )
        ):
            label = QLabel(text)
            widget.setAccessibleName(text)
            grid.addWidget(label, row, 0)
            grid.addWidget(widget, row, 1)
            if group is not None:
                group.extend((label, widget))
        self.kind.currentIndexChanged.connect(self._on_kind_changed)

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
            (self.password, ""),
        ):
            field.setText(value)
        self.password.setPlaceholderText("Leave empty to keep the saved one" if connection else "")
        self.name.setFocus()

    def connection(self) -> DbConnection:
        """What is filled in, without the password."""
        values = {"name": self.name.text().strip(), "kind": self.kind.currentData()}
        if self._id is not None:
            values["id"] = self._id
        if values["kind"] == SQLITE:
            return DbConnection(path=self.path.text().strip(), **values)
        return DbConnection(
            host=self.host.text().strip(),
            port=self.port.value(),
            database=self.database.text().strip(),
            user=self.user.text().strip(),
            **values,
        )

    def new_password(self) -> str | None:
        """None if a saved password has to stay as it is."""
        if self.kind.currentData() == SQLITE:
            return None
        return self.password.text() or (None if self._id is not None else "")

    def error(self, is_taken: Callable[[str], bool] | None = None) -> str:
        """What still has to be filled in, "" if nothing. `is_taken` is asked about the name."""
        connection = self.connection()
        if is_taken is not None:
            if not connection.name:
                return "Give the connection a name."
            if is_taken(connection.name):
                return f'There already is a connection called "{connection.name}".'
        if connection.kind == SQLITE:
            return "" if connection.path else "Choose a file."
        for text, label in (
            (connection.host, "host"),
            (connection.database, "database"),
            (connection.user, "user"),
        ):
            if not text:
                return f"Fill in the {label}."
        return ""

    def _on_kind_changed(self):
        kind = self.kind.currentData()
        for widget in self._server_widgets:
            widget.setVisible(kind != SQLITE)
        for widget in self._file_widgets:
            widget.setVisible(kind == SQLITE)
        if kind in DEFAULT_PORTS:
            self.port.setValue(DEFAULT_PORTS[kind])

    def _browse(self):
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Choose a SQLite File",
            self.path.text(),
            "SQLite Databases (*.db *.sqlite *.sqlite3 *.db3);;All Files (*)",
        )
        if path:
            self.path.setText(path)
