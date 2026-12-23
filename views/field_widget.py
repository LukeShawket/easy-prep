from typing import Any

from PyQt6.QtCore import QEvent, QObject, Qt, pyqtSignal
from PyQt6.QtWidgets import QHBoxLayout, QWidget

from models.form_field import FormField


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
