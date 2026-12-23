from models.brand import APP_NAME


class PasswordStore:
    """Keeps passwords in the system's own store, such as the Windows Credential Manager.

    Where there is none, they are only kept in memory until the app closes. They are never
    written to a file of the app.
    """

    SERVICE = APP_NAME
    OLD_SERVICE = "Easy Prep"  # what the app was called when it saved earlier passwords

    def __init__(self):
        self._unsaved: dict[str, str] = {}

    def save(self, key: str, password: str) -> bool:
        """Returns False if it could only be kept until the app closes."""
        try:
            self._keyring().set_password(self.SERVICE, key, password)
        except Exception:  # every system has errors of its own for this
            self._unsaved[key] = password
            return False
        self._unsaved.pop(key, None)
        return True

    def get(self, key: str) -> str:
        """The password, or "" if none is known."""
        if key in self._unsaved:
            return self._unsaved[key]
        try:
            return self._keyring().get_password(self.SERVICE, key) or ""
        except Exception:
            return ""

    def delete(self, key: str):
        self._unsaved.pop(key, None)
        try:
            self._keyring().delete_password(self.SERVICE, key)
        except Exception:
            pass  # there was none

    @staticmethod
    def _keyring():
        import keyring  # takes a moment, and is only needed for connections

        if "plaintext" in type(keyring.get_keyring()).__name__.lower():
            raise RuntimeError("this system would keep passwords as plain text")
        return keyring
