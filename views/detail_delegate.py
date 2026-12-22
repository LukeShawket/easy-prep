from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import QStyle, QStyledItemDelegate, QStyleOptionViewItem

from views.theme import theme_manager

DETAIL_ROLE = Qt.ItemDataRole.UserRole + 1


class DetailDelegate(QStyledItemDelegate):
    """Draws an item's DETAIL_ROLE text, such as a column's type, dimmed after its name."""

    GAP = 8

    def paint(self, painter, option, index):
        super().paint(painter, option, index)
        detail = index.data(DETAIL_ROLE)
        if not detail:
            return

        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        area = opt.widget.style().subElementRect(
            QStyle.SubElement.SE_ItemViewItemText, opt, opt.widget
        )
        area.setLeft(area.left() + opt.fontMetrics.horizontalAdvance(opt.text) + self.GAP)
        area.setRight(option.rect.right())
        if area.width() < 2 * self.GAP:
            return

        painter.save()
        painter.setFont(option.font)
        painter.setPen(QColor(theme_manager.colors.muted))
        text = opt.fontMetrics.elidedText(detail, Qt.TextElideMode.ElideRight, area.width())
        painter.drawText(area, Qt.AlignmentFlag.AlignVCenter, text)
        painter.restore()
