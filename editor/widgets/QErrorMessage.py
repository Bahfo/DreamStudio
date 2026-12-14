"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Inline diagnostic popup shown under a token of the code editor: a flat, theme-tinted card with the
severity icon and message on top and a footer naming the severity, rule code and source.
"""

from editor import *

from editor.utils.resource_path import resource_path


class QErrorMessage(QWidget):
    """
    Diagnostic card anchored to a token, with a small pointer toward it.

    The card is drawn on top of the editor surface given by :meth:`set_theme_color`: its fill is a
    slight lift of that surface, the border a stronger one, and the severity only tints the icon
    and the footer title, so the card stays calm on every theme.

    Attributes:
        message: The diagnostic message drawn in the body.
    """

    BORDER_RADIUS = 3
    ARROW_HEIGHT = 7
    ARROW_WIDTH = 12
    ARROW_INSET = 9
    ARROW_MIN_PAD = 18

    MIN_WIDTH = 380
    MIN_HEIGHT = 64

    PADDING = 12
    ICON_SIZE = 16
    ICON_GAP = 9
    FOOTER_HEIGHT = 24

    APPEAR_FADE_MS = 140
    APPEAR_RISE_MS = 160
    APPEAR_RISE_PX = 3

    _SEVERITY_TITLES = {
        "error": "Error",
        "warning": "Warning",
        "check": "Check",
        "typo": "Typo",
        "info": "Info",
    }

    SEVERITY_ACCENTS = {
        "error": "#E5484D",
        "warning": "#E2A03F",
        "check": "#B266CC",
        "typo": "#4C8DF6",
        "info": "#3AAE9A",
    }

    SEVERITY_ICONS = {
        "error": "problem.png",
        "warning": "warning.png",
        "check": "bug.png",
        "typo": "spell_check.png",
        "info": "info.png",
    }

    def __init__(self, message: str, parent=None):
        super().__init__(parent)

        self.message = message
        self._arrow_x = 40
        self._arrow_up = False
        self._severity = "error"
        self._theme_color = ""
        self._code = ""
        self._source = ""
        self._icons: dict = {}

        # NOTE: no styled background; the global QWidget rule would fill the pointer's corners.
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)
        self.setAutoFillBackground(False)
        self.setMinimumHeight(self.MIN_HEIGHT)
        self.setMinimumWidth(self.MIN_WIDTH)

        self._fade_in = None
        self._rise_in = None
        self._appear_generation = 0
        self._fx = QGraphicsOpacityEffect(self)
        self._fx.setOpacity(1.0)
        self.setGraphicsEffect(self._fx)

    # ------------------------------------------------------------------
    # Content
    # ------------------------------------------------------------------

    def set_message(self, message: str) -> None:
        """
        Replace the message drawn in the body.

        Args:
            message: Diagnostic message.
        """
        self.message = message
        self.update()

    def set_details(self, code: str = "", source: str = "") -> None:
        """
        Set the rule code and the source shown in the footer.

        Args:
            code: Rule code (``F821``, ``E501``...), or empty.
            source: Tool that produced the diagnostic (``ruff``, ``clang``...), or empty.
        """
        self._code = str(code or "")
        self._source = str(source or "")
        self.update()

    def code(self) -> str:
        """Return the rule code shown in the footer."""
        return self._code

    def source(self) -> str:
        """Return the source shown in the footer."""
        return self._source

    def set_severity(self, severity: str) -> None:
        """Tint the card for *severity* (``error``, ``warning``, ``check``, ``typo`` or ``info``)."""
        key = str(severity or "error").strip().lower()
        if key not in self.SEVERITY_ACCENTS:
            key = "error"
        self._severity = key
        self.update()

    def severity(self) -> str:
        """Return the severity this card is currently tinted for."""
        return self._severity

    # ------------------------------------------------------------------
    # Geometry
    # ------------------------------------------------------------------

    def set_arrow_x_position(self, x: int) -> None:
        """Pin the pointer tip to *x* pixels from the card's left edge."""
        pad = int(self.ARROW_MIN_PAD)
        self._arrow_x = max(
            pad,
            min(int(x), max(pad, self.width() - pad)),
        )
        self.update()

    def set_arrow_up(self, up: bool) -> None:
        """Point the pointer up (``True``) or down (``False``)."""
        self._arrow_up = bool(up)
        self.update()

    def arrow_up(self) -> bool:
        """Return ``True`` when the pointer points up."""
        return self._arrow_up

    def _text_left(self) -> float:
        """Return the x where the message text starts."""
        return float(self.PADDING + self.ICON_SIZE + self.ICON_GAP)

    def fitted_size(self, width: int) -> QSize:
        """
        Return the card size that fits the message at *width*.

        Args:
            width: Candidate card width in pixels.

        Returns:
            The card size, never smaller than ``MIN_HEIGHT``.
        """
        metrics = QFontMetrics(self.font())
        text_width = max(40, int(width) - int(self._text_left()) - self.PADDING)
        bounds = metrics.boundingRect(
            QRect(0, 0, text_width, 100000),
            int(Qt.AlignmentFlag.AlignLeft)
            | int(Qt.AlignmentFlag.AlignTop)
            | int(Qt.TextFlag.TextWordWrap),
            self.message or "",
        )
        text_height = max(metrics.lineSpacing(), int(bounds.height()), self.ICON_SIZE)
        total = (
            self.PADDING * 2
            + text_height
            + self.FOOTER_HEIGHT
            + self.ARROW_HEIGHT
        )
        return QSize(int(width), max(int(self.MIN_HEIGHT), int(total)))

    def sizeHint(self):
        return self.fitted_size(460)

    def body_rect(self) -> QRectF:
        """Return the card rect, excluding the pointer strip."""
        arrow = float(self.ARROW_HEIGHT)
        width = float(self.width()) - 1.0
        height = float(self.height()) - arrow - 1.0
        top = arrow + 0.5 if self._arrow_up else 0.5
        return QRectF(0.5, top, width, height)

    def arrow_tip(self) -> QPointF:
        """Return the pointer's outermost point (outside the card)."""
        if self._arrow_up:
            return QPointF(float(self._arrow_x), 0.5)
        return QPointF(float(self._arrow_x), float(self.height()) - 0.5)

    def _bubble_path(self) -> QPainterPath:
        """Build one outline for the card and its pointer."""
        body = self.body_rect()
        radius = min(float(self.BORDER_RADIUS), body.height() / 2.0, body.width() / 2.0)
        card = QPainterPath()
        card.addRoundedRect(body, radius, radius)
        half = self.ARROW_WIDTH / 2.0
        base_y = body.top() + 1.0 if self._arrow_up else body.bottom() - 1.0
        tip = self.arrow_tip()
        pointer = QPainterPath()
        pointer.moveTo(self._arrow_x - half, base_y)
        pointer.lineTo(tip)
        pointer.lineTo(self._arrow_x + half, base_y)
        pointer.closeSubpath()
        return card.united(pointer).simplified()

    # ------------------------------------------------------------------
    # Colours
    # ------------------------------------------------------------------

    def set_theme_color(self, color) -> None:
        """Adopt *color* as the editor surface this card is drawn on top of."""
        self._theme_color = self._as_color(color).name()
        self.update()

    def theme_color(self) -> str:
        """Return the background colour the card is themed against."""
        return self._theme_color or self._surface_color().name()

    def is_dark(self) -> bool:
        """Return ``True`` when the card is drawn on a dark surface."""
        return self._surface_color().lightness() < 128

    def style_colors(self) -> tuple:
        """Return the resolved ``(accent, fill, text)`` colours."""
        surface = self._surface_color()
        accent = QColor(self.SEVERITY_ACCENTS.get(self._severity, ""))
        if not accent.isValid():
            accent = QColor(self.SEVERITY_ACCENTS["error"])
        if self.is_dark():
            accent = self._mix(accent, QColor("#ffffff"), 0.12)
            fill = self._mix(surface, QColor("#ffffff"), 0.075)
            text = self._mix(QColor("#ffffff"), surface, 0.20)
        else:
            accent = self._mix(accent, QColor("#000000"), 0.12)
            fill = self._mix(surface, QColor("#000000"), 0.025)
            text = self._mix(QColor("#000000"), surface, 0.14)
        return accent.name(), fill.name(), text.name()

    def chrome_colors(self) -> tuple:
        """
        Return the card's ``(border, footer fill, muted text)`` colours.

        Returns:
            Hex colour names derived from the editor surface.
        """
        surface = self._surface_color()
        _accent, fill, _text = self.style_colors()
        fill = QColor(fill)
        if self.is_dark():
            border = self._mix(surface, QColor("#ffffff"), 0.22)
            footer = self._mix(fill, QColor("#000000"), 0.14)
            muted = self._mix(QColor("#ffffff"), surface, 0.48)
        else:
            border = self._mix(surface, QColor("#000000"), 0.20)
            footer = self._mix(fill, QColor("#000000"), 0.035)
            muted = self._mix(QColor("#000000"), surface, 0.48)
        return border.name(), footer.name(), muted.name()

    def _severity_icon(self) -> QIcon:
        """Return the icon of the current severity (cached)."""
        asset = self.SEVERITY_ICONS.get(self._severity, "problem.png")
        icon = self._icons.get(asset)
        if icon is None:
            path = resource_path(f"assets/menus/{asset}")
            icon = QIcon(path) if os.path.isfile(path) else QIcon()
            self._icons[asset] = icon
        return icon

    # ------------------------------------------------------------------
    # Appearance animation
    # ------------------------------------------------------------------

    def showEvent(self, event):
        """Start the appear animation from a transparent first frame.

        NOTE: the card must be transparent before its first paint; painting it opaque and then
        dropping to 0 for the fade made every card flash once before appearing.
        """
        self._stop_appear()
        self._fx.setOpacity(0.0)
        super().showEvent(event)
        self._appear_generation += 1
        generation = self._appear_generation
        QTimer.singleShot(0, lambda: self._play_appear(generation))

    def hideEvent(self, event):
        self._appear_generation += 1
        try:
            self._stop_appear()
            self._fx.setOpacity(1.0)
        except Exception:
            pass
        super().hideEvent(event)

    def _stop_appear(self) -> None:
        """Stop a running appear animation, leaving the card where it was meant to land."""
        rise = self._rise_in
        for animation in (self._fade_in, self._rise_in):
            if animation is not None:
                animation.stop()
        if rise is not None:
            target = rise.endValue()
            if isinstance(target, QPoint):
                self.move(target)
        self._fade_in = None
        self._rise_in = None

    def _play_appear(self, generation: int = None) -> None:
        """Fade and rise the card in, unless it was hidden or re-shown since this was queued."""
        if generation is not None and generation != self._appear_generation:
            return
        if not self.isVisible():
            return
        try:
            target = self.pos()
            offset = -self.APPEAR_RISE_PX if self._arrow_up else self.APPEAR_RISE_PX
            start = target + QPoint(0, offset)
            self._fx.setOpacity(0.0)
            self.move(start)
            self._fade_in = QPropertyAnimation(self._fx, b"opacity")
            self._fade_in.setDuration(self.APPEAR_FADE_MS)
            self._fade_in.setStartValue(0.0)
            self._fade_in.setEndValue(1.0)
            self._fade_in.setEasingCurve(QEasingCurve.Type.OutCubic)
            self._rise_in = QPropertyAnimation(self, b"pos")
            self._rise_in.setDuration(self.APPEAR_RISE_MS)
            self._rise_in.setStartValue(start)
            self._rise_in.setEndValue(target)
            self._rise_in.setEasingCurve(QEasingCurve.Type.OutCubic)
            self._fade_in.start()
            self._rise_in.start()
        except Exception:
            self._fx.setOpacity(1.0)

    # ------------------------------------------------------------------
    # Painting
    # ------------------------------------------------------------------

    def paintEvent(self, a0):
        accent_hex, fill_hex, text_hex = self.style_colors()
        border_hex, footer_hex, muted_hex = self.chrome_colors()

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        outline = self._bubble_path()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(fill_hex))
        painter.drawPath(outline)

        body = self.body_rect()
        footer = QRectF(
            body.left(), body.bottom() - self.FOOTER_HEIGHT, body.width(), self.FOOTER_HEIGHT
        )
        painter.save()
        painter.setClipPath(outline)
        painter.fillRect(footer, QColor(footer_hex))
        if not self._arrow_up:
            pointer_strip = QRectF(0.0, body.bottom(), float(self.width()), self.ARROW_HEIGHT + 1.0)
            painter.fillRect(pointer_strip, QColor(footer_hex))
        painter.setPen(QPen(QColor(border_hex), 1.0))
        painter.drawLine(footer.topLeft(), footer.topRight())
        painter.restore()

        painter.setPen(QPen(QColor(border_hex), 1.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(outline)

        top = body.top() + self.PADDING
        icon = self._severity_icon()
        if not icon.isNull():
            icon.paint(
                painter,
                QRect(int(body.left() + self.PADDING), int(top), self.ICON_SIZE, self.ICON_SIZE),
            )
        else:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(accent_hex))
            painter.drawEllipse(
                QPointF(
                    body.left() + self.PADDING + self.ICON_SIZE / 2.0, top + self.ICON_SIZE / 2.0
                ),
                4.0,
                4.0,
            )

        base_font = QFont(painter.font())
        painter.setFont(base_font)
        painter.setPen(QColor(text_hex))
        text_left = body.left() + self._text_left()
        text_rect = QRectF(
            text_left,
            top,
            max(1.0, body.right() - self.PADDING - text_left),
            max(1.0, footer.top() - top - self.PADDING + 4.0),
        )
        painter.drawText(
            text_rect,
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap,
            self.message or "",
        )

        small = QFont(base_font)
        small.setPointSizeF(max(7.0, base_font.pointSizeF() - 1.0))
        footer_text = footer.adjusted(self.PADDING, 0, -self.PADDING, 0)
        title = self._SEVERITY_TITLES.get(self._severity, "Error")
        bold = QFont(small)
        bold.setBold(True)
        painter.setFont(bold)
        painter.setPen(QColor(accent_hex))
        painter.drawText(
            footer_text, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, title
        )
        title_width = QFontMetrics(bold).horizontalAdvance(title)

        painter.setFont(small)
        painter.setPen(QColor(muted_hex))
        if self._code:
            painter.drawText(
                footer_text.adjusted(title_width + 8, 0, 0, 0),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                self._code,
            )
        if self._source:
            painter.drawText(
                footer_text,
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                self._source,
            )
        painter.end()

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _surface_color(self) -> QColor:
        """Return the background the card is drawn on top of."""
        if self._theme_color:
            return QColor(self._theme_color)
        return QColor(self.palette().color(QPalette.ColorRole.Base))

    @staticmethod
    def _as_color(color) -> QColor:
        """Coerce *color* (``QColor``/``str``/``int``) into a valid ``QColor``."""
        if isinstance(color, QColor):
            return QColor(color)
        candidate = QColor()
        if isinstance(color, int):
            candidate.setRgb(color & 0xFFFFFF)
        elif color:
            candidate = QColor(str(color))
        return candidate if candidate.isValid() else QColor("#ffffff")

    @staticmethod
    def _mix(base: QColor, target: QColor, ratio: float) -> QColor:
        """Blend *ratio* of *target* into *base*."""
        ratio = max(0.0, min(1.0, ratio))
        return QColor(
            round(base.red() + (target.red() - base.red()) * ratio),
            round(base.green() + (target.green() - base.green()) * ratio),
            round(base.blue() + (target.blue() - base.blue()) * ratio),
        )
