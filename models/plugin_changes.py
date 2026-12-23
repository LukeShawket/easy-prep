from dataclasses import dataclass, field


@dataclass
class PluginRow:
    """A tool in the plugins window, with what the user wants to do to it."""

    key: str  # name of its file in apps/, without .py
    name: str
    description: str = ""
    is_built_in: bool = False
    is_hidden: bool = False
    is_dropped: bool = False
    source: str | None = None  # the picked file, if it is still to be added
    is_new: bool = False  # not in the app yet, as opposed to a new version of a tool

    @property
    def can_drop(self) -> bool:
        return not self.is_built_in


@dataclass(frozen=True)
class PluginChanges:
    """What to do once the user applies it."""

    add: tuple[str, ...] = ()  # paths of files
    drop: tuple[str, ...] = ()  # keys
    hidden: frozenset[str] = field(default_factory=frozenset)  # keys of every hidden tool


class PluginDraft:
    """The tools as they would be after the changes. Nothing happens until those are applied."""

    def __init__(self, rows: list[PluginRow]):
        self.rows = rows
        self._before = self.changes()

    def changes(self) -> PluginChanges:
        return PluginChanges(
            add=tuple(row.source for row in self.rows if row.source and not row.is_dropped),
            drop=tuple(row.key for row in self.rows if row.is_dropped),
            hidden=frozenset(r.key for r in self.rows if r.is_hidden and not r.is_dropped),
        )

    @property
    def is_changed(self) -> bool:
        return self.changes() != self._before

    def find(self, key: str) -> PluginRow | None:
        return next((row for row in self.rows if row.key.lower() == key.lower()), None)

    def toggle_hidden(self, row: PluginRow):
        row.is_hidden = not row.is_hidden

    def toggle_dropped(self, row: PluginRow):
        """Drop a tool, or keep it after all. One that was only just picked leaves the list."""
        if not row.can_drop:
            raise ValueError("a tool that comes with the app can't be dropped")
        if row.is_new:
            self.rows.remove(row)
        else:
            row.is_dropped = not row.is_dropped

    def add(self, key: str, name: str, source: str) -> PluginRow:
        """Add a file, or put it in the place of the tool that has the same file name."""
        row = self.find(key)
        if row is None:
            row = PluginRow(key, name, is_new=True)
            self.rows.append(row)
        row.name, row.source, row.is_dropped = name, source, False
        return row
