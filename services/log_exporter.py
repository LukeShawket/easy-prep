import json
from collections.abc import Iterable
from pathlib import Path

from models.log import LogEntry


class LogExporter:
    @classmethod
    def export(cls, entries: Iterable[LogEntry], path: str | Path):
        """Write log entries to a file: JSON if its name ends in .json, or else text."""
        target = Path(path)
        write = cls._as_json if target.suffix.lower() == ".json" else cls._as_text
        target.write_text(write(entries), encoding="utf-8")

    @staticmethod
    def _as_text(entries: Iterable[LogEntry]) -> str:
        return "".join(f"{entry.as_text()}\n" for entry in entries)

    @staticmethod
    def _as_json(entries: Iterable[LogEntry]) -> str:
        rows = [
            {
                "time": entry.time.isoformat(timespec="milliseconds"),
                "level": entry.level,
                "message": entry.message,
                "details": entry.details or None,
            }
            for entry in entries
        ]
        return json.dumps(rows, indent=2, ensure_ascii=False)
