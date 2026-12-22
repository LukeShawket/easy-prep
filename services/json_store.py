import json
import os
from pathlib import Path


class JsonStore:
    """A small JSON file on the user's computer."""

    @staticmethod
    def read(path: Path) -> dict:
        """What was saved. A missing or damaged file is the same as an empty one."""
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    @staticmethod
    def write(path: Path, data: dict) -> bool:
        """Returns False if the disk refused it."""
        temp = path.with_suffix(".tmp")
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            # Write aside, then swap in, so a crash can't leave a half-written file
            temp.write_text(json.dumps(data, indent=2), encoding="utf-8")
            os.replace(temp, path)
        except OSError:
            return False
        return True
