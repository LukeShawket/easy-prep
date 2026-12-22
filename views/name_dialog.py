from collections.abc import Callable, Iterable

from PyQt6.QtWidgets import QHBoxLayout, QLabel, QLineEdit

from views.frameless_dialog import FramelessDialog
from views.icons import IconButton


class NameDialog(FramelessDialog):
    """Asks for one name. After it is accepted, the answer is in `name`.

    `find_error` can refuse a name by returning the reason, or "" to allow it.
    """

    def __init__(
        self,
        title: str,
        prompt: str,
        ok_text: str,
        default_name: str = "",
        placeholder: str = "",
        taken_names: Iterable[str] = (),
        find_error: Callable[[str], str] | None = None,
        parent=None,
    ):
        super().__init__(title, parent)
        self.setFixedWidth(380)
        self.name = ""
        self._taken_names = set(taken_names)
        self._find_error = find_error or (lambda name: "")

        label = QLabel(prompt)
        label.setWordWrap(True)
        self.body.addWidget(label)

        self.name_input = QLineEdit(default_name)
        self.name_input.setPlaceholderText(placeholder)
        self.name_input.selectAll()
        self.body.addWidget(self.name_input)

        self.error_label = QLabel()
        self.error_label.setObjectName("ErrorText")
        self.error_label.setWordWrap(True)
        self.error_label.hide()
        self.body.addWidget(self.error_label)

        buttons = QHBoxLayout()
        buttons.addStretch()
        cancel = IconButton("x", "Close without changing anything", "Cancel")
        cancel.setAutoDefault(False)
        cancel.clicked.connect(self.reject)
        ok = IconButton("check", f"{ok_text} using this name", ok_text, primary=True)
        ok.setDefault(True)  # Enter in the text field presses it
        ok.clicked.connect(self._confirm)
        buttons.addWidget(cancel)
        buttons.addWidget(ok)
        self.body.addLayout(buttons)

        self.name_input.setFocus()

    def _confirm(self):
        name = self.name_input.text().strip()
        if not name:
            self._show_error("The name cannot be empty.")
        elif name in self._taken_names:
            self._show_error(f'"{name}" already exists. Pick another name.')
        elif error := self._find_error(name):
            self._show_error(error)
        else:
            self.name = name
            self.accept()

    def _show_error(self, message: str):
        self.error_label.setText(message)
        self.error_label.show()
