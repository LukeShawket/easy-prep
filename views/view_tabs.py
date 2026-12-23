from PyQt6.QtCore import QSize, Qt
from PyQt6.QtWidgets import QTabBar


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
        for label in labels:
            self.addTab(label)

    def minimumSizeHint(self) -> QSize:
        """Keeps a layout from cutting off a tab."""
        return super().minimumSizeHint() if self._can_scroll else self.sizeHint()
