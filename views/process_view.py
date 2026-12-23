from dataclasses import replace
from typing import Any

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QScrollArea, QVBoxLayout, QWidget

from models.form_field import COLUMNS, FieldOption, FormField
from views.form_fields import FieldWidget, make_field_widget
from views.row_button import RowButton


class _FieldRow(QWidget):
    """A field with its label above, and its help text or an error below."""

    def __init__(self, field: FormField):
        super().__init__()
        self.field = field
        self.input: FieldWidget = make_field_widget(field)
        self.setObjectName("FormInput")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        # A checkbox without captions of its own shows the label beside it
        has_caption = field.type == "checkbox" and not (field.text_on or field.text_off)
        if field.label and not has_caption:
            label = QLabel(field.label + (" *" if field.required else ""))
            label.setObjectName("ItemTitle")
            layout.addWidget(label)
        layout.addWidget(self.input)
        if field.help:
            help_label = QLabel(field.help)
            help_label.setObjectName("MutedText")
            help_label.setWordWrap(True)
            layout.addWidget(help_label)
        self.error = QLabel("Please fill this in.")
        self.error.setObjectName("ErrorText")
        self.error.hide()
        layout.addWidget(self.error)
        self.input.changed.connect(self.error.hide)


class ProcessView(QWidget):
    """The form of a tool, centered on the page. Lists the tools until one is chosen."""

    tool_selected = pyqtSignal(str)
    form_changed = pyqtSignal()  # another tool was chosen, or none is now

    FORM_WIDTH = 640

    def __init__(self, parent=None):
        super().__init__(parent)
        self._fields: list[FormField] = []
        self._rows: dict[Any, _FieldRow] = {}
        self._columns: list[str] = []
        self.has_form = False  # a tool is chosen
        self._build_ui()

    def _build_ui(self):
        self.title = QLabel()
        self.title.setObjectName("FormTitle")
        self.description = QLabel()
        self.description.setObjectName("MutedText")
        self.description.setWordWrap(True)
        self.target = QLabel()
        self.target.setObjectName("ItemTitle")
        self.target.setTextFormat(Qt.TextFormat.PlainText)

        card = QFrame()
        card.setObjectName("FormCard")
        self.form = QVBoxLayout(card)
        self.form.setContentsMargins(28, 24, 28, 24)
        self.form.setSpacing(20)

        column = QWidget()
        column.setObjectName("FormContainer")
        column.setMaximumWidth(self.FORM_WIDTH)
        column_layout = QVBoxLayout(column)
        column_layout.setContentsMargins(0, 20, 0, 20)
        column_layout.setSpacing(6)
        column_layout.addWidget(self.title)
        column_layout.addWidget(self.description)
        column_layout.addWidget(self.target)
        column_layout.addSpacing(10)
        column_layout.addWidget(card)
        column_layout.addStretch()

        page = QWidget()
        page.setObjectName("FormContainer")
        page_layout = QHBoxLayout(page)
        page_layout.setContentsMargins(16, 0, 16, 0)
        # The column outgrows its neighbours until it reaches its maximum width
        page_layout.addStretch(1)
        page_layout.addWidget(column, 100)
        page_layout.addStretch(1)

        scroll = QScrollArea()
        scroll.setObjectName("FormScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(page)
        self.scroll = scroll

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.addWidget(scroll)

    # --- Public API ---

    def show_tools(self, tools: list[tuple[str, str]]):
        """Offer the tools, given as names with descriptions, because none is chosen."""
        self._set_heading("Actions", "Choose a tool to run on the open table.")
        self.target.hide()
        self._fields = []
        self._empty_form()
        self.form.setSpacing(4)
        for name, description in tools:
            row = RowButton("zap", name, " ".join(description.split()), f"Open {name}")
            row.clicked.connect(lambda _, chosen=name: self.tool_selected.emit(chosen))
            self.form.addWidget(row)
        self.has_form = False
        self.form_changed.emit()

    def show_form(self, title: str, description: str, fields: list[FormField]):
        """Show a tool's fields. set_table() says what those that offer columns list."""
        self._set_heading(title, description)
        self._fields = fields
        self.form.setSpacing(20)
        self.reset_form()
        self.has_form = True
        self.form_changed.emit()

    def set_table(self, name: str, columns: list[str]):
        """Fit the form to the table that the tool would run on, keeping what is filled in."""
        self.target.setText(f"Table: {name}" if name else "No table is open")
        self.target.show()
        if columns == self._columns:
            return
        self._columns = list(columns)
        if any(field.options == COLUMNS for field in self._fields):
            self._fill_form({key: row.input.value() for key, row in self._rows.items()})

    def reset_form(self):
        """Put every field back to its default."""
        self._fill_form({})
        self.scroll.verticalScrollBar().setValue(0)

    def _set_heading(self, title: str, description: str):
        self.title.setText(title)
        self.description.setText(description)
        self.description.setVisible(bool(description))

    def _empty_form(self):
        while self.form.count():
            row = self.form.takeAt(0).widget()
            row.hide()
            row.deleteLater()  # later, as one of them may just have been clicked
        self._rows = {}

    def _fill_form(self, values: dict[Any, Any]):
        """Make the fields. `values` replaces defaults, except for columns that are gone."""
        self._empty_form()
        column_options = tuple(FieldOption(column, column) for column in self._columns)
        for field in self._fields:
            value = values.get(field.id, field.default)
            if field.options == COLUMNS:
                field = replace(field, options=column_options)
                if isinstance(value, list):
                    value = [column for column in value if column in self._columns]
                elif value not in self._columns:
                    value = field.default
            self._rows[field.id] = _FieldRow(replace(field, default=value))
        for row in self._rows.values():
            row.input.changed.connect(self._update_visibility)
            self.form.addWidget(row)
        if not self._rows:
            self.form.addWidget(QLabel("This tool has no options. Press Run to start it."))
        self._update_visibility()

    def values(self) -> dict[Any, Any]:
        """What was filled in, by field id. Hidden fields count as empty."""
        return {
            field_id: row.input.value() if self._is_shown(row.field) else row.field.empty_value
            for field_id, row in self._rows.items()
        }

    def check_required(self) -> bool:
        """Whether every required field is filled in. Points out those that aren't."""
        missing = []
        for row in self._rows.values():
            is_missing = (
                row.field.required
                and self._is_shown(row.field)
                and row.input.value() in (None, "", [])
            )
            row.error.setVisible(is_missing)
            if is_missing:
                missing.append(row)
        if missing:
            self.scroll.ensureWidgetVisible(missing[0])
        return not missing

    # --- Internals ---

    def _is_shown(self, field: FormField) -> bool:
        """Whether a field applies, going by the field it depends on."""
        if field.depends_on is None:
            return True
        parent = self._rows[field.depends_on]
        return self._is_shown(parent.field) and field.is_shown_for(parent.input.value())

    def _update_visibility(self):
        for row in self._rows.values():
            row.setVisible(self._is_shown(row.field))
