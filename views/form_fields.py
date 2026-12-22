"""One widget for every type of field that a plugin's form can have."""

from datetime import date, datetime
from typing import Any

from PyQt6.QtCore import QDate, QDateTime, QEvent, QObject, Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QAbstractSpinBox,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDateTimeEdit,
    QDoubleSpinBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QRadioButton,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from models.form_field import FormField
from views.check_list import CheckList, CheckOption
from views.icons import IconButton

MAX_INT = 2**31 - 1  # what QSpinBox can hold


class _WheelGuard(QObject):
    """Lets the wheel scroll the form, not change the input that is under the pointer."""

    def eventFilter(self, watched, event) -> bool:
        if event.type() == QEvent.Type.Wheel and not watched.hasFocus():
            event.ignore()
            return True
        return False


class FieldWidget(QWidget):
    """The input of a field: shows it, and gives its value."""

    changed = pyqtSignal()

    def __init__(self, field: FormField):
        super().__init__()
        self.field = field
        self.setObjectName("FormInput")
        self.row = QHBoxLayout(self)
        self.row.setContentsMargins(0, 0, 0, 0)
        self.row.setSpacing(8)

    def value(self) -> Any:
        raise NotImplementedError

    def _add(self, widget: QWidget, stretch: int = 0):
        widget.setAccessibleName(self.field.label)
        self.row.addWidget(widget, stretch)

    def _ignore_wheel(self, widget: QWidget):
        widget.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        widget.installEventFilter(_WheelGuard(widget))


class TextInput(FieldWidget):
    def __init__(self, field: FormField):
        super().__init__(field)
        self.input = QLineEdit(str(field.default or ""))
        self.input.setPlaceholderText(field.placeholder)
        self.input.textChanged.connect(self.changed)
        self._add(self.input, 1)

    def value(self) -> str:
        return self.input.text()


class TextAreaInput(FieldWidget):
    def __init__(self, field: FormField):
        super().__init__(field)
        self.input = QPlainTextEdit(str(field.default or ""))
        self.input.setPlaceholderText(field.placeholder)
        self.input.setTabChangesFocus(True)
        self.input.setFixedHeight(120)
        self.input.textChanged.connect(self.changed)
        self._add(self.input, 1)

    def value(self) -> str:
        return self.input.toPlainText()


class NumberInput(FieldWidget):
    """Whole numbers, or decimals for the type "float"."""

    def __init__(self, field: FormField):
        super().__init__(field)
        is_float = field.type == "float"
        self.input = QDoubleSpinBox() if is_float else QSpinBox()
        if is_float:
            self.input.setDecimals(6)
            self.input.setStepType(QAbstractSpinBox.StepType.DefaultStepType)
        limit = 1e15 if is_float else MAX_INT
        self.input.setRange(
            -limit if field.minimum is None else field.minimum,
            limit if field.maximum is None else field.maximum,
        )
        self.input.setSingleStep(field.step or 1)
        self.input.setValue(field.default or 0)
        self.input.setMinimumWidth(180)
        self.input.valueChanged.connect(self.changed)
        self._ignore_wheel(self.input)
        self._add(self.input)
        self.row.addStretch()

    def value(self) -> int | float:
        return self.input.value()


class CheckInput(FieldWidget):
    def __init__(self, field: FormField):
        super().__init__(field)
        self.input = QCheckBox()
        self.input.setChecked(bool(field.default))
        self.input.toggled.connect(self._on_toggled)
        self._update_caption()
        self._add(self.input, 1)

    def value(self) -> bool:
        return self.input.isChecked()

    def _on_toggled(self):
        self._update_caption()
        self.changed.emit()

    def _update_caption(self):
        field = self.field
        caption = field.text_on if self.value() else field.text_off
        self.input.setText(caption or field.text_on or field.text_off or field.label)


class SelectInput(FieldWidget):
    def __init__(self, field: FormField):
        super().__init__(field)
        self.input = QComboBox()
        for option in field.options:
            self.input.addItem(option.label)
        values = [option.value for option in field.options]
        if field.default in values:
            self.input.setCurrentIndex(values.index(field.default))
        self.input.currentIndexChanged.connect(self.changed)
        self._ignore_wheel(self.input)
        self._add(self.input, 1)

    def value(self) -> Any:
        index = self.input.currentIndex()
        return self.field.options[index].value if index >= 0 else None


class RadioInput(FieldWidget):
    def __init__(self, field: FormField):
        super().__init__(field)
        self.buttons = QButtonGroup(self)
        column = QVBoxLayout()
        column.setSpacing(6)
        values = [option.value for option in field.options]
        chosen = values.index(field.default) if field.default in values else 0
        for index, option in enumerate(field.options):
            button = QRadioButton(option.label)
            button.setChecked(index == chosen)
            self.buttons.addButton(button, index)
            column.addWidget(button)
        self.buttons.idToggled.connect(self._on_toggled)
        self.row.addLayout(column, 1)

    def value(self) -> Any:
        index = self.buttons.checkedId()
        return self.field.options[index].value if index >= 0 else None

    def _on_toggled(self, index: int, is_checked: bool):
        if is_checked:  # the button that was switched off reports too
            self.changed.emit()


