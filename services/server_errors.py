import re

from services.sql_errors import short_error


class ConnectionFailed(Exception):
    """A database outside the app can't be used. The message never has a password in it."""


class PermissionDenied(ConnectionFailed):
    """The user's account on the server isn't allowed to do this."""


_DENIED = re.compile(
    r"(?i)[^\"\n:]*(?:permission[^\"\n:]* denied|permission denied|command denied|must be owner"
    r"|insufficient privileges?|access is denied|not authorized|read[- ]only)[^\"\n]*"
)


def explain(error: Exception, password: str = "") -> str:
    """What went wrong, without what DuckDB and the drivers say about their own parameters."""
    text = _driver_text(error) or short_error(error)
    for start in ("Unable to connect to Postgres at ", "Failed to connect to MySQL database with "):
        if start in text:
            text = text.split(start, 1)[1].split('": ' if '": ' in text else ": ", 1)[-1]
    return text.replace(password, "***") if len(password) > 3 else text


def _driver_text(error: Exception) -> str:
    """The message of a Python or ODBC driver, which has codes and more around it."""
    details = getattr(error, "orig", None) or error  # inside an error of SQLAlchemy
    module = type(details).__module__.partition(".")[0]
    if module in ("builtins", "_duckdb", "duckdb", "sqlalchemy") or not details.args:
        return ""
    text = details.args
    while isinstance(text, tuple) and text:  # (code, text), perhaps in another tuple
        text = text[-1]
    text = text.decode(errors="replace") if isinstance(text, bytes) else str(text)
    text = re.sub(r"^(?:\[[^\]]*\]\s*)+", "", text.strip())  # [42501] [Microsoft] ...
    return " ".join(re.split(r";?\n\s*(?:Error while|LINE )", text)[0].split())


def as_server_error(error: Exception, name: str, password: str = "") -> ConnectionFailed:
    """The error to show for something that went wrong on a server."""
    if isinstance(error, ConnectionFailed):
        return error
    text = explain(error, password)
    if denied := _DENIED.search(text):
        reason = denied[0].strip(" .!")
        return PermissionDenied(
            f'Your account isn\'t allowed to do this on "{name}" ({reason}).'
        )
    return ConnectionFailed(text)
