from PyQt6.QtCore import Qt
from PyQt6.QtGui import QPageLayout, QTextDocument, QTextOption
from PyQt6.QtPrintSupport import QPrintDialog, QPrinter, QPrintPreviewWidget
from PyQt6.QtWidgets import QApplication, QDialog, QHBoxLayout, QLabel

from views.frameless_dialog import FramelessDialog
from views.icons import IconButton


class PrintDialog(FramelessDialog):
    """Preview of a page of HTML, from which it can be printed.

    Accepted once it was sent to the printer.
    """

    def __init__(self, html: str, name: str, landscape: bool = False, parent=None):
        super().__init__("Print", parent)
        self.resize(860, 720)

        self.document = QTextDocument(self)
        wrapping = QTextOption()
        wrapping.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        self.document.setDefaultTextOption(wrapping)
        self.document.setHtml(html)

        self.printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        self.printer.setDocName(name)
        self.printer.setPageOrientation(self._orientation(landscape))
        self.preview = QPrintPreviewWidget(self.printer)
        self.preview.paintRequested.connect(self._draw)
        self.preview.previewChanged.connect(self._update_pages)

        self.body.addLayout(self._build_toolbar())
        self.body.addWidget(self.preview, 1)
        self.body.addLayout(self._build_buttons())
        self.preview.fitToWidth()

    def _build_toolbar(self) -> QHBoxLayout:
        portrait = IconButton("rectangle-vertical", "Print on upright pages", "Portrait")
        portrait.clicked.connect(lambda: self._set_landscape(False))
        landscape = IconButton("rectangle-horizontal", "Print on sideways pages", "Landscape")
        landscape.clicked.connect(lambda: self._set_landscape(True))
        zoom_out = IconButton("minus", "Zoom out")
        zoom_out.clicked.connect(lambda: self.preview.zoomOut())
        zoom_in = IconButton("plus", "Zoom in")
        zoom_in.clicked.connect(lambda: self.preview.zoomIn())

        self.btn_previous = IconButton("chevron-left", "Previous page")
        self.btn_previous.clicked.connect(lambda: self._go_to(self.preview.currentPage() - 1))
        self.page_label = QLabel()
        self.page_label.setObjectName("MutedText")
        self.btn_next = IconButton("chevron-right", "Next page")
        self.btn_next.clicked.connect(lambda: self._go_to(self.preview.currentPage() + 1))

        toolbar = QHBoxLayout()
        for widget in (portrait, landscape, zoom_out, zoom_in):
            widget.setAutoDefault(False)
            toolbar.addWidget(widget)
        toolbar.addStretch()
        for widget in (self.btn_previous, self.page_label, self.btn_next):
            toolbar.addWidget(widget)
        self.btn_previous.setAutoDefault(False)
        self.btn_next.setAutoDefault(False)
        return toolbar

    def _build_buttons(self) -> QHBoxLayout:
        cancel = IconButton("x", "Close without printing", "Cancel")
        cancel.setAutoDefault(False)
        cancel.clicked.connect(self.reject)
        choose = IconButton("printer", "Choose a printer and print", "Print...", primary=True)
        choose.setDefault(True)
        choose.clicked.connect(self._print)

        self.error_label = QLabel()
        self.error_label.setObjectName("ErrorText")
        self.error_label.setWordWrap(True)

        buttons = QHBoxLayout()
        buttons.addWidget(self.error_label, 1)
        buttons.addWidget(cancel)
        buttons.addWidget(choose)
        return buttons

    def _set_landscape(self, landscape: bool):
        self.preview.setOrientation(self._orientation(landscape))

    @staticmethod
    def _orientation(landscape: bool) -> QPageLayout.Orientation:
        return QPageLayout.Orientation.Landscape if landscape else QPageLayout.Orientation.Portrait

    def _draw(self, printer: QPrinter):
        """Lay out and draw every page, which takes a few seconds for long tables."""
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            self.document.print(printer)
        finally:
            QApplication.restoreOverrideCursor()

    def _go_to(self, page: int):
        self.preview.setCurrentPage(page)
        self._update_pages()

    def _update_pages(self):
        page, count = self.preview.currentPage(), self.preview.pageCount()
        self.page_label.setText(f"Page {page} of {count}")
        self.btn_previous.setEnabled(page > 1)
        self.btn_next.setEnabled(page < count)

    def _print(self):
        if QPrintDialog(self.printer, self).exec() != QDialog.DialogCode.Accepted:
            return
        self._draw(self.printer)
        if self.printer.printerState() == QPrinter.PrinterState.Error:
            self.error_label.setText("The printer reported an error. Nothing may have been printed.")
            return
        self.accept()
