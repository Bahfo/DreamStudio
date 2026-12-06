"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Window-manager integration for the frameless DreamStudio main window: edge resizing, compositor-driven
moving and a sane restore geometry that work on X11, Wayland (KDE, GNOME, ...) and Windows alike.
"""

from editor import *

logger = logging.getLogger(__name__)

RESIZE_MARGIN = 6
RESTORE_SCREEN_RATIO = 0.8


@dataclass(frozen=True)
class LayoutMetrics:
    """Screen-proportional sizes for the IDE's docked areas (logical pixels).

    Attributes:
        side_default: Width a side panel opens with.
        side_min: Narrowest width a side panel may be dragged to.
        center_min: Narrowest width of the central editor area.
        dock_ratio: Share of the vertical space the bottom dock opens with.
        dock_min: Lowest height of the bottom dock.
        top_min: Lowest height of the editor/side-panel row above the dock.
    """

    side_default: int
    side_min: int
    center_min: int
    dock_ratio: float
    dock_min: int
    top_min: int


def _clamp(value: float, low: int, high: int) -> int:
    """Round *value* and clamp it into ``[low, high]``.

    Args:
        value: Value to clamp.
        low: Lower bound.
        high: Upper bound.

    Returns:
        The clamped integer.
    """
    return max(low, min(high, int(round(value))))


def layout_metrics_for(available: QRect) -> LayoutMetrics:
    """Derive docked-area sizes from the screen area the window can use.

    Large screens (1920 px and wider) keep the original 380 px side panels; smaller or scaled screens
    get proportionally narrower panels so the editor stays usable and the layout never exceeds the
    screen, even with the bottom dock open.

    Args:
        available: The screen's available geometry in logical pixels.

    Returns:
        The metrics to apply.
    """
    width = max(1, available.width())
    height = max(1, available.height())
    return LayoutMetrics(
        side_default=_clamp(width * 0.20, 200, 380),
        side_min=_clamp(width * 0.12, 150, 250),
        center_min=_clamp(width * 0.22, 240, 300),
        dock_ratio=0.35,
        dock_min=_clamp(height * 0.16, 110, 180),
        top_min=_clamp(height * 0.28, 150, 320),
    )


def is_wayland() -> bool:
    """Return whether the application runs on a Wayland compositor.

    Returns:
        True for any ``wayland*`` Qt platform plugin.
    """
    try:
        return QGuiApplication.platformName().lower().startswith("wayland")
    except Exception:
        return False


def popup_window_flags(x11_flags: Qt.WindowType) -> Qt.WindowType:
    """Return the window flags for a popup that positions itself next to an anchor.

    Wayland compositors place ordinary top-level surfaces (``Qt.Tool``, ``Qt.Window``) themselves,
    which centers them on the screen; only ``Qt.ToolTip``/``Qt.Popup`` windows with a transient parent
    become ``xdg_popup`` surfaces that honour a client-chosen position. ``ToolTip`` is used because it
    does not grab the keyboard away from the editor. Other platforms keep their original flags.

    Args:
        x11_flags: The flags used on X11 and every non-Wayland platform.

    Returns:
        The flags to construct the popup with.
    """
    if is_wayland():
        return Qt.WindowType.ToolTip | Qt.WindowType.FramelessWindowHint
    return x11_flags


def window_can_show_popups(anchor: Optional[QWidget]) -> bool:
    """Return whether a popup anchored to *anchor* may be shown now.

    A popup must not appear (or re-appear from a late timer or worker result) while the window
    it belongs to is hidden, minimized or not exposed (a Wayland compositor reports a
    minimized window as not exposed).

    Args:
        anchor: The widget the popup is anchored to.

    Returns:
        ``True`` when the anchor's top-level window is on screen.
    """
    if anchor is None:
        return False
    try:
        host = anchor.window()
        if host is None or not host.isVisible() or host.isMinimized():
            return False
        handle = host.windowHandle()
        return handle is None or handle.isExposed()
    except RuntimeError:
        return False


def bind_popup_to_anchor(popup: QWidget, anchor: Optional[QWidget] = None) -> None:
    """Attach a self-positioned popup to the top-level window of *anchor* before it is shown.

    On Wayland a popup is positioned relative to its transient parent. Qt otherwise guesses that
    parent from whichever window last received input, which can be wrong or missing and makes the
    compositor center the popup. Binding it explicitly, right before every show, keeps completion,
    hover documentation, navigation and diagnostic popups next to the text they belong to. This is a
    no-op on X11 and other platforms.

    Args:
        popup: The top-level popup widget about to be shown or moved.
        anchor: Widget the popup is anchored to (defaults to the popup's parent widget).
    """
    if not is_wayland():
        return
    try:
        anchor = anchor if anchor is not None else popup.parentWidget()
        if anchor is None:
            return
        host = anchor.window()
        if host is None or host is popup:
            return
        parent_handle = host.windowHandle()
        if parent_handle is None:
            return
        if popup.windowHandle() is None:
            # NOTE: never popup.winId(): it sets WA_NativeWindow, and Qt then forces the popup's
            # parent widget, its ancestors and their siblings native. On Wayland every widget
            # becomes a subsurface and clicks on splitter handles land on a neighbouring surface.
            popup.create()
        handle = popup.windowHandle()
        if handle is None or handle.transientParent() is parent_handle:
            return
        was_visible = popup.isVisible()
        if was_visible:
            popup.hide()
        handle.setTransientParent(parent_handle)
        if was_visible:
            popup.show()
    except RuntimeError:
        return


def _edge_flags(edges: Qt.Edge) -> int:
    """Return the integer value of a combination of ``Qt.Edge`` flags.

    Args:
        edges: Combined edge flags.

    Returns:
        The flags as an ``int``.
    """
    try:
        return int(edges.value)
    except AttributeError:
        return int(edges)


def _cursor_for_edges(edges: Qt.Edge) -> Qt.CursorShape:
    """Return the resize cursor matching *edges*.

    Args:
        edges: The window edges under the pointer.

    Returns:
        The cursor shape to display.
    """
    value = _edge_flags(edges)
    left = _edge_flags(Qt.Edge.LeftEdge)
    right = _edge_flags(Qt.Edge.RightEdge)
    top = _edge_flags(Qt.Edge.TopEdge)
    bottom = _edge_flags(Qt.Edge.BottomEdge)
    if value in (left | top, right | bottom):
        return Qt.CursorShape.SizeFDiagCursor
    if value in (right | top, left | bottom):
        return Qt.CursorShape.SizeBDiagCursor
    if value & (left | right):
        return Qt.CursorShape.SizeHorCursor
    return Qt.CursorShape.SizeVerCursor


def prefers_system_move(platform: Optional[str] = None) -> bool:
    """Return whether title-bar drags should be handed to the window manager.

    Wayland ignores client-side ``move()``, and on Windows a system move gives the native Aero Snap
    behaviour (edge tiling, drag-to-top maximize). X11 keeps DreamStudio's original manual drag.

    Args:
        platform: ``sys.platform``-style string (defaults to the running platform).

    Returns:
        True on Wayland and Windows.
    """
    resolved = sys.platform if platform is None else platform
    return resolved == "win32" or is_wayland()


def start_system_move(window: QWidget) -> bool:
    """Ask the window manager to move *window* interactively.

    Args:
        window: The top-level widget to move.

    Returns:
        True when the compositor accepted the request.
    """
    handle = window.windowHandle()
    if handle is None:
        return False
    try:
        return bool(handle.startSystemMove())
    except Exception:
        return False


def ensure_restorable_geometry(window: QWidget) -> None:
    """Give *window* a usable normal geometry when it would otherwise restore to full size.

    A window that starts maximized has no normal size of its own; un-maximizing it then keeps it at
    screen size (or at an arbitrary size on Wayland), which looks like a broken restore.

    Args:
        window: The top-level widget that is (or is about to be) in its normal state.
    """
    try:
        if window.isMaximized() or window.isFullScreen():
            return
        screen = window.screen() or QGuiApplication.primaryScreen()
    except RuntimeError:
        return
    if screen is None:
        return
    available = screen.availableGeometry()
    size = window.size()
    if (
        size.width() < available.width() * 0.98
        and size.height() < available.height() * 0.98
        and size.width() >= window.minimumWidth()
    ):
        return
    width = max(window.minimumWidth(), int(available.width() * RESTORE_SCREEN_RATIO))
    height = max(window.minimumHeight(), int(available.height() * RESTORE_SCREEN_RATIO))
    width = min(width, available.width())
    height = min(height, available.height())
    window.resize(width, height)
    window.move(
        available.x() + (available.width() - width) // 2,
        available.y() + (available.height() - height) // 2,
    )


def fit_minimum_to_screen(window: QWidget) -> None:
    """Clamp the window's minimum size to the screen it is on.

    By default a top-level window inherits its layout's minimum size. When the chrome is wider than a
    small (or high-DPI scaled) screen, the window manager can then only maximize it to a size larger
    than the screen, pushing the right edge and the window controls off-screen. Clamping keeps the
    window inside the screen; any content that still does not fit is clipped inside the window.

    Args:
        window: The top-level widget to constrain.
    """
    try:
        screen = window.screen() or QGuiApplication.primaryScreen()
        if screen is None:
            return
        available = screen.availableGeometry()
        layout = window.layout()
        if layout is not None:
            layout.activate()
            hint = layout.totalMinimumSize()
        else:
            hint = window.minimumSizeHint()
        width = max(1, min(hint.width(), available.width()))
        height = max(1, min(hint.height(), available.height()))
        if (window.minimumWidth(), window.minimumHeight()) != (width, height):
            window.setMinimumSize(width, height)
    except RuntimeError:
        return


def prime_normal_geometry(window: QWidget) -> None:
    """Set a centered normal geometry on a hidden window before it is shown maximized.

    Args:
        window: The hidden top-level widget.
    """
    screen = QGuiApplication.primaryScreen()
    if screen is None:
        return
    available = screen.availableGeometry()
    width = min(available.width(), int(available.width() * RESTORE_SCREEN_RATIO))
    height = min(available.height(), int(available.height() * RESTORE_SCREEN_RATIO))
    window.resize(max(width, 1), max(height, 1))
    window.move(
        available.x() + (available.width() - window.width()) // 2,
        available.y() + (available.height() - window.height()) // 2,
    )


class FramelessWindowController(QObject):
    """Adds edge resizing to a frameless top-level widget.

    The controller filters the native ``QWindow`` events, which receive every pointer move regardless
    of child mouse tracking, shows resize cursors near the border and hands the drag to the window
    manager through ``QWindow.startSystemResize``. When the platform refuses, a manual resize is used.

    Attributes:
        _window: The frameless top-level widget.
        _handle: The native window the filter is installed on.
        _cursor_overridden: Whether an override cursor is currently pushed.
        _manual_edges: Edges of an in-progress manual resize, or ``None``.
        _press_global: Global pointer position at the start of a manual resize.
        _press_geometry: Window geometry at the start of a manual resize.
    """

    def __init__(self, window: QWidget, margin: int = RESIZE_MARGIN) -> None:
        super().__init__(window)
        self._window = window
        self._margin = max(2, int(margin))
        self._handle: Optional[QWindow] = None
        self._cursor_overridden = False
        self._manual_edges: Optional[Qt.Edge] = None
        self._press_global: Optional[QPoint] = None
        self._press_geometry: Optional[QRect] = None
        self._watched_screen: Optional[QScreen] = None

    def attach(self) -> bool:
        """Install the filter on the window's native handle.

        Returns:
            True when the controller is attached.
        """
        handle = self._window.windowHandle()
        if handle is None:
            return False
        if handle is self._handle:
            return True
        if self._handle is not None:
            try:
                self._handle.removeEventFilter(self)
            except RuntimeError:
                pass
        self._handle = handle
        handle.installEventFilter(self)
        try:
            handle.screenChanged.connect(self._on_screen_changed)
        except (TypeError, RuntimeError):
            pass
        self._on_screen_changed(handle.screen())
        return True

    def _adapt(self) -> None:
        """Re-apply screen-dependent sizing through the window's hook, or just fit its minimum."""
        adapt = getattr(self._window, "adapt_to_screen", None)
        if callable(adapt):
            adapt()
        else:
            fit_minimum_to_screen(self._window)

    def _on_screen_changed(self, screen: Optional[QScreen]) -> None:
        """Re-fit the minimum size when the window moves to another screen.

        Args:
            screen: The new screen of the window.
        """
        if screen is not None and screen is not self._watched_screen:
            if self._watched_screen is not None:
                try:
                    self._watched_screen.availableGeometryChanged.disconnect(
                        self._on_available_geometry_changed
                    )
                except (TypeError, RuntimeError):
                    pass
            try:
                screen.availableGeometryChanged.connect(self._on_available_geometry_changed)
                self._watched_screen = screen
            except (TypeError, RuntimeError):
                pass
        self._adapt()

    def _on_available_geometry_changed(self, _geometry: QRect) -> None:
        """Re-fit the minimum size when the screen's usable area changes (panels, DPI).

        Args:
            _geometry: The new available geometry (unused; read from the window's screen).
        """
        self._adapt()

    def _resizable(self) -> bool:
        """Return whether the window may currently be resized from its edges.

        Returns:
            True when the window is in its normal, enabled state.
        """
        window = self._window
        return window.isEnabled() and not (window.isMaximized() or window.isFullScreen())

    def edges_at(self, pos: QPointF) -> Qt.Edge:
        """Return the window edges within the resize margin of *pos*.

        Args:
            pos: Pointer position in window coordinates.

        Returns:
            The combined edge flags (empty when the pointer is inside).
        """
        x, y = pos.x(), pos.y()
        width, height = self._window.width(), self._window.height()
        edges = Qt.Edge(0)
        if x <= self._margin:
            edges |= Qt.Edge.LeftEdge
        elif x >= width - self._margin:
            edges |= Qt.Edge.RightEdge
        if y <= self._margin:
            edges |= Qt.Edge.TopEdge
        elif y >= height - self._margin:
            edges |= Qt.Edge.BottomEdge
        return edges

    def _set_cursor(self, edges: Qt.Edge) -> None:
        """Show the resize cursor for *edges*, or restore the normal cursor.

        Args:
            edges: Edges under the pointer.
        """
        if _edge_flags(edges):
            shape = _cursor_for_edges(edges)
            if self._cursor_overridden:
                QApplication.changeOverrideCursor(QCursor(shape))
            else:
                QApplication.setOverrideCursor(QCursor(shape))
                self._cursor_overridden = True
        elif self._cursor_overridden:
            QApplication.restoreOverrideCursor()
            self._cursor_overridden = False

    def _manual_resize(self, global_pos: QPoint) -> None:
        """Resize the window manually while the pointer is dragged.

        Args:
            global_pos: Current global pointer position.
        """
        if self._press_global is None or self._press_geometry is None:
            return
        edges = _edge_flags(self._manual_edges or Qt.Edge(0))
        delta = global_pos - self._press_global
        geo = QRect(self._press_geometry)
        min_w = max(1, self._window.minimumWidth())
        min_h = max(1, self._window.minimumHeight())
        if edges & _edge_flags(Qt.Edge.LeftEdge):
            geo.setLeft(min(geo.left() + delta.x(), geo.right() - min_w))
        if edges & _edge_flags(Qt.Edge.RightEdge):
            geo.setRight(max(geo.right() + delta.x(), geo.left() + min_w))
        if edges & _edge_flags(Qt.Edge.TopEdge):
            geo.setTop(min(geo.top() + delta.y(), geo.bottom() - min_h))
        if edges & _edge_flags(Qt.Edge.BottomEdge):
            geo.setBottom(max(geo.bottom() + delta.y(), geo.top() + min_h))
        self._window.setGeometry(geo)

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        """Drive resize cursors and edge drags from native window events.

        Args:
            obj: The watched object.
            event: The event being delivered.

        Returns:
            True when the event was consumed by a resize.
        """
        if obj is not self._handle:
            return False
        kind = event.type()
        try:
            if kind == QEvent.Type.MouseMove:
                if self._manual_edges is not None:
                    self._manual_resize(event.globalPosition().toPoint())
                    return True
                if event.buttons() == Qt.MouseButton.NoButton:
                    self._set_cursor(self.edges_at(event.position()) if self._resizable() else Qt.Edge(0))
                return False
            if kind == QEvent.Type.MouseButtonPress:
                if event.button() != Qt.MouseButton.LeftButton or not self._resizable():
                    return False
                edges = self.edges_at(event.position())
                if not _edge_flags(edges):
                    return False
                if self._handle.startSystemResize(edges):
                    return True
                self._manual_edges = edges
                self._press_global = event.globalPosition().toPoint()
                self._press_geometry = QRect(self._window.geometry())
                return True
            if kind == QEvent.Type.MouseButtonRelease and self._manual_edges is not None:
                self._manual_edges = None
                self._press_global = None
                self._press_geometry = None
                return True
            if kind in (QEvent.Type.Leave, QEvent.Type.WindowStateChange, QEvent.Type.Hide):
                self._set_cursor(Qt.Edge(0))
        except RuntimeError:
            return False
        return False
