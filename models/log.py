import traceback
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime

INFO = "INFO"
WARNING = "WARNING"
ERROR = "ERROR"


@dataclass(frozen=True)
class LogEntry:
    """One thing that happened in the app."""

    level: str
    message: str
    details: str = ""  # the traceback, if an exception caused it
    time: datetime = field(default_factory=datetime.now)

    @property
    def is_error(self) -> bool:
        return self.level == ERROR

    def as_text(self) -> str:
        line = f"{self.time:%Y-%m-%d %H:%M:%S} {self.level} {self.message}"
        return f"{line}\n{self.details.rstrip()}" if self.details else line


class LogModel:
    """What happened since the app started, oldest first."""

    MAX_ENTRIES = 2000  # the oldest ones make room

    def __init__(self):
        self._entries: deque[LogEntry] = deque(maxlen=self.MAX_ENTRIES)

    @property
    def entries(self) -> list[LogEntry]:
        return list(self._entries)

    @property
    def last(self) -> LogEntry | None:
        return self._entries[-1] if self._entries else None

    def add(self, level: str, message: str, error: BaseException | None = None) -> LogEntry:
        # Kept as text: the exception itself would keep the tables of its caller in memory
        details = "".join(traceback.format_exception(error)) if error is not None else ""
        entry = LogEntry(level, message, details)
        self._entries.append(entry)
        return entry
