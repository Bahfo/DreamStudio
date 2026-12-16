"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Rounded corners for the islands chrome. Each workspace island (side stacks, editor area and bottom
dock) receives four small mouse-transparent corner pieces that paint the frame colour outside a
quarter circle, so the island reads as a rounded card floating on the window frame.
"""

from PyQt6.QtCore import QEvent, QObject, QRectF, Qt, QTimer, pyqtProperty
from PyQt6.QtGui import QColor, QPainter, QPainterPath, QPaintEvent
from PyQt6.QtWidgets import QWidget

DEFAULT_FRAME_COLOR = "#2C2E32"
DEFAULT_RADIUS = 10

_TOP_LEFT = "top_left"
_TOP_RIGHT = "top_right"
_BOTTOM_LEFT = "bottom_left"
_BOTTOM_RIGHT = "bottom_right"
_CORNERS = (_TOP_LEFT, _TOP_RIGHT, _BOTTOM_LEFT, _BOTTOM_RIGHT)


class IslandCorner(QWidget):
    """One mouse-transparent corner piece that masks a square corner of an island.

    The piece is styled from the theme stylesheet through ``qproperty-frame_color`` and
    ``qproperty-radius`` on the ``IslandCorner`` selector.

    Attributes:
        corner: Which corner of the host widget this piece covers.
    """

    def __init__(self, corner: str, parent: QWidget) -> None:
        """Create a corner piece.

        Args:
            corner: One of ``top_left``, ``top_right``, ``bottom_left`` or ``bottom_right``.
            parent: The island widget whose corner is masked.
        """
        super().__init__(parent)
        self.corner = corner
        self._frame_color = QColor(DEFAULT_FRAME_COLOR)
        self._radius = DEFAULT_RADIUS
        self.setObjectName("IslandCorner")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

    def _get_frame_color(self) -> QColor:
        """Return the colour painted outside the rounded corner."""
        return self._frame_color

    def _set_frame_color(self, color: QColor) -> None:
        """Set the colour painted outside the rounded corner.

        Args:
            color: The window frame colour.
        """
        self._frame_color = QColor(color)
        self.update()

    frame_color = pyqtProperty(QColor, _get_frame_color, _set_frame_color)

    def _get_radius(self) -> int:
        """Return the corner radius in pixels."""
        return self._radius

    def _set_radius(self, radius: int) -> None:
        """Set the corner radius in pixels.

        Args:
            radius: Radius of the rounded corner; negative values are clamped to zero.
        """
        self._radius = max(0, int(radius))
        host = self.parentWidget()
        if host is not None:
            place_corner(self, host)
        self.update()

    radius = pyqtProperty(int, _get_radius, _set_radius)

    def paintEvent(self, event: QPaintEvent) -> None:
        """Fill the area outside the quarter circle with the frame colour.

        Args:
            event: The paint event.
        """
        size = self._radius
        if size <= 0:
            return
        diameter = size * 2.0
        left = 0.0 if self.corner in (_TOP_LEFT, _BOTTOM_LEFT) else -float(size)
        top = 0.0 if self.corner in (_TOP_LEFT, _TOP_RIGHT) else -float(size)

        outside = QPainterPath()
        outside.addRect(QRectF(0, 0, size, size))
        rounded = QPainterPath()
        rounded.addEllipse(QRectF(left, top, diameter, diameter))

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.fillPath(outside.subtracted(rounded), self._frame_color)
        painter.end()


def place_corner(piece: IslandCorner, host: QWidget) -> None:
    """Move *piece* onto its corner of *host*.

    Args:
        piece: The corner piece.
        host: The island widget that owns the piece.
    """
    size = piece.radius
    x = 0 if piece.corner in (_TOP_LEFT, _BOTTOM_LEFT) else max(0, host.width() - size)
    y = 0 if piece.corner in (_TOP_LEFT, _TOP_RIGHT) else max(0, host.height() - size)
    piece.setGeometry(x, y, size, size)


class IslandDecorator(QObject):
    """Keeps the rounded corner pieces of a set of island widgets placed and on top.

    Attributes:
        enabled: Whether the corner pieces are currently shown.
    """

    def __init__(self, parent: QObject | None = None) -> None:
        """Create an inactive decorator.

        Args:
            parent: Owner of the decorator.
        """
        super().__init__(parent)
        self.enabled = False
        self._pieces: dict[QWidget, list[IslandCorner]] = {}

    def islands(self) -> list[QWidget]:
        """Return the island widgets that carry corner pieces.

        Returns:
            The decorated widgets in the order they were added.
        """
        return list(self._pieces)

    def pieces(self, host: QWidget) -> list[IslandCorner]:
        """Return the corner pieces of *host*.

        Args:
            host: A decorated island widget.

        Returns:
            The four corner pieces, or an empty list when *host* is not decorated.
        """
        return list(self._pieces.get(host, []))

    def add_island(self, host: QWidget) -> None:
        """Give *host* four corner pieces that follow its size.

        Args:
            host: The widget to round.
        """
        if host in self._pieces:
            return
        pieces = [IslandCorner(corner, host) for corner in _CORNERS]
        self._pieces[host] = pieces
        host.installEventFilter(self)
        host.destroyed.connect(lambda _obj=None, h=host: self._pieces.pop(h, None))
        self._sync(host)

    def set_enabled(self, enabled: bool) -> None:
        """Show or hide every corner piece.

        Args:
            enabled: True for the islands chrome, False for every other chrome style.
        """
        self.enabled = bool(enabled)
        for host in list(self._pieces):
            self._sync(host)

    def _sync(self, host: QWidget) -> None:
        """Place, raise and show or hide the corner pieces of *host*.

        Args:
            host: A decorated island widget.
        """
        for piece in self._pieces.get(host, []):
            piece.setVisible(self.enabled)
            if self.enabled:
                place_corner(piece, host)
                piece.raise_()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        """Follow resizes of the islands and keep the pieces above new children.

        Args:
            watched: The island widget.
            event: The event delivered to it.

        Returns:
            Always False so the island still handles the event.
        """
        if self.enabled and watched in self._pieces:
            kind = event.type()
            if kind in (QEvent.Type.Resize, QEvent.Type.Show):
                self._sync(watched)
            elif kind == QEvent.Type.ChildAdded:
                # NOTE: A child added later stacks above the pieces; raise them once it is in place.
                QTimer.singleShot(0, lambda host=watched: self._raise_pieces(host))
        return False

    def _raise_pieces(self, host: QWidget) -> None:
        """Raise the corner pieces of *host* above its other children.

        Args:
            host: A decorated island widget.
        """
        if not self.enabled:
            return
        for piece in self._pieces.get(host, []):
            try:
                piece.raise_()
            except RuntimeError:
                continue
