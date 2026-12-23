from dataclasses import asdict, dataclass
from pathlib import Path
from string import Template

from PyQt6.QtCore import QObject, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QPalette
from PyQt6.QtWidgets import QApplication

ICONS_DIR = Path(__file__).resolve().parent.parent / "assets" / "icons"


@dataclass(frozen=True)
class ThemeColors:
    """Every color the app uses. Each field is a $name in the stylesheet below."""

    bg: str
    surface: str
    row_alt: str
    hover: str
    border: str
    border_strong: str
    text: str
    heading: str
    subtle: str
    muted: str
    accent: str
    accent_hover: str
    accent_soft: str
    on_accent: str
    active: str
    drop_active: str
    found: str
    error: str
    warning: str
    danger: str
    syntax: dict[str, str]  # SQL token type -> color


THEMES = {
    "dark": ThemeColors(
        bg="#1e1e2e",
        surface="#181825",
        row_alt="#242436",
        hover="#313244",
        border="#313244",
        border_strong="#45475a",
        text="#e2e8f0",
        heading="#f8fafc",
        subtle="#cbd5e1",
        muted="#94a3b8",
        accent="#3b82f6",
        accent_hover="#2563eb",
        accent_soft="#89b4fa",
        on_accent="#ffffff",
        active="#60a5fa",
        drop_active="#1e293b",
        found="#6b5518",
        error="#f38ba8",
        warning="#f9e2af",
        danger="#dc2626",
        syntax={
            "KEYWORD": "#569cd6",
            "PAGINATION": "#4ec9b0",
            "CONTROL_FLOW": "#c586c0",
            "FUNCTION": "#dcdcaa",
            "LOGICAL": "#9cdcfe",
            "STRING": "#ce9178",
            "COMMENT": "#6a9955",
            "NUMBER": "#b5cea8",
            "OPERATOR": "#d4d4d4",
        },
    ),
    "light": ThemeColors(
        bg="#f8fafc",
        surface="#ffffff",
        row_alt="#f1f5f9",
        hover="#e2e8f0",
        border="#dbe2ea",
        border_strong="#b6c2d1",
        text="#1e293b",
        heading="#0f172a",
        subtle="#334155",
        muted="#5b6b80",
        accent="#2563eb",
        accent_hover="#1d4ed8",
        accent_soft="#60a5fa",
        on_accent="#ffffff",
        active="#1d4ed8",
        drop_active="#dbeafe",
        found="#fde68a",
        error="#b91c1c",
        warning="#b45309",
        danger="#dc2626",
        syntax={
            "KEYWORD": "#0000ff",
            "PAGINATION": "#267f99",
            "CONTROL_FLOW": "#af00db",
            "FUNCTION": "#795e26",
            "LOGICAL": "#001080",
            "STRING": "#a31515",
            "COMMENT": "#008000",
            "NUMBER": "#098658",
            "OPERATOR": "#1e293b",
        },
    ),
}

