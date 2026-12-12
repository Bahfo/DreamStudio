"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Tree of the Problems panel: a ``QTreeWidget`` without item tooltips whose rows show a muted
secondary text (the folder of a file row) after their own text.
"""

from editor import *

from editor.widgets.QSecondaryTextDelegate import ROLE_SECONDARY, SecondaryTextDelegate

__all__ = ["ROLE_SECONDARY", "ProblemsTree"]


class ProblemsTree(QTreeWidget):
    """
    Problems tree: no item tooltips, themed muted colour for secondary text.

    Attributes:
        secondaryColor: Muted text colour (``qproperty-secondaryColor`` in each theme) used for
            folders, counts and locations.
    """

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._secondary = QColor("#808080")
        self.setItemDelegate(SecondaryTextDelegate(self))

    def get_secondary_color(self) -> QColor:
        """Return the muted text colour."""
        return QColor(self._secondary)

    def set_secondary_color(self, color: QColor) -> None:
        """
        Set the muted text colour and recolour the secondary columns.

        Args:
            color: Theme muted text colour.
        """
        self._secondary = QColor(color)
        brush = QBrush(self._secondary)
        for row in range(self.topLevelItemCount()):
            header = self.topLevelItem(row)
            header.setForeground(1, brush)
            for child in range(header.childCount()):
                header.child(child).setForeground(1, brush)
        self.viewport().update()

    secondaryColor = pyqtProperty(QColor, fget=get_secondary_color, fset=set_secondary_color)

    def viewportEvent(self, event: QEvent) -> bool:
        """
        Suppress item tooltips; every other viewport event is handled normally.

        Args:
            event: The viewport event.

        Returns:
            Whether the event was handled.
        """
        if event.type() == QEvent.Type.ToolTip:
            QToolTip.hideText()
            event.ignore()
            return True
        return super().viewportEvent(event)
