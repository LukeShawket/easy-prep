from dataclasses import dataclass


@dataclass
class SqlScript:
    """The contents of one tab of the SQL editor."""

    title: str
    text: str = ""
    path: str | None = None  # the .sql file it was loaded from or saved to
    saved_text: str = ""  # what that file holds, to notice changes

    @property
    def is_changed(self) -> bool:
        """Whether closing the tab would lose something."""
        return self.text.strip() not in ("", self.saved_text.strip())