_STYLESHEET = Template("""
QMainWindow, QWidget {
    background-color: $bg;
    color: $text;
    font-family: "Segoe UI", sans-serif;
    font-size: 13px;
}

QWidget#HeaderBar {
    background-color: $surface;
    border-bottom: 1px solid $border;
}

QFrame#DialogFrame {
    border: 1px solid $border_strong;
}

QLabel#WindowTitle {
    font-size: 14px;
    font-weight: 600;
    background: transparent;
}

QPushButton#WinControl, QPushButton#WinClose, QPushButton#BarButton {
    border: none;
    padding: 0px;
}

QPushButton#WinClose:hover {
    background-color: $danger;
    color: $on_accent;
}

QLabel#AppIcon {
    background: transparent;
}

QPushButton {
    background-color: transparent;
    border: 1px solid $border_strong;
    border-radius: 6px;
    padding: 6px 14px;
    color: $text;
}

QPushButton:hover {
    background-color: $hover;
    border-color: $accent_soft;
}

QPushButton#PrimaryButton {
    background-color: $accent;
    border: 1px solid $accent;
    color: $on_accent;
    font-weight: 600;
}

QPushButton#PrimaryButton:hover {
    background-color: $accent_hover;
}

QPushButton#DangerButton {
    background-color: $danger;
    border: 1px solid $danger;
    color: $on_accent;
    font-weight: 600;
}

QPushButton#DangerButton:hover {
    border-color: $text;
}

QPushButton:disabled, QCheckBox:disabled, QRadioButton:disabled {
    color: $muted;
}

QStatusBar {
    background-color: $surface;
    border-top: 1px solid $border;
    color: $muted;
}

QStatusBar::item {
    border: none;
}

QWidget#LogBar {
    background: transparent;
}

QLabel#LogMessage[level="WARNING"] {
    color: $warning;
}

QLabel#LogMessage[level="ERROR"] {
    color: $error;
    font-weight: 600;
}

QLabel, QCheckBox {
    background: transparent;
}

QLineEdit, QComboBox, QPlainTextEdit, QAbstractSpinBox {
    background-color: $surface;
    border: 1px solid $border_strong;
    border-radius: 6px;
    padding: 6px 10px;
    color: $text;
    selection-background-color: $accent;
    selection-color: $on_accent;
}

QLineEdit:focus, QComboBox:focus, QPlainTextEdit:focus, QAbstractSpinBox:focus {
    border-color: $accent;
}

QComboBox::drop-down {
    border: none;
    width: 24px;
}

QComboBox::down-arrow {
    image: url("$icons/combo-arrow.svg");
    width: 14px;
    height: 14px;
}

QCheckBox::indicator, QListWidget#CheckList::indicator {
    width: 14px;
    height: 14px;
    border: 1px solid $border_strong;
    border-radius: 4px;
    background-color: $surface;
}

QCheckBox::indicator:hover, QListWidget#CheckList::indicator:hover {
    border-color: $accent_soft;
}

QCheckBox::indicator:checked, QListWidget#CheckList::indicator:checked {
    background-color: $accent;
    border-color: $accent;
    image: url("$icons/checkbox-check.svg");
}

QAbstractSpinBox::up-button, QAbstractSpinBox::down-button {
    subcontrol-origin: border;
    width: 24px;
    border: none;
    background: transparent;
}

QAbstractSpinBox::up-button {
    subcontrol-position: top right;
}

QAbstractSpinBox::down-button {
    subcontrol-position: bottom right;
}

QAbstractSpinBox::up-arrow {
    image: url("$icons/spin-up.svg");
    width: 12px;
    height: 12px;
}

QAbstractSpinBox::down-arrow, QDateTimeEdit::down-arrow {
    image: url("$icons/combo-arrow.svg");
    width: 12px;
    height: 12px;
}

QDateTimeEdit::drop-down {
    subcontrol-origin: border;
    subcontrol-position: center right;
    width: 24px;
    border: none;
}

QCalendarWidget QToolButton {
    background: transparent;
    color: $text;
    border-radius: 4px;
    padding: 4px 8px;
}

QCalendarWidget QToolButton:hover {
    background-color: $hover;
}

QCalendarWidget QAbstractItemView {
    background-color: $surface;
    alternate-background-color: $surface;
    selection-background-color: $accent;
    selection-color: $on_accent;
}

QRadioButton {
    background: transparent;
    spacing: 8px;
}

QRadioButton::indicator {
    width: 14px;
    height: 14px;
    border: 1px solid $border_strong;
    border-radius: 8px;
    background-color: $surface;
}

QRadioButton::indicator:hover {
    border-color: $accent_soft;
}

QRadioButton::indicator:checked {
    border-color: $accent;
    background-color: qradialgradient(
        cx: 0.5, cy: 0.5, radius: 0.5, fx: 0.5, fy: 0.5,
        stop: 0 $on_accent, stop: 0.4 $on_accent, stop: 0.5 $accent, stop: 1 $accent
    );
}

QSlider {
    background: transparent;
}

QSlider::groove:horizontal {
    height: 4px;
    border-radius: 2px;
    background-color: $border_strong;
}

QSlider::sub-page:horizontal {
    border-radius: 2px;
    background-color: $accent;
}

QSlider::handle:horizontal {
    width: 16px;
    height: 16px;
    margin: -6px 0px;
    border-radius: 8px;
    background-color: $accent;
}

QSlider::handle:horizontal:hover {
    background-color: $accent_hover;
}

QListWidget#CheckList {
    background-color: $surface;
    border: 1px solid $border_strong;
    border-radius: 6px;
    padding: 4px;
    outline: none;
}

QListWidget#CheckList::item {
    padding: 4px;
    border-radius: 4px;
}

QListWidget#CheckList::item:hover {
    background-color: $hover;
}

QListWidget#CheckList::item:disabled {
    color: $muted;
}

QListWidget#CheckList::indicator:disabled {
    background-color: $hover;
    border-color: $border;
}

QListWidget#ConnectionList {
    background-color: $surface;
    border: 1px solid $border;
    border-radius: 6px;
    padding: 4px;
    outline: none;
}

QListWidget#ConnectionList::item {
    padding: 7px 6px;
    border-radius: 4px;
}

QListWidget#ConnectionList::item:hover {
    background-color: $row_alt;
}

QListWidget#ConnectionList::item:selected {
    background-color: $hover;
    color: $heading;
}

QComboBox QAbstractItemView {
    background-color: $surface;
    border: 1px solid $border_strong;
    color: $text;
    selection-background-color: $accent;
    selection-color: $on_accent;
}

QPlainTextEdit#SqlText {
    font-family: "Consolas", monospace;
    font-size: ${editor_font_size}px;
    border-color: $border;
    padding: 8px;
}

QGroupBox {
    border: 1px solid $border;
    border-radius: 6px;
    margin-top: 10px;
    padding-top: 8px;
}

QGroupBox::title {
    subcontrol-origin: margin;
    left: 10px;
    color: $subtle;
}

QScrollArea#FormScroll, QWidget#FormContainer, QWidget#FormInput {
    background: transparent;
}

QFrame#FormCard {
    background-color: $bg;
    border: 1px solid $border;
    border-radius: 10px;
}

QLabel#FormTitle {
    font-size: 20px;
    font-weight: bold;
    color: $heading;
}

QToolTip {
    background-color: $surface;
    border: 1px solid $border_strong;
    color: $text;
    padding: 4px;
}

QTableView {
    background-color: $bg;
    alternate-background-color: $row_alt;
    gridline-color: $border;
    border: 1px solid $border;
    border-radius: 6px;
    selection-background-color: $accent;
    selection-color: $on_accent;
}

QHeaderView::section {
    background-color: $surface;
    color: $subtle;
    padding: 6px 8px;
    border: none;
    border-right: 1px solid $border;
    border-bottom: 1px solid $border;
    font-weight: 600;
}

QTableCornerButton::section {
    background-color: $surface;
    border: none;
    border-right: 1px solid $border;
    border-bottom: 1px solid $border;
}

QLabel#HeroTitle {
    font-size: 26px;
    font-weight: bold;
    color: $heading;
}

QLabel#DropTitle {
    font-size: 18px;
    font-weight: 600;
}

QLabel#ItemTitle {
    font-weight: 600;
}

QLabel#ErrorText {
    font-size: 12px;
    color: $error;
}

QLabel#WarningText {
    font-size: 12px;
    color: $warning;
}

QFrame#Divider {
    background-color: $border;
    border: none;
}

QLabel#SectionTitle {
    font-size: 14px;
    font-weight: 600;
    color: $subtle;
    background: transparent;
}

QLabel#TileValue {
    font-size: 22px;
    font-weight: 600;
    color: $heading;
}

QLabel#MutedText {
    color: $muted;
    background: transparent;
}

QFrame#DropZone {
    background-color: $surface;
    border: 2px dashed $border_strong;
    border-radius: 12px;
}

QFrame#DropZone[dragging="true"] {
    border-color: $accent;
    background-color: $drop_active;
}

QFrame#Card {
    background-color: $surface;
    border: 1px solid $border;
    border-radius: 10px;
}

QPushButton#IconButton {
    padding: 0px;
}

QPushButton#RowButton {
    border: 1px solid transparent;
    padding: 0px;
}

QPushButton#RowButton:hover {
    background-color: transparent;
}

QPushButton#RowButton[highlighted="true"] {
    background-color: $hover;
}

QPushButton#RowButton:pressed {
    background-color: $border_strong;
}

QTabBar#ViewTabs {
    background: transparent;
    border: none;
}

QTabBar#ViewTabs::tab {
    background: transparent;
    color: $muted;
    border: none;
    border-bottom: 2px solid transparent;
    padding: 5px 10px;
    margin-right: 2px;
}

QTabBar#ViewTabs::tab:hover {
    color: $text;
    background-color: $hover;
}

QTabBar#ViewTabs::tab:selected {
    color: $heading;
    border-bottom-color: $accent;
}

QTabBar#ViewTabs::tab:disabled {
    color: $border_strong;
}

QPushButton#TabClose {
    border: none;
    padding: 0px;
    border-radius: 4px;
}

QPushButton#TabClose:hover {
    background-color: $border_strong;
}

QPushButton#RowButton:focus {
    border-color: $accent;
}

QTreeWidget#DatabaseTree {
    background-color: $surface;
    border: none;
    outline: none;
}

QTreeWidget#DatabaseTree::item {
    padding: 3px 4px;
}

QTreeWidget#DatabaseTree::item:hover {
    background-color: $row_alt;
}

QTreeWidget#DatabaseTree::item:selected {
    background-color: $hover;
    color: $heading;
}

QScrollBar {
    background: transparent;
    border: none;
}

QScrollBar:vertical {
    width: 10px;
}

QScrollBar:horizontal {
    height: 10px;
}

QScrollBar::handle {
    background-color: $border_strong;
    border-radius: 4px;
    margin: 1px;
}

QScrollBar::handle:hover {
    background-color: $muted;
}

QScrollBar::handle:vertical {
    min-height: 28px;
}

QScrollBar::handle:horizontal {
    min-width: 28px;
}

QScrollBar::add-line, QScrollBar::sub-line {
    width: 0px;
    height: 0px;
}

QScrollBar::add-page, QScrollBar::sub-page {
    background: transparent;
}

QListWidget#CompletionPopup {
    background-color: $surface;
    border: 1px solid $border_strong;
    border-radius: 6px;
    padding: 3px;
    outline: none;
}

QListWidget#CompletionPopup::item {
    padding: 3px 4px;
    border-radius: 4px;
}

QListWidget#CompletionPopup::item:selected {
    background-color: $hover;
    color: $heading;
}

QSplitter::handle:horizontal {
    background-color: $hover;
    border-radius: 2px;
    margin: 0px 5px;
}

QSplitter::handle:horizontal:hover {
    background-color: $accent;
}

QSplitter::handle:vertical {
    background-color: $hover;
    border-radius: 2px;
    margin: 4px 0px;
}

QSplitter::handle:vertical:hover {
    background-color: $accent;
}

QPushButton::menu-indicator {
    subcontrol-origin: padding;
    subcontrol-position: center right;
    right: 8px;
}

QMenu::item:disabled {
    color: $muted;
}

QPushButton#BarButton::menu-indicator {
    image: none;
    width: 0px;
}

QPushButton#ActionsButton {
    padding-right: 26px;
}

QMenu {
    background-color: $surface;
    border: 1px solid $border_strong;
    padding: 4px;
}

QMenu::item {
    background: transparent;
    padding: 7px 20px 7px 10px;
    border-radius: 4px;
}

QMenu::item:selected {
    background-color: $accent;
    color: $on_accent;
}
""")


