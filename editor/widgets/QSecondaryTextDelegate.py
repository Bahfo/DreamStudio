"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Item delegate for tree and list views that draws a muted secondary text (a folder, a hint) right
after an item's own text, as used by the Problems and TODO panels.
"""

from editor import *

#: Item data role holding the muted text drawn after column 0's text.
# NOTE: kept far from UserRole + small offsets, which views use for their own row data.
ROLE_SECONDARY = Qt.ItemDataRole.UserRole + 64

_SECONDARY_GAP_PX = 8


class SecondaryTextDelegate(QStyledItemDelegate):
    """
    Delegate that paints ``ROLE_SECONDARY`` in the view's muted colour after column 0's text.

    The muted colour is the view's ``secondaryColor`` property when it has one (themes set it with
    ``qproperty-secondaryColor``), otherwise the palette's placeholder colour. The text is elided to
    the room left in the cell and switches to the selection text colour on selected rows.
    """

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        """
        Paint the item, then its secondary text.

        Args:
            painter: Active painter.
            option: Style option of the cell.
            index: The cell being painted.
        """
        super().paint(painter, option, index)
        secondary = index.data(ROLE_SECONDARY) if index.column() == 0 else None
        if not secondary:
            return
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        widget = opt.widget
        style = widget.style() if widget is not None else QApplication.style()
        text_rect = style.subElementRect(
            QStyle.SubElement.SE_ItemViewItemText, opt, widget
        )
        metrics = QFontMetrics(opt.font)
        used = metrics.horizontalAdvance(opt.text) + _SECONDARY_GAP_PX + 4
        room = text_rect.width() - used
        if room <= metrics.horizontalAdvance("…") * 2:
            return
        rect = QRect(text_rect.left() + used, text_rect.top(), room, text_rect.height())
        selected = bool(opt.state & QStyle.StateFlag.State_Selected)
        if selected:
            color = opt.palette.color(QPalette.ColorRole.HighlightedText)
            color.setAlpha(190)
        else:
            color = getattr(widget, "secondaryColor", None) or opt.palette.color(
                QPalette.ColorRole.PlaceholderText
            )
        font = QFont(opt.font)
        font.setBold(False)
        painter.save()
        painter.setFont(font)
        painter.setPen(QColor(color))
        elided = QFontMetrics(font).elidedText(
            str(secondary), Qt.TextElideMode.ElideMiddle, rect.width()
        )
        painter.drawText(
            rect, int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), elided
        )
        painter.restore()
