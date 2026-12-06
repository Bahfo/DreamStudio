"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Dismisses the IDE's transient popups (hover documentation, completion, navigation, ELF and
commit popups, tooltips, popup menus) when the main window is minimized, hidden or no longer
exposed, or when the application loses focus, so none is left floating on the desktop.
"""

from editor import *

logger = logging.getLogger(__name__)

#: Object names of top-level windows that are real tool windows, not transient popups.
_PERSISTENT_WINDOWS = frozenset({"FloatingPanelFrame"})


def is_transient_popup(widget: QWidget) -> bool:
    """Return ``True`` for a self-positioned popup window (not a dialog or tool window).

    Args:
        widget: A top-level widget.

    Returns:
        Whether *widget* is a popup, tooltip or frameless tool popup.
    """
    try:
        if not widget.isWindow() or isinstance(widget, QDialog):
            return False
        if widget.objectName() in _PERSISTENT_WINDOWS:
            return False
        flags = widget.windowFlags()
        kind = widget.windowType()
    except RuntimeError:
        return False
    if kind in (Qt.WindowType.Popup, Qt.WindowType.ToolTip):
        return True
    return kind == Qt.WindowType.Tool and bool(flags & Qt.WindowType.FramelessWindowHint)


def _is_pinned(widget: QWidget) -> bool:
    """Return ``True`` for a popup the user pinned (the documentation flyout)."""
    checker = getattr(widget, "is_pinned", None)
    try:
        if callable(checker):
            return bool(checker())
        return bool(getattr(widget, "_is_pinned", False))
    except RuntimeError:
        return False


class PopupGuard(QObject):
    """Hides transient popups whenever the main window leaves the screen.

    Triggers:
        * the window becomes minimized (title-bar button, taskbar, shortcut) or hidden;
        * the window's surface stops being exposed (Wayland reports minimize this way);
        * the application becomes inactive (pinned documentation stays in that case).

    Attributes:
        window: The IDE main window being watched.
    """

    def __init__(self, window: QWidget) -> None:
        super().__init__(window)
        self.window = window
        self._handle: Optional[QWindow] = None
        window.installEventFilter(self)
        self._attach_handle()
        app = QGuiApplication.instance()
        if app is not None:
            app.applicationStateChanged.connect(self._on_application_state)

    def _attach_handle(self) -> None:
        """Watch the window's native surface once it exists."""
        try:
            handle = self.window.windowHandle()
        except RuntimeError:
            return
        if handle is None or handle is self._handle:
            return
        if self._handle is not None:
            try:
                self._handle.removeEventFilter(self)
            except RuntimeError:
                pass
        self._handle = handle
        handle.installEventFilter(self)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        """React to minimize, hide and expose changes of the main window.

        Args:
            watched: The main window or its native window.
            event: Delivered event.

        Returns:
            Always ``False``; events continue to their target.
        """
        kind = event.type()
        if watched is self.window:
            if kind == QEvent.Type.Show:
                self._attach_handle()
            elif kind == QEvent.Type.Hide:
                self.dismiss(include_pinned=True)
            elif kind == QEvent.Type.WindowStateChange and self._window_minimized():
                self.dismiss(include_pinned=True)
        elif watched is self._handle and kind == QEvent.Type.Expose:
            try:
                exposed = self._handle.isExposed()
            except RuntimeError:
                exposed = True
            if not exposed:
                self.dismiss(include_pinned=True)
        return False

    def _window_minimized(self) -> bool:
        """Return ``True`` when the main window is minimized."""
        try:
            return bool(self.window.windowState() & Qt.WindowState.WindowMinimized)
        except RuntimeError:
            return False

    def _on_application_state(self, state: Qt.ApplicationState) -> None:
        """Dismiss unpinned popups when the IDE loses focus."""
        if state != Qt.ApplicationState.ApplicationActive:
            self.dismiss(include_pinned=False)

    def dismiss(self, include_pinned: bool) -> None:
        """Hide every transient popup of the IDE.

        Args:
            include_pinned: Also hide a pinned documentation flyout.
        """
        try:
            from editor.Ironica.code_editor import CodeEditor

            editors = self.window.findChildren(CodeEditor)
        except Exception:
            editors = []
        for editor in editors:
            try:
                editor.dismiss_transient_popups(include_pinned=include_pinned)
            except (AttributeError, RuntimeError) as exc:
                logger.debug("Popup dismissal failed for an editor: %s", exc)

        app = QApplication.instance()
        if app is None:
            return
        for widget in app.topLevelWidgets():
            if widget is self.window:
                continue
            try:
                if not widget.isVisible() or not is_transient_popup(widget):
                    continue
                if not include_pinned and _is_pinned(widget):
                    continue
                widget.hide()
            except RuntimeError:
                continue
