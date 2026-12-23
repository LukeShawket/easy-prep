from PyQt6.QtWidgets import QCheckBox, QHBoxLayout, QLabel, QLineEdit

from views.frameless_dialog import FramelessDialog
from views.icons import IconButton

REMEMBER_TEXT = "Remember credentials"
REMEMBER_TIP = (
    "Keeps the password in your system's own password store. "
    "Otherwise you are asked for it after the app was closed."
)


class PasswordDialog(FramelessDialog):
    """Asks for the password of a connection that doesn't remember it."""

    def __init__(self, name: str, address: str, parent=None):
        super().__init__(f"Connect to {name}", parent)
        self.setFixedWidth(400)
        label = QLabel(f"Password for {address}:")
        label.setWordWrap(True)
        self.password = QLineEdit()
        self.password.setEchoMode(QLineEdit.EchoMode.Password)
        self.password.setAccessibleName("Password")
        self.remember = QCheckBox(REMEMBER_TEXT)
        self.remember.setToolTip(REMEMBER_TIP)
        for widget in (label, self.password, self.remember):
            self.body.addWidget(widget)

        cancel = IconButton("x", "Close without connecting", "Cancel")
        cancel.setAutoDefault(False)
        cancel.clicked.connect(self.reject)
        self.btn_connect = IconButton("plug", f"Connect to {name}", "Connect", primary=True)
        self.btn_connect.setDefault(True)
        self.btn_connect.clicked.connect(self.accept)
        buttons = QHBoxLayout()
        buttons.addStretch()
        buttons.addWidget(cancel)
        buttons.addWidget(self.btn_connect)
        self.body.addLayout(buttons)
        self.password.setFocus()
