"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Painted Android phone chassis for the DreamStudio UI Composer.
It draws the device body, status bar and gesture bar scaled to
the available space and leaves the app window empty for a future
preview model.
"""

from __future__ import annotations

from android.compose_screen.devices import (
    DEFAULT_PROFILE,
    NAVIGATION_BAR_DP,
    STATUS_BAR_DP,
    DeviceProfile,
)
from editor import *

CHASSIS_COLOR = QColor("#1c1c1e")
CHASSIS_HIGHLIGHT = QColor("#2c2c2f")
CHASSIS_RIM = QColor("#3a3a3c")
WINDOW_CLEAR_COLOR = QColor(0, 0, 0)

PREVIEW_MARGIN = 24.0
CAPTION_HEIGHT = 26.0
MAX_SCALE = 2.0


class AndroidChassisPreview(QWidget):
    """Draws an Android device whose app window is left for a preview model to fill.

    Attributes:
        profile: The previewed device.
        landscape: Whether the device is rotated.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("AndroidChassisPreview")
        self.setMinimumSize(220, 260)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.profile: DeviceProfile = DEFAULT_PROFILE
        self.landscape = False

    def set_profile(self, profile: DeviceProfile) -> None:
        """Preview on *profile*.

        Args:
            profile: The device preset.
        """
        self.profile = profile
        self.update()

    def set_landscape(self, landscape: bool) -> None:
        """
        Rotate the device.

        Args:
            landscape: ``True`` for landscape.
        """
        self.landscape = landscape
        self.update()

    def device_rects(self) -> tuple[QRectF, QRectF, float]:
        """
        Return the chassis and screen rectangles in widget pixels,
        and the dp-to-pixel scale.

        Returns:
            ``(chassis_rect, screen_rect, scale)``.
        """
        screen_w, screen_h = self.profile.screen_size(self.landscape)
        bezel = self.profile.bezel_dp
        outer_w = screen_w + 2 * bezel
        outer_h = screen_h + 2 * bezel
        avail_w = max(1.0, self.width() - 2 * PREVIEW_MARGIN)
        avail_h = max(1.0, self.height() - 2 * PREVIEW_MARGIN - CAPTION_HEIGHT)
        scale = max(0.05, min(MAX_SCALE, avail_w / outer_w, avail_h / outer_h))
        chassis = QRectF(0, 0, outer_w * scale, outer_h * scale)
        chassis.moveCenter(
            QPointF(self.width() / 2.0, (self.height() - CAPTION_HEIGHT) / 2.0)
        )
        screen = chassis.adjusted(
            bezel * scale, bezel * scale, -bezel * scale, -bezel * scale
        )
        return chassis, screen, scale

    def window_rect(self) -> tuple[QRectF, float]:
        """Return the app window (screen minus system bars) in widget pixels and the dp scale.

        Returns:
            ``(window_rect, scale)``.
        """
        _chassis, screen, scale = self.device_rects()
        window = screen.adjusted(
            0, STATUS_BAR_DP * scale, 0, -NAVIGATION_BAR_DP * scale
        )
        return window, scale

    def paintEvent(self, event: QPaintEvent) -> None:
        """Paint the backdrop, the device and its caption."""
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
            painter.fillRect(
                self.rect(), self.palette().color(QPalette.ColorRole.Window).darker(108)
            )
            chassis, screen, scale = self.device_rects()
            self._paint_chassis(painter, chassis, scale)
            radius = self.profile.corner_radius_dp * scale
            screen_path = QPainterPath()
            screen_path.addRoundedRect(screen, radius, radius)
            painter.save()
            painter.setClipPath(screen_path)
            painter.fillRect(screen, WINDOW_CLEAR_COLOR)
            self._paint_status_bar(painter, screen, scale)
            self._paint_navigation_bar(painter, screen, scale)
            painter.restore()
            self._paint_camera(painter, screen, scale)
            self._paint_caption(painter, chassis, scale)
        finally:
            painter.end()

    def _paint_chassis(self, painter: QPainter, chassis: QRectF, scale: float) -> None:
        """Draw the device body, its shadow and the hardware keys."""
        radius = (self.profile.corner_radius_dp + self.profile.bezel_dp) * scale
        painter.save()
        painter.setPen(Qt.PenStyle.NoPen)
        for step in range(6, 0, -1):
            spread = step * 2.0
            painter.setBrush(QColor(0, 0, 0, 10))
            painter.drawRoundedRect(
                chassis.adjusted(-spread, -spread + 4, spread, spread + 4),
                radius + spread,
                radius + spread,
            )
        self._paint_keys(painter, chassis, scale)
        gradient = QLinearGradient(chassis.topLeft(), chassis.bottomRight())
        gradient.setColorAt(0.0, CHASSIS_HIGHLIGHT)
        gradient.setColorAt(1.0, CHASSIS_COLOR)
        painter.setBrush(QBrush(gradient))
        painter.setPen(QPen(CHASSIS_RIM, max(1.0, 2.0 * min(1.0, scale * 2))))
        painter.drawRoundedRect(chassis, radius, radius)
        painter.restore()

    def _paint_keys(self, painter: QPainter, chassis: QRectF, scale: float) -> None:
        """Draw the side keys: an action key and a volume rocker on one side, power on the other."""
        thickness = max(2.0, 3.0 * scale)
        painter.setBrush(CHASSIS_RIM)
        # NOTE: Key positions are fractions along the long edge, matching the composer's design mock.
        left_keys = ((0.17, 0.05), (0.25, 0.08), (0.35, 0.08))
        right_keys = ((0.27, 0.11),)
        for keys, near_side in ((left_keys, True), (right_keys, False)):
            for start, length in keys:
                if self.landscape:
                    along = chassis.width()
                    x = chassis.left() + along * start
                    y = (
                        chassis.top() - thickness + 1
                        if near_side
                        else chassis.bottom() - 1
                    )
                    rect = QRectF(x, y, along * length, thickness)
                else:
                    along = chassis.height()
                    y = chassis.top() + along * start
                    x = (
                        chassis.left() - thickness + 1
                        if near_side
                        else chassis.right() - 1
                    )
                    rect = QRectF(x, y, thickness, along * length)
                painter.drawRoundedRect(rect, thickness / 2.0, thickness / 2.0)

    def _paint_status_bar(
        self, painter: QPainter, screen: QRectF, scale: float
    ) -> None:
        """
        Draw the Android status bar: clock on the left, signal, Wi-Fi and battery
        on the right.
        """

        bar = QRectF(screen.left(), screen.top(), screen.width(), STATUS_BAR_DP * scale)
        painter.save()
        painter.fillRect(bar, QColor(0, 0, 0))
        painter.translate(bar.topLeft())
        painter.scale(scale, scale)
        inset = max(16.0, self.profile.corner_radius_dp * 0.6)
        width = bar.width() / scale
        font = QFont(self.font())
        font.setPixelSize(12)
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QColor(255, 255, 255))
        painter.drawText(
            QRectF(inset, 0, 60, STATUS_BAR_DP),
            int(Qt.AlignmentFlag.AlignVCenter.value),
            "12:30",
        )
        center_y = STATUS_BAR_DP / 2.0
        x = width - inset
        painter.setPen(QPen(QColor(255, 255, 255), 1.2))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        battery = QRectF(x - 18.0, center_y - 5.0, 16.0, 10.0)
        painter.drawRoundedRect(battery, 2.0, 2.0)
        painter.fillRect(
            QRectF(battery.right() + 0.5, center_y - 2.0, 1.5, 4.0),
            QColor(255, 255, 255),
        )
        painter.fillRect(battery.adjusted(2.0, 2.0, -5.0, -2.0), QColor(255, 255, 255))
        x = battery.left() - 6.0
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(255, 255, 255))
        signal = QPainterPath()
        signal.moveTo(x, center_y + 5.0)
        signal.lineTo(x, center_y - 5.0)
        signal.lineTo(x - 10.0, center_y + 5.0)
        signal.closeSubpath()
        painter.drawPath(signal)
        x -= 15.0
        wifi = QPainterPath()
        wifi.moveTo(x, center_y + 5.0)
        wifi.arcTo(QRectF(x - 8.0, center_y - 6.0, 16.0, 16.0), 45.0, 90.0)
        wifi.closeSubpath()
        painter.drawPath(wifi)
        painter.restore()

    def _paint_navigation_bar(
        self, painter: QPainter, screen: QRectF, scale: float
    ) -> None:
        """Draw the gesture navigation handle."""
        bar = QRectF(
            screen.left(),
            screen.bottom() - NAVIGATION_BAR_DP * scale,
            screen.width(),
            NAVIGATION_BAR_DP * scale,
        )
        painter.fillRect(bar, QColor(0, 0, 0))
        handle = QRectF(
            0, 0, min(108.0, screen.width() / scale * 0.3) * scale, 4.0 * scale
        )
        handle.moveCenter(bar.center())
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(255, 255, 255, 200))
        painter.drawRoundedRect(handle, handle.height() / 2.0, handle.height() / 2.0)

    def _paint_camera(self, painter: QPainter, screen: QRectF, scale: float) -> None:
        """Draw the punch-hole camera (in the status bar; on the left edge in landscape)."""
        if not self.profile.punch_hole:
            return
        radius = 5.0 * scale
        if self.landscape:
            center = QPointF(
                screen.left() + STATUS_BAR_DP * scale / 2.0, screen.center().y()
            )
        else:
            center = QPointF(
                screen.center().x(), screen.top() + STATUS_BAR_DP * scale / 2.0
            )
        painter.save()
        painter.setPen(QPen(QColor(40, 40, 46), max(1.0, scale)))
        painter.setBrush(QColor(8, 8, 10))
        painter.drawEllipse(center, radius, radius)
        painter.restore()

    def _paint_caption(self, painter: QPainter, chassis: QRectF, scale: float) -> None:
        """Describe the device under the chassis."""
        width, height = self.profile.screen_size(self.landscape)
        orientation = "Landscape" if self.landscape else "Portrait"
        zoom = round(scale * 100)
        caption = f"{self.profile.name}  ·  {int(width)} × {int(height)} dp  ·  {orientation}  ·  {zoom}%"
        color = self.palette().color(QPalette.ColorRole.WindowText)
        color.setAlphaF(0.7)
        painter.save()
        painter.setPen(color)
        font = QFont(self.font())
        font.setPointSizeF(max(7.0, font.pointSizeF() - 0.5))
        painter.setFont(font)
        rect = QRectF(0, chassis.bottom() + 6, self.width(), CAPTION_HEIGHT - 6)
        flags = int(Qt.AlignmentFlag.AlignHCenter.value) | int(
            Qt.AlignmentFlag.AlignTop.value
        )
        painter.drawText(rect, flags, caption)
        painter.restore()
