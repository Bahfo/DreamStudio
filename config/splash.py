"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

SplashController: the branded startup splash with a fade-in, a progress bar and a minimum visible
duration, pinned to the centre of the screen it opens on.
"""

import logging
import time
import os

from PyQt6.QtCore import QPoint, QRectF, Qt
from PyQt6.QtGui import (
    QColor,
    QCursor,
    QFont,
    QGuiApplication,
    QImage,
    QPainter,
    QPainterPath,
    QPixmap,
    QScreen,
)
from PyQt6.QtSvg import QSvgRenderer
from PyQt6.QtWidgets import QSplashScreen, QApplication

from assets.fonts.font_strapper import Fonts

logger = logging.getLogger(__name__)

_SPLASH_WIDTH = 690
_SPLASH_HEIGHT = 450
_CORNER_RADIUS = 0.0
_MIN_VISIBLE_SECONDS = 5.0
_FADE_IN_MS = 550
_FADE_FRAME_MS = 16


def _get_icon_src_path() -> str:
    import sys

    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return os.path.join(sys._MEIPASS, "assets", "blue_geometry.svg")
    return os.path.normpath(
        os.path.join(
            os.path.dirname(__file__), os.pardir, "assets", "blue_geometry.svg"
        )
    )


_SVG_PATH = _get_icon_src_path()


def _get_sans_font(
    point_size: int, weight: QFont.Weight = QFont.Weight.Normal
) -> QFont:
    """Helper to generate a clean, cross-platform sans-serif font."""
    font = QFont()
    font.setStyleHint(QFont.StyleHint.SansSerif)
    font.setFamilies(
        [
            Fonts.FONT_INTER,
            "Roboto",
            Fonts.FONT_SEGOE_UI,
            "Helvetica Neue",
            "Arial",
            "sans-serif",
        ]
    )
    font.setPointSize(point_size)
    font.setWeight(weight)
    return font


def _target_screen() -> QScreen | None:
    """Return the screen the splash belongs on.

    The screen under the mouse cursor is used (Qt's own splash convention, so the splash opens
    where the user is looking), falling back to the primary screen.

    Returns:
        The target screen, or ``None`` when no screen is available.
    """
    try:
        screen = QGuiApplication.screenAt(QCursor.pos())
    except Exception:
        screen = None
    return screen or QGuiApplication.primaryScreen()


def _centered_origin(screen: QScreen, width: int, height: int) -> QPoint:
    """Return the top-left point that centres a *width* x *height* window on *screen*.

    The usable area (``availableGeometry``) is used, so panels and taskbars do not push the
    splash off centre.

    Args:
        screen: Screen to centre on.
        width: Window width in logical pixels.
        height: Window height in logical pixels.

    Returns:
        The window origin in global logical coordinates.
    """
    area = screen.availableGeometry()
    return QPoint(
        area.x() + (area.width() - width) // 2,
        area.y() + (area.height() - height) // 2,
    )


def _render_pixmap(
    status_text: str, progress: float, ratio: float | None = None
) -> QPixmap:
    """Render the splash content onto a high-DPI-aware QPixmap.

    Args:
        status_text: Status line drawn above the progress bar.
        progress: Progress bar fill in ``[0, 1]``.
        ratio: Device pixel ratio; defaults to the target screen's ratio.

    Returns:
        The rendered pixmap.
    """
    if ratio is None:
        screen = _target_screen()
        ratio = screen.devicePixelRatio() if screen is not None else 1.0

    pixmap = QPixmap(int(_SPLASH_WIDTH * ratio), int(_SPLASH_HEIGHT * ratio))
    pixmap.fill(Qt.GlobalColor.transparent)
    pixmap.setDevicePixelRatio(ratio)

    painter = QPainter(pixmap)

    painter.setRenderHints(
        QPainter.RenderHint.Antialiasing
        | QPainter.RenderHint.TextAntialiasing
        | QPainter.RenderHint.SmoothPixmapTransform
    )

    logical_rect = QRectF(0, 0, _SPLASH_WIDTH, _SPLASH_HEIGHT)

    clip_path = QPainterPath()
    clip_path.addRoundedRect(logical_rect, _CORNER_RADIUS, _CORNER_RADIUS)
    painter.setClipPath(clip_path)

    if os.path.isfile(_SVG_PATH):
        renderer = QSvgRenderer(_SVG_PATH)
        if renderer.isValid():
            renderer.render(painter, logical_rect)
    else:
        logger.warning("SVG not found: %s", _SVG_PATH)

    bar_h = 4
    bar_y = _SPLASH_HEIGHT - bar_h

    painter.fillRect(QRectF(0, bar_y, _SPLASH_WIDTH, bar_h), QColor(0, 0, 0, 60))

    fill_w = int(_SPLASH_WIDTH * progress)
    if fill_w > 0:
        painter.fillRect(QRectF(0, bar_y, fill_w, bar_h), QColor("#FFFFFF"))

    status_font = _get_sans_font(8)
    painter.setFont(status_font)
    painter.setPen(QColor("#FFFFFFD0"))
    painter.drawText(
        QRectF(15, bar_y - 28, _SPLASH_WIDTH - 30, 20),
        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom,
        status_text,
    )

    painter.end()

    return pixmap


def _with_opacity(source: QPixmap, opacity: float) -> QPixmap:
    """Return *source* with its overall alpha scaled by *opacity*."""
    clamped = max(0.0, min(1.0, opacity))
    image = source.toImage().convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
    painter = QPainter(image)
    painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
    painter.fillRect(image.rect(), QColor(0, 0, 0, round(255 * clamped)))
    painter.end()
    faded = QPixmap.fromImage(image)
    faded.setDevicePixelRatio(source.devicePixelRatio())
    return faded


class _ClickThroughSplash(QSplashScreen):
    """Splash screen that ignores mouse clicks and stays pinned to the centre of its screen.

    ``QSplashScreen.setPixmap`` re-centres the window on the full screen geometry, so every pixmap
    change (fade frames, status updates) is followed by re-pinning to the usable-area centre.

    Attributes:
        _pin_screen: Screen the splash is pinned to.
    """

    def __init__(self, pixmap: QPixmap, screen: QScreen | None = None) -> None:
        """Create the splash for *pixmap* on *screen*.

        Args:
            pixmap: Initial splash pixmap.
            screen: Screen to pin the splash to; ``None`` uses Qt's default.
        """
        self._pin_screen = screen
        if screen is not None:
            super().__init__(screen, pixmap)
        else:
            super().__init__(pixmap)
        self.pin_to_center()

    def pin_to_center(self) -> None:
        """Move the splash to the centre of its screen's usable area."""
        screen = self._pin_screen or self.screen() or QGuiApplication.primaryScreen()
        if screen is None:
            return
        target = _centered_origin(screen, _SPLASH_WIDTH, _SPLASH_HEIGHT)
        if self.pos() != target:
            self.move(target)

    def setPixmap(self, pixmap: QPixmap) -> None:
        """Replace the pixmap without letting Qt move the splash off centre.

        Args:
            pixmap: New splash pixmap.
        """
        super().setPixmap(pixmap)
        self.pin_to_center()

    def showEvent(self, event) -> None:
        """Re-pin once the native window exists, as the WM may have placed it.

        Args:
            event: The show event.
        """
        super().showEvent(event)
        self.pin_to_center()

    def mousePressEvent(self, event) -> None:
        """Ignore mouse presses so a click cannot dismiss the splash."""
        if event is not None:
            event.ignore()

    def mouseDoubleClickEvent(self, event) -> None:
        """Ignore double-clicks for the same reason as single clicks."""
        if event is not None:
            event.ignore()


