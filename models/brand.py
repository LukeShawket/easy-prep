"""What the app is called. Folders and files that older versions made keep their names."""

from pathlib import Path

APP_NAME = "Retlik"
APP_ID = "LukeShawket.Retlik"  # what Windows groups the app's windows by
APP_ICON = Path(__file__).resolve().parent.parent / "assets" / "app-icon.png"
