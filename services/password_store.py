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

    def save(self, key: str, password: str, remember: bool = True) -> bool:
        """Returns False if it could only be kept until the app closes, though asked for more."""
        if remember:
            try:
                self._keyring().set_password(self.SERVICE, key, password)
            except Exception:  # every system has errors of its own for this
                self._unsaved[key] = password
                return False
            self._unsaved.pop(key, None)
        else:
            self.delete(key)
            self._unsaved[key] = password
        return True

    def find(self, key: str) -> str | None:
        """The password, or None if none is known. One can be empty too."""
        if key in self._unsaved:
            return self._unsaved[key]
        for service in (self.SERVICE, self.OLD_SERVICE):
            try:
                password = self._keyring().get_password(service, key)
            except Exception:
                return None
            if password is not None:
                return password
        return None

    def get(self, key: str) -> str:
        """The password, or "" if none is known."""
        return self.find(key) or ""

    def delete(self, key: str):
        self._unsaved.pop(key, None)
        for service in (self.SERVICE, self.OLD_SERVICE):
            try:
                self._keyring().delete_password(service, key)
            except Exception:
                pass  # there was none

    @staticmethod
    def _keyring():
        import keyring  # takes a moment, and is only needed for connections

        if "plaintext" in type(keyring.get_keyring()).__name__.lower():
            raise RuntimeError("this system would keep passwords as plain text")
        return keyring
