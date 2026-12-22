from dataclasses import dataclass


@dataclass(frozen=True)
class DataFile:
    """A file that can be imported."""

    path: str
    name: str
    size: int  # in bytes

    @property
    def size_text(self) -> str:
        if self.size < 1024:
            return f"{self.size} bytes"
        size, unit = self.size / 1024, "KB"
        for bigger in ("MB", "GB"):
            if size < 1024:
                break
            size, unit = size / 1024, bigger
        return f"{size:.1f} {unit}"