class DateInput(FieldWidget):
    """A date, or a date and time for the type "datetime". Starts at today."""

    def __init__(self, field: FormField):
        super().__init__(field)
        if field.type == "datetime":
            self.input = QDateTimeEdit(self._moment(field.default) or QDateTime.currentDateTime())
            self.input.setDisplayFormat("yyyy-MM-dd HH:mm")
        else:
            moment = self._moment(field.default)
            self.input = QDateEdit(moment.date() if moment else QDate.currentDate())
            self.input.setDisplayFormat("yyyy-MM-dd")
        if field.minimum is not None:
            self.input.setMinimumDateTime(self._moment(field.minimum))
        if field.maximum is not None:
            self.input.setMaximumDateTime(self._moment(field.maximum))
        self.input.setCalendarPopup(True)
        self.input.setMinimumWidth(180)
        self.input.dateTimeChanged.connect(self.changed)
        self._ignore_wheel(self.input)
        self._add(self.input)
        self.row.addStretch()

    def value(self) -> date | datetime:
        if self.field.type == "datetime":
            return self.input.dateTime().toPyDateTime()
        return self.input.date().toPyDate()

    @staticmethod
    def _moment(value) -> QDateTime | None:
        """A date from a schema, given as a Python date or as ISO text."""
        if value is None:
            return None
        text = value.isoformat() if isinstance(value, date) else str(value)
        return QDateTime.fromString(text, Qt.DateFormat.ISODate)


class PathInput(FieldWidget):
    """Path of a file, or of a folder for the type "folder"."""

    def __init__(self, field: FormField):
        super().__init__(field)
        self.input = QLineEdit(str(field.default or ""))
        self.input.setPlaceholderText(field.placeholder or f"Choose a {field.type}")
        self.input.textChanged.connect(self.changed)
        browse = IconButton("folder-open", f"Browse for a {field.type}", "Browse")
        browse.clicked.connect(self._browse)
        self._add(self.input, 1)
        self.row.addWidget(browse)

    def value(self) -> str:
        return self.input.text().strip()

    def _browse(self):
        title = self.field.label or f"Choose a {self.field.type}"
        if self.field.type == "folder":
            path = QFileDialog.getExistingDirectory(self, title, self.value())
        else:
            path, _ = QFileDialog.getOpenFileName(
                self, title, self.value(), self.field.file_filter
            )
        if path:
            self.input.setText(path)


class SliderInput(FieldWidget):
    def __init__(self, field: FormField):
        super().__init__(field)
        self.input = QSlider(Qt.Orientation.Horizontal)
        self.input.setRange(
            0 if field.minimum is None else field.minimum,
            100 if field.maximum is None else field.maximum,
        )
        self.input.setSingleStep(field.step or 1)
        self.input.setPageStep(field.step or 10)
        self.input.setValue(self.input.minimum() if field.default is None else field.default)
        number = QLabel(str(self.input.value()))
        number.setMinimumWidth(48)
        number.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.input.valueChanged.connect(lambda value: number.setText(str(self.value())))
        self.input.valueChanged.connect(self.changed)
        self._ignore_wheel(self.input)
        self._add(self.input, 1)
        self.row.addWidget(number)

    def value(self) -> int:
        """Dragging can stop between two steps, so take the nearest one."""
        step, start = self.field.step or 1, self.input.minimum()
        value = start + round((self.input.value() - start) / step) * step
        return min(value, self.input.maximum())


class MultiSelectInput(FieldWidget):
    def __init__(self, field: FormField):
        super().__init__(field)
        chosen = field.default or []
        self.input = CheckList(
            CheckOption(option.value, option.label, is_checked=option.value in chosen)
            for option in field.options
        )
        self.input.list.setAccessibleName(field.label)
        self.input.changed.connect(self.changed)
        self._add(self.input, 1)

    def value(self) -> list:
        return self.input.values()


_WIDGETS: dict[str, type[FieldWidget]] = {
    "text": TextInput,
    "textarea": TextAreaInput,
    "int": NumberInput,
    "float": NumberInput,
    "checkbox": CheckInput,
    "select": SelectInput,
    "radio": RadioInput,
    "date": DateInput,
    "datetime": DateInput,
    "file": PathInput,
    "folder": PathInput,
    "slider": SliderInput,
    "multiselect": MultiSelectInput,
}


def make_field_widget(field: FormField) -> FieldWidget:
    return _WIDGETS[field.type](field)
