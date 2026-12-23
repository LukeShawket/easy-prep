import os
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

from models.settings import AppSettings
from services.json_store import JsonStore


class AppMemory:
    """App state kept between runs, stored as a small local JSON file."""

    MAX_RECENT = 10
    THEMES = ("dark", "light")
    DEFAULT_THEME = "dark"

    def __init__(self, path: Path | None = None):
        self.path = path or Path.home() / ".easyprep" / "memory.json"
        self.recent_files: list[str] = []
        self._opened: dict[str, str] = {}  # recent file -> when it was opened last
        self.theme = self.DEFAULT_THEME
        self.settings = AppSettings()
        self.hidden_plugins: frozenset[str] = frozenset()  # names of files in apps/
        self.load()

    # --- Persistence ---

    def load(self):
        """Read the saved state. A missing or damaged file gives the defaults."""
        data = JsonStore.read(self.path)
        recent = data.get("recent_files")
        recent = recent if isinstance(recent, list) else []
        self.recent_files = [p for p in recent if isinstance(p, str)][: self.MAX_RECENT]

        opened = data.get("recent_times")
        opened = opened if isinstance(opened, dict) else {}
        self._opened = {p: opened[p] for p in self.recent_files if isinstance(opened.get(p), str)}

        theme = data.get("theme")
        self.theme = theme if theme in self.THEMES else self.DEFAULT_THEME
        self.settings = AppSettings.from_saved(data.get("settings"))
        hidden = data.get("hidden_plugins")
        hidden = hidden if isinstance(hidden, list) else []
        self.hidden_plugins = frozenset(key for key in hidden if isinstance(key, str))

    def save(self) -> bool:
        """Write the state to disk. Returns False if the disk refused it."""
        data = {
            "recent_files": self.recent_files,
            # Apart from the list, so older versions of the app can still read that
            "recent_times": {p: t for p, t in self._opened.items() if p in self.recent_files},
            "theme": self.theme,
            "settings": asdict(self.settings),
            "hidden_plugins": sorted(self.hidden_plugins),
        }
        return JsonStore.write(self.path, data)

    # --- Recent files ---

    def add_recent_file(self, path: str | Path):
        """Put a path at the top of the list, without repeating it."""
        full_path = os.path.abspath(path)
        self.recent_files = [full_path, *self._without(full_path)][: self.MAX_RECENT]
        self._opened[full_path] = datetime.now().isoformat(timespec="seconds")
        self.save()

    def remove_recent_file(self, path: str | Path):
        self.recent_files = self._without(path)
        self.save()

    def get_last_file(self) -> str | None:
        return self.recent_files[0] if self.recent_files else None

    def last_opened(self, path: str) -> datetime | None:
        """When a recent file was opened last, if that was remembered."""
        try:
            return datetime.fromisoformat(self._opened[path])
        except (KeyError, ValueError):
            return None

    def _without(self, path: str | Path) -> list[str]:
        key = self._key(path)
        return [p for p in self.recent_files if self._key(p) != key]

    @staticmethod
    def _key(path: str | Path) -> str:
        """Same value for every spelling of a path (letter case, slashes)."""
        return os.path.normcase(os.path.abspath(path))

    # --- Theme ---

    def get_theme(self) -> str:
        return self.theme

    def set_theme(self, theme: str):
        if theme not in self.THEMES:
            raise ValueError(f"Unknown theme: {theme}")
        self.theme = theme
        self.save()

    # --- Plugins ---

    def set_hidden_plugins(self, keys: frozenset[str]):
        self.hidden_plugins = keys
        self.save()

    # --- Other settings ---

    def set_settings(self, settings: AppSettings):
        self.settings = settings
        self.save()
