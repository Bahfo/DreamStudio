"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Tool-window stripe button. Renders as a plain icon button in the
modern chrome and as a classic stripe button (icon
plus rotated or horizontal caption) in the classic chrome.
"""

from typing import Optional

from PyQt6.QtCore import QEvent, QRect, QSize, Qt, pyqtProperty
from PyQt6.QtGui import QColor, QFontMetrics, QIcon, QPainter, QPaintEvent

from editor.widgets.QToolButton import ToolbarButton

STRIPE_ICON = "icon"
STRIPE_LEFT = "left"
STRIPE_RIGHT = "right"
STRIPE_BOTTOM = "bottom"
STRIPE_MODES = (STRIPE_ICON, STRIPE_LEFT, STRIPE_RIGHT, STRIPE_BOTTOM)


class StripeButton(ToolbarButton):
    """Sidebar button that can switch between an icon button and a captioned stripe button.

    In ``STRIPE_LEFT`` the caption reads bottom-to-top, in ``STRIPE_RIGHT`` top-to-bottom, and in
    ``STRIPE_BOTTOM`` it is horizontal; the icon always precedes the caption in reading order.

    Attributes:
        label: Caption painted in the stripe modes.
        classic_stripe: Stripe that adopts the button in the classic chrome (``"bottom"``), or
            ``""`` when it stays on its own sidebar.
        stripe_mode: Current presentation, one of ``STRIPE_MODES``.
    """

    STRIPE_THICKNESS = 30
    STRIPE_ICON_SIZE = 14
    STRIPE_PADDING = 8
    STRIPE_GAP = 5

    def __init__(
        self,
        icon_path: str,
        tooltip: str,
        label: str = "",
        fixed_size: Optional[tuple[int, int]] = None,
        icon_size: tuple[int, int] = (16, 16),
        callback=None,
        classic_stripe: str = "",
    ) -> None:
        super().__init__(
            icon_path=icon_path,
            tooltip=tooltip,
            fixed_size=fixed_size,
            icon_size=icon_size,
            callback=callback,
        )
        self.label = label or tooltip
        self.classic_stripe = classic_stripe
        self.stripe_mode = STRIPE_ICON
        self._icon_fixed_size = QSize(self.minimumSize())
        self._icon_icon_size = QSize(*icon_size)

        self._checked_bg = QColor("#2B2B2B")
        self._hover_bg = QColor("#4B4F51")
        self._text_color = QColor("#BBBBBB")
        self._checked_text_color = QColor("#FFFFFF")

    def get_checked_bg(self) -> QColor:
        """Return the background painted behind a checked stripe button."""
        return self._checked_bg

    def set_checked_bg(self, color: QColor) -> None:
        """Set the background painted behind a checked stripe button.

        Args:
            color: New colour.
        """
        self._checked_bg = QColor(color)
        self.update()

    checked_bg = pyqtProperty(QColor, get_checked_bg, set_checked_bg)

    def get_hover_bg(self) -> QColor:
        """Return the background painted behind a hovered stripe button."""
        return self._hover_bg

    def set_hover_bg(self, color: QColor) -> None:
        """Set the background painted behind a hovered stripe button.

        Args:
            color: New colour.
        """
        self._hover_bg = QColor(color)
        self.update()

    hover_bg = pyqtProperty(QColor, get_hover_bg, set_hover_bg)

    def get_text_color(self) -> QColor:
        """Return the caption colour of an unchecked stripe button."""
        return self._text_color

    def set_text_color(self, color: QColor) -> None:
        """Set the caption colour of an unchecked stripe button.

        Args:
            color: New colour.
        """
        self._text_color = QColor(color)
        self.update()

    text_color = pyqtProperty(QColor, get_text_color, set_text_color)

    def get_checked_text_color(self) -> QColor:
        """Return the caption colour of a checked stripe button."""
        return self._checked_text_color

    def set_checked_text_color(self, color: QColor) -> None:
        """Set the caption colour of a checked stripe button.

        Args:
            color: New colour.
        """
        self._checked_text_color = QColor(color)
        self.update()

    checked_text_color = pyqtProperty(
        QColor, get_checked_text_color, set_checked_text_color
    )

    def set_stripe_mode(self, mode: str) -> None:
        """Switch the button presentation.

        Args:
            mode: One of ``STRIPE_MODES``; unknown values fall back to ``STRIPE_ICON``.
        """
        if mode not in STRIPE_MODES:
            mode = STRIPE_ICON
        self.stripe_mode = mode
        if mode == STRIPE_ICON:
            self.setIconSize(self._icon_icon_size)
            self.setFixedSize(self._icon_fixed_size)
        else:
            self.setIconSize(QSize(self.STRIPE_ICON_SIZE, self.STRIPE_ICON_SIZE))
            length = self.stripe_length()
            if mode == STRIPE_BOTTOM:
                self.setFixedSize(length, self.STRIPE_THICKNESS - 6)
            else:
                self.setFixedSize(self.STRIPE_THICKNESS, length)
        self.update()

    def stripe_length(self) -> int:
        """Return the extent of the button along its stripe.

        Returns:
            Padding, icon, gap and caption width in pixels.
        """
        caption = QFontMetrics(self.font()).horizontalAdvance(self.label)
        icon = 0 if self.icon().isNull() else self.STRIPE_ICON_SIZE + self.STRIPE_GAP
        return self.STRIPE_PADDING * 2 + icon + caption

    def changeEvent(self, event: QEvent) -> None:
        """Re-measure the stripe when the stylesheet changes the caption font.

        Args:
            event: Change event.
        """
        super().changeEvent(event)
        if event.type() == QEvent.Type.FontChange and self.stripe_mode != STRIPE_ICON:
            self.set_stripe_mode(self.stripe_mode)

    def paintEvent(self, event: QPaintEvent) -> None:
        """Paint the stripe presentation, or defer to the icon button in ``STRIPE_ICON``.

        Args:
            event: Paint event.
        """
        if self.stripe_mode == STRIPE_ICON:
            super().paintEvent(event)
            return

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)

        active = self.isChecked() or self.isDown()
        if active:
            painter.fillRect(self.rect(), self._checked_bg)
        elif self.underMouse() and self.isEnabled():
            painter.fillRect(self.rect(), self._hover_bg)

        if self.stripe_mode == STRIPE_LEFT:
            painter.translate(0, self.height())
            painter.rotate(-90)
            area = QRect(0, 0, self.height(), self.width())
        elif self.stripe_mode == STRIPE_RIGHT:
            painter.translate(self.width(), 0)
            painter.rotate(90)
            area = QRect(0, 0, self.height(), self.width())
        else:
            area = QRect(self.rect())

        x = area.left() + self.STRIPE_PADDING
        icon = self.icon()
        if not icon.isNull():
            size = self.STRIPE_ICON_SIZE
            top = area.top() + (area.height() - size) // 2
            mode = QIcon.Mode.Normal if self.isEnabled() else QIcon.Mode.Disabled
            icon.paint(
                painter, QRect(x, top, size, size), Qt.AlignmentFlag.AlignCenter, mode
            )
            x += size + self.STRIPE_GAP

        color = self._checked_text_color if active else self._text_color
        if not self.isEnabled():
            color = QColor(color)
            color.setAlpha(110)
        painter.setPen(color)
        text_rect = QRect(x, area.top(), area.right() - x, area.height())
        painter.drawText(
            text_rect,
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            self.label,
        )
        painter.end()
