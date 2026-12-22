from functools import lru_cache

from PyQt6.QtCore import QByteArray, QSize, Qt
from PyQt6.QtGui import QIcon, QPainter, QPixmap
from PyQt6.QtSvg import QSvgRenderer
from PyQt6.QtWidgets import QLabel, QPushButton

from views.theme import ICONS_DIR, theme_manager

SCALE = 3  # drawn larger so icons stay sharp on high-DPI screens


@lru_cache(maxsize=None)
def _render(name: str, color: str, size: int) -> QPixmap:
    svg = (ICONS_DIR / f"{name}.svg").read_text(encoding="utf-8")
    renderer = QSvgRenderer(QByteArray(svg.replace("currentColor", color).encode()))
    pixmap = QPixmap(size * SCALE, size * SCALE)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    renderer.render(painter)
    painter.end()
    pixmap.setDevicePixelRatio(SCALE)
    return pixmap


def themed_pixmap(name: str, size: int, color_role: str = "text") -> QPixmap:
    """An icon from assets/icons in a color of the active theme."""
    return _render(name, getattr(theme_manager.colors, color_role), size)


def themed_icon(name: str, color_role: str = "text") -> QIcon:
    return QIcon(themed_pixmap(name, 16, color_role))


class IconButton(QPushButton):
    """Button with a one-color icon that follows the theme, and a tooltip."""

    def __init__(
        self, icon: str, tooltip: str, text: str = "", primary: bool = False, parent=None
    ):
        super().__init__(text, parent)
        self._color_role = "on_accent" if primary else "text"
        if primary:
            self.setObjectName("PrimaryButton")
        self.setIconSize(QSize(16, 16))
        self.set_icon(icon, tooltip)
        theme_manager.changed.connect(self._draw_icon)

    def set_icon(self, icon: str, tooltip: str):
        self._icon_name = icon
        self._draw_icon()
        self.setToolTip(tooltip)
        if not self.text():
            self.setAccessibleName(tooltip)

    def _draw_icon(self):
        icon = themed_icon(self._icon_name, self._color_role)
        faded = themed_pixmap(self._icon_name, 16, "border_strong")
        icon.addPixmap(faded, QIcon.Mode.Disabled)
        self.setIcon(icon)


class IconLabel(QLabel):
    """A decorative icon that follows the theme."""

    def __init__(self, icon: str, size: int = 16, parent=None):
        super().__init__(parent)
        self._size = size
        self.set_icon(icon)
        theme_manager.changed.connect(self._draw_icon)

    def set_icon(self, icon: str, color_role: str = "muted"):
        self._icon_name = icon
        self._color_role = color_role
        self._draw_icon()

    def _draw_icon(self):
        self.setPixmap(themed_pixmap(self._icon_name, self._size, self._color_role))
