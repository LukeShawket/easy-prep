"""Inputs for picking tables of any database: first the database, then the schema."""

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QComboBox, QLabel, QVBoxLayout, QHBoxLayout

from models.form_field import FormField
from models.table_choice import TableChoice
from views.check_list import CheckList, CheckOption
from views.elided_label import ElidedLabel
from views.field_widget import FieldWidget


class _TablePlace(FieldWidget):
    """The dropdowns for the database and the schema, which both inputs below start with."""

    def __init__(self, field: FormField):
        super().__init__(field)
        self.choices: tuple[TableChoice, ...] = field.options
        self.places = QHBoxLayout()
        self.places.setSpacing(8)
        self.column = QVBoxLayout()
        self.column.setSpacing(8)
        self.column.addLayout(self.places)
        self.row.addLayout(self.column, 1)
        self.database = self._add_combo("Database")
        self.schema = self._add_combo("Schema")
        self.database.addItems(dict.fromkeys(choice.database for choice in self.choices))

    def _add_combo(self, caption: str) -> QComboBox:
        label = QLabel(caption)
        label.setObjectName("MutedText")
        combo = QComboBox()
        combo.setAccessibleName(f"{self.field.label}: {caption}")
        combo.setMinimumWidth(110)
        combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self._ignore_wheel(combo)
        part = QVBoxLayout()
        part.setSpacing(4)
        part.addWidget(label)
        part.addWidget(combo)
        self.places.addLayout(part, 1)
        return combo

    def _start_at(self, choice: TableChoice | None):
        """Show where a table is, and follow the dropdowns from now on."""
        if choice is not None:
            self.database.setCurrentText(choice.database)
        self._list_schemas()
        if choice is not None:
            self.schema.setCurrentText(choice.schema)
        self._show_tables()
        self.database.currentIndexChanged.connect(self._on_database_changed)
        self.schema.currentIndexChanged.connect(self._on_schema_changed)

    def _list_schemas(self):
        self._fill(
            self.schema,
            dict.fromkeys(
                c.schema for c in self.choices if c.database == self.database.currentText()
            ),
        )

    @staticmethod
    def _fill(combo: QComboBox, names):
        combo.blockSignals(True)
        combo.clear()
        combo.addItems(names)
        combo.blockSignals(False)

    def _here(self) -> list[TableChoice]:
        """The tables of the schema that is shown."""
        place = self.database.currentText(), self.schema.currentText()
        return [choice for choice in self.choices if (choice.database, choice.schema) == place]

    def _on_database_changed(self):
        self._list_schemas()
        self._on_schema_changed()

    def _on_schema_changed(self):
        self._show_tables()

    def _show_tables(self):
        raise NotImplementedError


class TableInput(_TablePlace):
    """One table."""

    def __init__(self, field: FormField):
        super().__init__(field)
        self.input = self._add_combo("Table")
        chosen = next((c for c in self.choices if c.value == field.default), None)
        self._start_at(chosen)
        if chosen is not None:
            self.input.setCurrentText(chosen.label)
        self.input.currentIndexChanged.connect(self.changed)

    def value(self) -> str | None:
        index = self.input.currentIndex()
        return self._here()[index].value if index >= 0 else None

    def _show_tables(self):
        self._fill(self.input, [choice.label for choice in self._here()])

    def _on_schema_changed(self):
        super()._on_schema_changed()
        self.changed.emit()


class TablesInput(_TablePlace):
    """Any number of tables. What is ticked in one place stays picked while another is shown."""

    def __init__(self, field: FormField):
        super().__init__(field)
        chosen = field.default or []
        self._picked = {c.value: c for c in self.choices if c.value in chosen}
        self.input: CheckList | None = None
        self.summary = ElidedLabel(mode=Qt.TextElideMode.ElideRight)
        self.summary.setObjectName("MutedText")
        self.column.addWidget(self.summary)
        self._start_at(next(iter(self._picked.values()), None))
        self._update_summary()

    def value(self) -> list[str]:
        return list(self._picked)

    def _show_tables(self):
        old = self.input
        self.input = CheckList(
            CheckOption(choice, choice.label, is_checked=choice.value in self._picked)
            for choice in self._here()
        )
        self.input.list.setAccessibleName(self.field.label)
        self.input.changed.connect(self._on_ticked)
        self.column.insertWidget(1, self.input)
        if old is not None:
            self.column.removeWidget(old)
            old.hide()
            old.deleteLater()

    def _on_ticked(self):
        ticked = {choice.value: choice for choice in self.input.values()}
        here = {choice.value for choice in self._here()}
        self._picked = {k: c for k, c in self._picked.items() if k not in here or k in ticked}
        self._picked.update(ticked)
        self._update_summary()
        self.changed.emit()

    def _update_summary(self):
        self.summary.set_full_text(f"Picked: {', '.join(self._picked) or 'none'}")
