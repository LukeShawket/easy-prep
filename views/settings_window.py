from collections.abc import Iterable
from dataclasses import replace

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QCheckBox, QComboBox, QHBoxLayout, QLabel, QSpinBox, QWidget

from models.brand import APP_NAME, APP_VERSION
from models.settings import AppSettings
from views.frameless_dialog import FramelessDialog


class SettingsWindow(FramelessDialog):
    """App settings. Changes are saved at once, so there is nothing to confirm."""

    theme_selected = pyqtSignal(str)
    settings_changed = pyqtSignal(object)  # the new AppSettings

    INPUT_WIDTH = 120

    def __init__(
        self, themes: Iterable[str], current_theme: str, settings: AppSettings, parent=None
    ):
        super().__init__("Settings", parent)
        self.setFixedWidth(440)
        self.settings = settings

        self._add_heading("Appearance")
        self.theme_combo = QComboBox()
        for theme in themes:
            self.theme_combo.addItem(theme.capitalize(), theme)
        self.theme_combo.setCurrentIndex(self.theme_combo.findData(current_theme))
        self.theme_combo.currentIndexChanged.connect(
            lambda: self.theme_selected.emit(self.theme_combo.currentData())
        )
        self._add_row("Theme", self.theme_combo)

        self.font_size = QSpinBox()
        self.font_size.setRange(settings.MIN_FONT_SIZE, settings.MAX_FONT_SIZE)
        self.font_size.setSuffix(" px")
        self.font_size.setValue(settings.editor_font_size)
        self.font_size.valueChanged.connect(lambda size: self._change(editor_font_size=size))
        self._add_row("SQL editor text size", self.font_size)

        self.start_window = QComboBox()
        for mode in settings.START_WINDOW_CHOICES:
            self.start_window.addItem(mode.capitalize(), mode)
        self.start_window.setCurrentIndex(self.start_window.findData(settings.start_window))
        self.start_window.currentIndexChanged.connect(
            lambda: self._change(start_window=self.start_window.currentData())
        )
        self._add_row("Window when the app starts", self.start_window)

        self._add_heading("Tables")
        self.page_rows = QComboBox()
        for rows in settings.PAGE_ROWS_CHOICES:
            self.page_rows.addItem(f"{rows:,}", rows)
        self.page_rows.setCurrentIndex(self.page_rows.findData(settings.page_rows))
        self.page_rows.currentIndexChanged.connect(
            lambda: self._change(page_rows=self.page_rows.currentData())
        )
        self._add_row("Rows shown per page", self.page_rows)

        self._add_heading("Quick export")
        self.quick_export_rows = QComboBox()
        for rows in settings.QUICK_EXPORT_CHOICES:
            self.quick_export_rows.addItem(f"{rows.capitalize()} rows", rows)
        self.quick_export_rows.setCurrentIndex(
            self.quick_export_rows.findData(settings.quick_export_rows)
        )
        self.quick_export_rows.currentIndexChanged.connect(
            lambda: self._change(quick_export_rows=self.quick_export_rows.currentData())
        )
        self._add_row("Rows to export", self.quick_export_rows)
        note = QLabel(
            "Visible rows are those on the page you see. All rows are those of every page. "
            "Both keep your filter and sorting."
        )
        note.setObjectName("MutedText")
        note.setWordWrap(True)
        self.body.addWidget(note)

        self._add_heading("Messages")
        self.show_log_bar = QCheckBox("Show the bar with messages and errors at the bottom")
        self.show_log_bar.setChecked(settings.show_log_bar)
        self.show_log_bar.toggled.connect(self._on_bar_toggled)
        self.body.addWidget(self.show_log_bar)

        self.log_bar_on_error = QCheckBox("While it is hidden, still show it for errors")
        self.log_bar_on_error.setChecked(settings.log_bar_on_error)
        self.log_bar_on_error.setEnabled(not settings.show_log_bar)
        self.log_bar_on_error.toggled.connect(
            lambda is_on: self._change(log_bar_on_error=is_on)
        )
        self.body.addWidget(self.log_bar_on_error)

        self.body.addSpacing(8)
        version = QLabel(f"{APP_NAME} {APP_VERSION}")
        version.setObjectName("MutedText")
        self.body.addWidget(version)
        self.body.addSpacing(8)

    def _add_heading(self, text: str):
        if self.body.count():
            self.body.addSpacing(8)
        heading = QLabel(text)
        heading.setObjectName("SectionTitle")
        self.body.addWidget(heading)

    def _add_row(self, label: str, widget: QWidget):
        widget.setAccessibleName(label)
        widget.setFixedWidth(self.INPUT_WIDTH)
        row = QHBoxLayout()
        row.addWidget(QLabel(label))
        row.addStretch()
        row.addWidget(widget)
        self.body.addLayout(row)

    def _on_bar_toggled(self, is_on: bool):
        self.log_bar_on_error.setEnabled(not is_on)  # it only matters while the bar is hidden
        self._change(show_log_bar=is_on)

    def _change(self, **values):
        self.settings = replace(self.settings, **values)
        self.settings_changed.emit(self.settings)
