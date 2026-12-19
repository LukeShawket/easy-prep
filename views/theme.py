DARK_THEME = """
QMainWindow, QWidget {
    background-color: #1e1e2e;
    color: #e2e8f0;
    font-family: "Segoe UI", sans-serif;
    font-size: 13px;
}

QFrame#HeaderBar {
    background-color: #181825;
    border-bottom: 1px solid #313244;
}

QLabel#AppTitle {
    font-size: 22px;
    font-weight: bold;
    color: #f8fafc;
}

QPushButton {
    background-color: transparent;
    border: 1px solid #45475a;
    border-radius: 6px;
    padding: 6px 14px;
    color: #e2e8f0;
}

QPushButton:hover {
    background-color: #313244;
    border-color: #89b4fa;
}

QPushButton#PrimaryButton {
    background-color: #3b82f6;
    border: 1px solid #3b82f6;
    color: #ffffff;
    font-weight: 600;
}

QPushButton#PrimaryButton:hover {
    background-color: #2563eb;
}

QStatusBar {
    background-color: #181825;
    border-top: 1px solid #313244;
    color: #94a3b8;
}

QProgressBar {
    border: 1px solid #45475a;
    border-radius: 4px;
    background-color: #181825;
    max-width: 180px;
    max-height: 12px;
}

QProgressBar::chunk {
    background-color: #3b82f6;
    border-radius: 3px;
}

QLineEdit {
    background-color: #181825;
    border: 1px solid #45475a;
    border-radius: 6px;
    padding: 6px 10px;
    color: #e2e8f0;
}

QLineEdit:focus {
    border-color: #3b82f6;
}

QTableView {
    background-color: #1e1e2e;
    alternate-background-color: #242436;
    gridline-color: #313244;
    border: 1px solid #313244;
    border-radius: 6px;
    selection-background-color: #3b82f6;
    selection-color: #ffffff;
}

QHeaderView::section {
    background-color: #181825;
    color: #cbd5e1;
    padding: 6px 8px;
    border: none;
    border-right: 1px solid #313244;
    border-bottom: 1px solid #313244;
    font-weight: 600;
}

QTableCornerButton::section {
    background-color: #181825;
    border: none;
    border-right: 1px solid #313244;
    border-bottom: 1px solid #313244;
}

QLabel#HeroTitle {
    font-size: 26px;
    font-weight: bold;
    color: #f8fafc;
}

QLabel#SectionTitle {
    font-size: 14px;
    font-weight: 600;
    color: #cbd5e1;
}

QLabel#MutedText {
    color: #94a3b8;
    background: transparent;
}

QFrame#DropZone {
    background-color: #181825;
    border: 2px dashed #45475a;
    border-radius: 12px;
}

QFrame#DropZone[dragging="true"] {
    border-color: #3b82f6;
    background-color: #1e293b;
}

QFrame#Card {
    background-color: #181825;
    border: 1px solid #313244;
    border-radius: 10px;
}
"""