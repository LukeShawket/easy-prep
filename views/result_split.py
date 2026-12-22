from PyQt6.QtCore import QEasingCurve, Qt, QVariantAnimation
from PyQt6.QtWidgets import (
    QWIDGETSIZE_MAX,
    QFrame,
    QHBoxLayout,
    QLabel,
    QSplitter,
    QStackedWidget,
    QTabBar,
    QVBoxLayout,
    QWidget,
)

from models.run_log import RunEntry
from views.icons import IconButton
from views.run_log_view import RunLogView
from views.table_view import DataTableView


class ResultSplit(QSplitter):
    """A view with a results panel, which slides up from the bottom.

    The panel has a tab with a log of what was run, and one with the resulting table.
    The table's tab is hidden if there is no such table.
    """

    LOG_TAB = 0
    TABLE_TAB = 1
    HEADER_HEIGHT = 34
    MIN_OPEN_HEIGHT = 160
    DURATION = 160  # milliseconds

    def __init__(self, main: QWidget, parent=None):
        super().__init__(Qt.Orientation.Vertical, parent)
        self.main = main
        self.table_view = DataTableView(for_results=True)
        self.log_view = RunLogView()
        self.has_table = False
        self.is_open = False
        self._open_height = 0  # as the user last left it, 0 for half of the view

        self.setHandleWidth(10)
        self.setChildrenCollapsible(False)
        self.addWidget(main)
        self.addWidget(self._build_panel())
        self.setStretchFactor(0, 1)
        self.setStretchFactor(1, 0)

        self._slide = QVariantAnimation(self)
        self._slide.setDuration(self.DURATION)
        self._slide.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._slide.valueChanged.connect(self._set_panel_height)
        self._slide.finished.connect(self._finish_slide)
        self.clear()

    def _build_panel(self) -> QFrame:
        self.tabs = QTabBar()
        self.tabs.setObjectName("ViewTabs")
        self.tabs.setDrawBase(False)
        self.tabs.setExpanding(False)
        self.tabs.addTab("Log")
        self.tabs.addTab("Result Table")
        self.pages = QStackedWidget()
        self.pages.addWidget(self.log_view)
        self.pages.addWidget(self.table_view)
        self.tabs.currentChanged.connect(self.pages.setCurrentIndex)
        self.tabs.tabBarClicked.connect(self._on_tab_clicked)

        self.title = QLabel()
        self.title.setObjectName("MutedText")
        self.btn_toggle = IconButton("chevron-down", "Collapse the results")
        self.btn_toggle.setObjectName("IconButton")
        self.btn_toggle.setFixedSize(26, 26)
        self.btn_toggle.clicked.connect(self.toggle)

        header = QWidget()
        header.setFixedHeight(self.HEADER_HEIGHT)
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(0, 0, 0, 0)
        header_layout.addWidget(self.tabs)
        header_layout.addStretch()
        header_layout.addWidget(self.title)
        header_layout.addWidget(self.btn_toggle)

        self.panel = QFrame()
        self.panel.setMinimumHeight(self.HEADER_HEIGHT)
        layout = QVBoxLayout(self.panel)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        layout.addWidget(header)
        layout.addWidget(self.pages, 1)
        layout.addStretch()  # keeps the header at the top while the pages are hidden
        return self.panel

    # --- Public API ---

    def open(self, title: str):
        """Show the table in the results panel, under a title."""
        self._show_tabs(title, has_table=True)

    def open_log(self):
        """Show only the log, because there is no table."""
        self._show_tabs("", has_table=False)

    def set_log(self, entries: list[RunEntry]):
        self.log_view.set_entries(entries)

    def _show_tabs(self, title: str, has_table: bool):
        self.title.setText(title)
        self.has_table = has_table
        self.tabs.setTabVisible(self.TABLE_TAB, has_table)
        self.tabs.setCurrentIndex(self.TABLE_TAB if has_table else self.LOG_TAB)
        self.pages.setCurrentIndex(self.tabs.currentIndex())
        self.panel.show()
        if not self.is_open:
            self._set_open(True)

    def clear(self):
        """Take the panel away, since there are no results."""
        self._slide.stop()
        self.is_open = self.has_table = False
        self.panel.hide()

    def toggle(self):
        self._set_open(not self.is_open)

    def _on_tab_clicked(self, index: int):
        if index >= 0 and not self.is_open:
            self.toggle()

    # --- Sliding ---

    def _set_open(self, is_open: bool):
        start = self.panel.height() if self.isVisible() else self.HEADER_HEIGHT
        if is_open:
            self.btn_toggle.set_icon("chevron-down", "Collapse the results")
            start = min(start, self.HEADER_HEIGHT)
        else:
            self.btn_toggle.set_icon("chevron-up", "Expand the results")
            self._open_height = start
        self.is_open = is_open
        self.panel.setMaximumHeight(QWIDGETSIZE_MAX)
        self.pages.hide()  # they would be squashed while the panel slides

        self._slide.stop()
        if not self.isVisible():
            self._finish_slide()
            return
        self._slide.setStartValue(start)
        self._slide.setEndValue(self._target_height())
        self._slide.start()

    def _target_height(self) -> int:
        if not self.is_open:
            return self.HEADER_HEIGHT
        half = self.height() // 2
        height = self._open_height if self._open_height >= self.MIN_OPEN_HEIGHT else half
        return min(height, self.height() * 4 // 5)  # leave some room for the main view

    def _set_panel_height(self, height: int):
        self.setSizes([self.height() - self.handleWidth() - height, height])

    def _finish_slide(self):
        self._set_panel_height(self._target_height())
        self.pages.setVisible(self.is_open)
        if not self.is_open:
            self.panel.setMaximumHeight(self.HEADER_HEIGHT)  # keeps it from being dragged

    def showEvent(self, event):
        super().showEvent(event)
        # Results that arrived while this view was hidden had no size to go by
        if self.is_open and self.panel.height() < self.MIN_OPEN_HEIGHT:
            self._finish_slide()