class ThemeManager(QObject):
    """Holds the active theme and applies it to every window of the app.

    Widgets are styled by the stylesheet through their object names. Anything
    painted in code reads `colors` and repaints on `changed`.
    """

    changed = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.name = "dark"
        self.editor_font_size = 15

    @property
    def colors(self) -> ThemeColors:
        return THEMES[self.name]

    def apply(self, name: str):
        """Switch the whole app to a theme. Needs a running QApplication."""
        self.name = name
        app = QApplication.instance()
        # Native parts, such as check boxes and scroll bars, follow the color scheme
        app.styleHints().setColorScheme(
            Qt.ColorScheme.Light if name == "light" else Qt.ColorScheme.Dark
        )
        app.setPalette(self._palette())
        app.setStyleSheet(
            _STYLESHEET.substitute(
                asdict(self.colors),
                icons=ICONS_DIR.as_posix(),
                editor_font_size=self.editor_font_size,
            )
        )
        self.changed.emit()

    def set_editor_font_size(self, size: int):
        """Change the text size of the SQL editor, in pixels."""
        self.editor_font_size = size
        self.apply(self.name)

    def _palette(self) -> QPalette:
        colors = self.colors
        palette = QPalette()
        for role, color in (
            (QPalette.ColorRole.Window, colors.bg),
            (QPalette.ColorRole.WindowText, colors.text),
            (QPalette.ColorRole.Base, colors.surface),
            (QPalette.ColorRole.AlternateBase, colors.row_alt),
            (QPalette.ColorRole.Text, colors.text),
            (QPalette.ColorRole.Button, colors.surface),
            (QPalette.ColorRole.ButtonText, colors.text),
            (QPalette.ColorRole.PlaceholderText, colors.muted),
            (QPalette.ColorRole.Highlight, colors.accent),
            (QPalette.ColorRole.Accent, colors.accent),
            (QPalette.ColorRole.HighlightedText, colors.on_accent),
            (QPalette.ColorRole.ToolTipBase, colors.surface),
            (QPalette.ColorRole.ToolTipText, colors.text),
        ):
            palette.setColor(role, QColor(color))
        return palette


theme_manager = ThemeManager()