class SplashController:
    """Thin wrapper around QSplashScreen for startup progress."""

    def __init__(self) -> None:
        self._splash: QSplashScreen | None = None
        self._step_count = 0
        self._current_step = 0
        self._status_text = "Starting..."
        self._closed = False
        self._shown_at = 0.0
        self._ratio: float | None = None
        logger.info("SplashController created")

    def set_step_count(self, count: int) -> None:
        """Define total number of steps for progress calculation."""
        self._step_count = count

    def show(self) -> None:
        """Display the splash screen with a fade-in animation."""
        screen = _target_screen()
        self._ratio = screen.devicePixelRatio() if screen is not None else 1.0
        base = _render_pixmap(self._status_text, 0.0, self._ratio)

        self._splash = _ClickThroughSplash(_with_opacity(base, 0.0), screen)
        # NOTE: The SplashScreen window type must be kept: without it the window manager treats
        # the splash as a normal window and applies its own placement policy (cascade, under the
        # cursor, ...), which is what left the splash off centre on some launches.
        self._splash.setWindowFlags(
            Qt.WindowType.SplashScreen
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self._splash.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self._splash.pin_to_center()
        self._splash.show()
        self._splash.pin_to_center()
        self._start_fade_in(base)
        self._shown_at = time.monotonic()
        logger.info("Splash screen shown")

    def _start_fade_in(self, base: QPixmap) -> None:
        """Fade the splash pixmap from transparent to *base*."""
        from PyQt6.QtCore import QElapsedTimer, QEventLoop, QTimer

        if self._splash is None:
            return
        clock = QElapsedTimer()
        clock.start()
        loop = QEventLoop()
        ticker = QTimer()
        ticker.setInterval(_FADE_FRAME_MS)
        state = {"done": False}

        def _paint_frame() -> None:
            if self._splash is None:
                return
            raw = clock.elapsed() / _FADE_IN_MS
            progress = 1.0 if raw >= 1.0 else raw
            eased = progress * progress * (3.0 - 2.0 * progress)
            self._splash.setPixmap(_with_opacity(base, eased))
            self._splash.repaint()
            if progress >= 1.0:
                _finish()

        def _finish() -> None:
            if state["done"]:
                return
            state["done"] = True
            ticker.stop()
            if self._splash is not None:
                self._splash.setPixmap(base)
                self._splash.repaint()
            loop.quit()

        ticker.timeout.connect(_paint_frame)
        QTimer.singleShot(_FADE_IN_MS + 800, _finish)
        _paint_frame()
        ticker.start()
        loop.exec()
        _finish()

    def update_status(self, message: str, step: int | None = None) -> None:
        """Update displayed status text and optionally advance step."""
        if step is not None:
            self._current_step = step
        self._status_text = message

        if self._splash and not self._closed:
            progress = 0.0
            if self._step_count > 0:
                progress = self._current_step / self._step_count

            pixmap = _render_pixmap(self._status_text, progress, self._ratio)
            self._splash.setPixmap(pixmap)
            self._splash.repaint()

            app = QApplication.instance()
            if app:
                app.processEvents()
            logger.debug(
                "Splash status: %s (%d/%d)",
                message,
                self._current_step,
                self._step_count,
            )

    def close(self) -> None:
        """Close and delete the splash screen."""
        if self._splash and not self._closed:
            remaining = _MIN_VISIBLE_SECONDS - (time.monotonic() - self._shown_at)
            app = QApplication.instance()
            while remaining > 0:
                chunk = min(remaining, 0.05)
                time.sleep(chunk)
                if app:
                    app.processEvents()
                remaining -= chunk
            self._splash.close()
            self._splash.deleteLater()
            self._splash = None
            self._closed = True
            app = QApplication.instance()
            if app:
                app.processEvents()
            logger.info("Splash screen closed")

    @property
    def is_visible(self) -> bool:
        return self._splash is not None and not self._closed
