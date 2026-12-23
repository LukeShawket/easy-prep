from PyQt6.QtCore import QSize, Qt
from PyQt6.QtWidgets import QTabBar

from views.icons import themed_icon
from views.theme import theme_manager


class ViewTabs(QTabBar):
    """The row of tabs above a group of views, used everywhere in the app.

    All tabs are side by side and as wide as their text. Only a row that can grow without
    end, such as that of the SQL scripts, may scroll.
    """

    def __init__(self, *labels: str, can_scroll: bool = False):
        super().__init__()
        self._can_scroll = can_scroll
        self.setObjectName("ViewTabs")
        self.setDrawBase(False)
        self.setExpanding(False)
        self.setUsesScrollButtons(can_scroll)
        self.setElideMode(Qt.TextElideMode.ElideRight if can_scroll else Qt.TextElideMode.ElideNone)
        self._icons: list[str] = []
        for label in labels:
            self.addTab(label)

    def set_icons(self, *names: str):
        """Give the tabs icons, which follow the theme."""
        if not self._icons:
            theme_manager.changed.connect(self._draw_icons)
        self._icons = list(names)
        self._draw_icons()

    def _draw_icons(self):
        for index, name in enumerate(self._icons):
            self.setTabIcon(index, themed_icon(name))

    def minimumSizeHint(self) -> QSize:
        """Keeps a layout from cutting off a tab."""
        return super().minimumSizeHint() if self._can_scroll else self.sizeHint()
