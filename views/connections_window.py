from collections.abc import Callable, Iterable
from typing import Any

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from models.db_connection import KINDS, DbConnection, ImportRequest
from services.data_worker import DataWorker
from services.db_connector import DbConnector
from services.sql_errors import short_error
from views.confirm_dialog import ConfirmDialog
from views.connection_form import ConnectionForm
from views.detail_delegate import DETAIL_ROLE, DetailDelegate
from views.elided_label import ElidedLabel
from views.frameless_dialog import FramelessDialog
from views.icons import IconButton, themed_icon
from views.spinner import Spinner
from views.table_picker import TablePicker

ID_ROLE = Qt.ItemDataRole.UserRole


class ConnectionsWindow(FramelessDialog):
    """Manages databases outside the app, and picks tables of one to import.

    After it is accepted, what to import is in `request`. Whatever may take long runs in the
    background, so a server that doesn't answer can't freeze the window.
    """

    KEEP_SCHEMAS = "Same schema as in the source"

    def __init__(
        self,
        connector: DbConnector,
        worker: DataWorker,
        local_schemas: Iterable[str],
        parent=None,
    ):
        super().__init__("Connect to a Database", parent)
        self.setFixedSize(900, 620)
        self.request: ImportRequest | None = None
        self._connector = connector
        self._worker = worker
        self._is_closed = False
        self._is_busy = False
        self.finished.connect(self._on_finished)

        self.sidebar = self._build_sidebar()
        self.pages = QStackedWidget()
        self.pages.addWidget(self._build_empty_page())
        self.pages.addWidget(self._build_form_page())
        self.pages.addWidget(self._build_connection_page())
        columns = QHBoxLayout()
        columns.setSpacing(18)
        columns.addWidget(self.sidebar)
        columns.addWidget(self.pages, 1)
        self.body.addLayout(columns, 1)
        self.body.addLayout(self._build_footer(local_schemas))

        self._show_list()
        if connector.connections:
            self.list.setCurrentRow(0)
        else:
            self._show_current()

    # --- Building ---

    def _build_sidebar(self) -> QWidget:
        sidebar = QWidget()
        sidebar.setObjectName("FormInput")
        sidebar.setFixedWidth(230)
        title = QLabel("Connections")
        title.setObjectName("SectionTitle")
        self.list = QListWidget()
        self.list.setObjectName("ConnectionList")
        self.list.setAccessibleName("Connections")
        self.list.setItemDelegate(DetailDelegate(self.list))
        self.list.currentItemChanged.connect(lambda *_: self._show_current())
        self.btn_new = self._button("plus", "Add a database to connect to", "New Connection")
        self.btn_new.clicked.connect(lambda: self._show_form(None))
        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        layout.addWidget(title)
        layout.addWidget(self.list, 1)
        layout.addWidget(self.btn_new)
        return sidebar

    def _build_empty_page(self) -> QWidget:
        page, layout = self._page()
        text = QLabel(
            "Copy tables from PostgreSQL, MySQL or SQLite into your workspace.\n\n"
            "Easy Prep only ever reads from them. It can't change anything there."
        )
        text.setObjectName("MutedText")
        text.setWordWrap(True)
        text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addStretch()
        layout.addWidget(text)
        layout.addStretch()
        return page

    def _build_form_page(self) -> QWidget:
        page, layout = self._page()
        self.form_title = QLabel()
        self.form_title.setObjectName("FormTitle")
        self.form = ConnectionForm()
        self.btn_test = self._button("zap", "Try these details without saving them", "Test Connection")
        self.btn_test.clicked.connect(self._test)
        self.btn_discard = self._button("x", "Go back without saving", "Cancel")
        self.btn_discard.clicked.connect(self._show_current)
        self.btn_save = self._button("save", "Save this connection", "Save", primary=True)
        self.btn_save.clicked.connect(self._save)
        note = QLabel("The password goes into your system's own password store.")
        note.setObjectName("MutedText")
        note.setWordWrap(True)
        buttons = QHBoxLayout()
        buttons.addWidget(self.btn_test)
        buttons.addStretch()
        buttons.addWidget(self.btn_discard)
        buttons.addWidget(self.btn_save)
        layout.addWidget(self.form_title)
        layout.addSpacing(6)
        layout.addWidget(self.form)
        layout.addWidget(note)
        layout.addSpacing(6)
        layout.addLayout(buttons)
        layout.addStretch()
        return page

    def _build_connection_page(self) -> QWidget:
        page, layout = self._page()
        self.title = ElidedLabel()
        self.title.setObjectName("FormTitle")
        self.address = ElidedLabel(mode=Qt.TextElideMode.ElideMiddle)
        self.address.setObjectName("MutedText")
        self.btn_connect = self._button("plug", "", "Connect", primary=True)
        self.btn_connect.clicked.connect(self._connect)
        self.btn_disconnect = self._button("unplug", "Close this connection", "Disconnect")
        self.btn_disconnect.clicked.connect(self._disconnect)
        self.btn_edit = self._button("pencil", "Change this connection", "Edit")
        self.btn_edit.clicked.connect(lambda: self._show_form(self._current()))
        self.btn_remove = self._button("trash-2", "Forget this connection", "Remove")
        self.btn_remove.clicked.connect(self._remove)
        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        for button in (self.btn_connect, self.btn_disconnect, self.btn_edit, self.btn_remove):
            buttons.addWidget(button)
        buttons.addStretch()
        self.picker = TablePicker()
        self.picker.changed.connect(self._update_import)
        layout.addWidget(self.title)
        layout.addWidget(self.address)
        layout.addSpacing(4)
        layout.addLayout(buttons)
        layout.addSpacing(6)
        layout.addWidget(self.picker, 1)
        self.not_connected = QFrame()  # keeps the buttons at the top while there is no picker
        self.not_connected.setObjectName("FormInput")
        layout.addWidget(self.not_connected, 1)
        return page

    def _build_footer(self, local_schemas: Iterable[str]) -> QVBoxLayout:
        self.spinner = Spinner()
        self.spinner.hide()
        self.status = QLabel()
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        self.status.setMinimumHeight(36)
        self.schema_label = QLabel("Import into")
        self.target = QComboBox()
        self.target.setAccessibleName("Import into")
        self.target.addItem(self.KEEP_SCHEMAS, None)
        for schema in local_schemas:
            self.target.addItem(schema, schema)
        self.btn_close = self._button("x", "Close this window", "Close")
        self.btn_close.clicked.connect(self.reject)
        self.btn_import = self._button(
            "import", "Copy the picked tables into your workspace", "Import", primary=True
        )
        self.btn_import.clicked.connect(self._import)

        message = QHBoxLayout()
        message.setSpacing(8)
        message.addWidget(self.spinner)
        message.addWidget(self.status, 1)
        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        buttons.addStretch()
        for widget in (self.schema_label, self.target, self.btn_close, self.btn_import):
            buttons.addWidget(widget)
        footer = QVBoxLayout()
        footer.addLayout(message)
        footer.addLayout(buttons)
        return footer

    @staticmethod
    def _page() -> tuple[QWidget, QVBoxLayout]:
        page = QWidget()
        page.setObjectName("FormContainer")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        return page, layout

    @staticmethod
    def _button(icon: str, tooltip: str, text: str, primary: bool = False) -> IconButton:
        button = IconButton(icon, tooltip, text, primary=primary)
        button.setAutoDefault(False)
        return button

    # --- Which connection is shown ---

    def _current(self) -> DbConnection | None:
        item = self.list.currentItem()
        key = item.data(ID_ROLE) if item else None
        return next((c for c in self._connector.connections if c.id == key), None)

    def _show_list(self, current_id: str | None = None):
        """List the connections again, and stay on the same one unless told otherwise."""
        if current_id is None and self.list.currentItem():
            current_id = self.list.currentItem().data(ID_ROLE)
        self.list.blockSignals(True)
        self.list.clear()
        for connection in self._connector.connections:
            is_open = self._connector.tables(connection) is not None
            item = QListWidgetItem(connection.name, self.list)
            item.setData(ID_ROLE, connection.id)
            item.setData(DETAIL_ROLE, "connected" if is_open else KINDS[connection.kind])
            item.setIcon(themed_icon("plug" if is_open else "database", "active" if is_open else "muted"))
            if connection.id == current_id:
                self.list.setCurrentItem(item)
        self.list.blockSignals(False)

    def _show_current(self):
        connection = self._current()
        self._say("")
        if connection is None:
            self.pages.setCurrentIndex(0)
            self._update_import()
            return
        tables = self._connector.tables(connection)
        is_open = tables is not None
        self.title.set_full_text(connection.name)
        self.address.set_full_text(f"{KINDS[connection.kind]}   {connection.address}")
        self.btn_connect.setToolTip(f"Connect to {connection.name}, only for reading")
        self.btn_connect.setVisible(not is_open)
        self.btn_disconnect.setVisible(is_open)
        self.picker.setVisible(is_open)
        self.not_connected.setVisible(not is_open)
        self.picker.set_tables(tables or (), connection.usual_schema)
        if is_open and not tables:
            self._say("There are no tables here that this user may see.")
        self.pages.setCurrentIndex(2)
        self._update_import()

    def _show_form(self, connection: DbConnection | None):
        self._say("")
        self.form_title.setText("Edit Connection" if connection else "New Connection")
        self.pages.setCurrentIndex(1)
        self.form.show_connection(connection)
        self._update_import()

    # --- Slow work ---

    def _run(self, work: Callable[[], Any], on_done: Callable[[Any], None], text: str):
        """Do something in the background. The window can only be closed meanwhile."""
        if self._is_busy:
            return

        def finish(then: Callable, outcome):
            if self._is_closed:
                return
            self._set_busy(False)
            then(outcome)

        self._set_busy(True)
        self._say(text)
        self._worker.run(
            work,
            lambda result: finish(on_done, result),
            lambda error: finish(lambda e: self._say(short_error(e), is_error=True), error),
        )

    def _set_busy(self, is_busy: bool):
        self._is_busy = is_busy
        self.spinner.setVisible(is_busy)
        self.sidebar.setEnabled(not is_busy)
        self.pages.setEnabled(not is_busy)
        self._update_import()

    def _say(self, text: str, is_error: bool = False):
        self.status.setObjectName("ErrorText" if is_error else "MutedText")
        self.status.style().unpolish(self.status)
        self.status.style().polish(self.status)
        self.status.setText(text)

    def _on_finished(self):
        self._is_closed = True

    # --- Actions ---

    def _test(self):
        if error := self.form.error():
            self._say(error, is_error=True)
            return
        connection, password = self.form.connection(), self.form.new_password()
        self._run(
            lambda: self._connector.test(connection, password),
            lambda count: self._say(f"It works. {count:,} tables and views can be read."),
            "Testing the connection...",
        )

    def _save(self):
        def is_taken(name: str) -> bool:
            own_id = self.form.connection().id
            return any(
                c.name.lower() == name.lower() and c.id != own_id
                for c in self._connector.connections
            )

        if error := self.form.error(is_taken):
            self._say(error, is_error=True)
            return
        connection, password = self.form.connection(), self.form.new_password()

        def show(is_kept: bool):
            self._show_list(connection.id)
            self._show_current()
            self._say(
                "Saved."
                if is_kept
                else "Saved, but this system has no password store that can be used. The password "
                "is forgotten when Easy Prep closes."
            )

        self._run(lambda: self._connector.save(connection, password), show, "Saving...")

    def _remove(self):
        connection = self._current()
        if ConfirmDialog.ask(
            self,
            "Remove Connection",
            f'This forgets the connection "{connection.name}" and its password. '
            "The database itself and the tables you imported from it stay as they are.",
            "Remove",
            "trash-2",
        ):
            self._run(
                lambda: self._connector.remove(connection),
                lambda _: (self._show_list(), self._show_current()),
                "Removing...",
            )

    def _connect(self):
        connection = self._current()

        def show(tables):
            self._show_list()
            self._show_current()

        self._run(
            lambda: self._connector.connect(connection), show, f"Connecting to {connection.name}..."
        )

    def _disconnect(self):
        self._connector.disconnect(self._current())
        self._show_list()
        self._show_current()

    def _update_import(self):
        """Offer to import once there is something picked."""
        is_picking = self.pages.currentIndex() == 2 and not self.picker.isHidden()
        for widget in (self.schema_label, self.target, self.btn_import):
            widget.setVisible(is_picking)
        self.btn_import.setEnabled(
            is_picking and not self._is_busy and len(self.picker.selection) > 0
        )

    def _import(self):
        self.request = ImportRequest(
            self._current(), tuple(self.picker.selection), self.target.currentData()
        )
        self.accept()
