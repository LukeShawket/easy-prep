from dataclasses import dataclass, fields


@dataclass(frozen=True)
class AppSettings:
    """What the user can adjust in the settings window, besides the theme."""

    MIN_FONT_SIZE = 9
    MAX_FONT_SIZE = 32
    PAGE_ROWS_CHOICES = (50, 100, 250, 500, 1000)
    START_WINDOW_CHOICES = ("windowed", "maximized")
    QUICK_EXPORT_CHOICES = ("visible", "all")

    show_log_bar: bool = True
    log_bar_on_error: bool = True  # bring a hidden bar up for as long as it shows an error
    editor_font_size: int = 15
    page_rows: int = 100  # rows that a table shows at a time
    start_window: str = "windowed"  # how the window opens when the app starts
    quick_export_rows: str = "visible"  # those on the page that is shown, or on every page

    @classmethod
    def from_saved(cls, data) -> "AppSettings":
        """Settings from a saved file. Anything missing or unusable gets its default."""
        data = data if isinstance(data, dict) else {}
        usable = {
            field.name: data[field.name]
            for field in fields(cls)
            if type(data.get(field.name)) is type(field.default)
        }
        if usable.get("page_rows") not in cls.PAGE_ROWS_CHOICES:
            usable.pop("page_rows", None)
        if usable.get("start_window") not in cls.START_WINDOW_CHOICES:
            usable.pop("start_window", None)
        if usable.get("quick_export_rows") not in cls.QUICK_EXPORT_CHOICES:
            usable.pop("quick_export_rows", None)
        size = usable.get("editor_font_size", cls.MIN_FONT_SIZE)
        if not cls.MIN_FONT_SIZE <= size <= cls.MAX_FONT_SIZE:
            del usable["editor_font_size"]
        return cls(**usable)
