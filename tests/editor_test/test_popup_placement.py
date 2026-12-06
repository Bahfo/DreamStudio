"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Regression tests: editor popups (completion, hover documentation, navigation, ELF info) must be
positionable on Wayland, where compositors center plain top-level windows. They use ToolTip windows
bound to the anchor's top-level window, while X11 keeps the original window flags.
"""

from __future__ import annotations

import pytest
from PyQt6.QtCore import Qt

pytestmark = [pytest.mark.unit, pytest.mark.regression]


@pytest.fixture
def wayland(monkeypatch):
    """Pretend the application runs on a Wayland compositor."""
    import editor.base.window_frame as window_frame

    monkeypatch.setattr(window_frame, "is_wayland", lambda: True)
    return window_frame


@pytest.fixture
def x11(monkeypatch):
    """Pretend the application runs on X11."""
    import editor.base.window_frame as window_frame

    monkeypatch.setattr(window_frame, "is_wayland", lambda: False)
    return window_frame


def _main_window(qapp):
    """Create and show a frameless main window like DreamStudio's.

    Args:
        qapp: Live QApplication instance.

    Returns:
        The shown window.
    """
    from PyQt6.QtWidgets import QMainWindow

    window = QMainWindow()
    window.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Window)
    window.resize(800, 600)
    window.show()
    qapp.processEvents()
    return window


class TestPopupFlags:
    """Window flags chosen for self-positioned popups."""

    def test_wayland_popups_are_tooltips(self, qapp, wayland) -> None:
        """On Wayland a Tool popup becomes a ToolTip (an xdg_popup the compositor positions)."""
        flags = wayland.popup_window_flags(Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint)

        assert flags & Qt.WindowType.WindowType_Mask == Qt.WindowType.ToolTip
        assert flags & Qt.WindowType.FramelessWindowHint

    def test_x11_keeps_original_flags(self, qapp, x11) -> None:
        """Other platforms keep the flags the popup was designed with."""
        original = Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint

        assert x11.popup_window_flags(original) == original

    def test_documentation_flyout_is_tooltip_on_wayland(self, qapp, wayland) -> None:
        """The hover documentation flyout is no longer a compositor-placed Tool window on Wayland."""
        from editor.Ironica.utils.documentation_flayout import DocumentationFlyout

        flyout = DocumentationFlyout()
        try:
            assert flyout.windowType() == Qt.WindowType.ToolTip
        finally:
            flyout.deleteLater()

    def test_documentation_flyout_keeps_tool_window_on_x11(self, qapp, x11) -> None:
        """X11 keeps the original Tool flyout (it can take keyboard focus there)."""
        from editor.Ironica.utils.documentation_flayout import DocumentationFlyout

        flyout = DocumentationFlyout()
        try:
            assert flyout.windowType() == Qt.WindowType.Tool
        finally:
            flyout.deleteLater()


class TestBindPopupToAnchor:
    """Popups must be transient children of the anchor's top-level window."""

    def test_binds_transient_parent_on_wayland(self, qapp, wayland) -> None:
        """A popup without a parent gets the anchor's window as transient parent."""
        from PyQt6.QtWidgets import QFrame, QLabel

        window = _main_window(qapp)
        anchor = QLabel("anchor", window)
        popup = QFrame(None, Qt.WindowType.ToolTip | Qt.WindowType.FramelessWindowHint)
        try:
            wayland.bind_popup_to_anchor(popup, anchor)

            assert popup.windowHandle() is not None
            assert popup.windowHandle().transientParent() is window.windowHandle()
        finally:
            popup.deleteLater()
            window.deleteLater()

    def test_rebinds_stale_transient_parent(self, qapp, wayland) -> None:
        """A popup bound to an old window is re-bound to the anchor's current window."""
        from PyQt6.QtWidgets import QFrame, QLabel

        old_window = _main_window(qapp)
        new_window = _main_window(qapp)
        anchor = QLabel("anchor", new_window)
        popup = QFrame(old_window, Qt.WindowType.ToolTip | Qt.WindowType.FramelessWindowHint)
        try:
            popup.winId()
            popup.windowHandle().setTransientParent(old_window.windowHandle())

            wayland.bind_popup_to_anchor(popup, anchor)

            assert popup.windowHandle().transientParent() is new_window.windowHandle()
        finally:
            popup.deleteLater()
            old_window.deleteLater()
            new_window.deleteLater()

    def test_visible_popup_stays_visible_after_rebind(self, qapp, wayland) -> None:
        """Re-binding a visible popup re-shows it so the user never loses it."""
        from PyQt6.QtWidgets import QFrame, QLabel

        old_window = _main_window(qapp)
        new_window = _main_window(qapp)
        anchor = QLabel("anchor", new_window)
        popup = QFrame(old_window, Qt.WindowType.ToolTip | Qt.WindowType.FramelessWindowHint)
        try:
            popup.show()
            qapp.processEvents()

            wayland.bind_popup_to_anchor(popup, anchor)

            assert popup.isVisible()
            assert popup.windowHandle().transientParent() is new_window.windowHandle()
        finally:
            popup.deleteLater()
            old_window.deleteLater()
            new_window.deleteLater()

    def test_noop_on_x11(self, qapp, x11) -> None:
        """X11 keeps Qt's own handling: no native window is forced and nothing is re-bound."""
        from PyQt6.QtWidgets import QFrame, QLabel

        window = _main_window(qapp)
        anchor = QLabel("anchor", window)
        popup = QFrame(None, Qt.WindowType.ToolTip | Qt.WindowType.FramelessWindowHint)
        try:
            x11.bind_popup_to_anchor(popup, anchor)

            assert popup.windowHandle() is None
        finally:
            popup.deleteLater()
            window.deleteLater()


class TestPopupsBindBeforeShowing:
    """Every self-positioned editor popup binds itself before it is shown."""

    def test_completion_binds_to_editor(self, qapp, monkeypatch) -> None:
        """The completion popup is bound to the editor's window on every show."""
        import sys

        from editor.Ironica.code_editor import CodeEditor
        from editor.Ironica.utils.completion import CompletionItem

        calls: list[tuple] = []
        completion_module = sys.modules["editor.Ironica.utils.completion"]
        monkeypatch.setattr(
            completion_module,
            "bind_popup_to_anchor",
            lambda popup, anchor=None: calls.append((popup, anchor)),
        )
        window = _main_window(qapp)
        editor = CodeEditor(window)
        window.setCentralWidget(editor)
        try:
            controller = editor._autocompletion_widget
            controller._show_popup([CompletionItem("alpha"), CompletionItem("beta")])

            assert (controller.popup, editor) in calls
        finally:
            controller._close()
            window.deleteLater()

    def test_documentation_flyout_binds_on_show(self, qapp, monkeypatch) -> None:
        """The hover flyout binds itself to its editor's window in show_at()."""
        import sys

        from PyQt6.QtCore import QPoint
        from PyQt6.QtWidgets import QLabel

        from editor.Ironica.utils.documentation_flayout import DocumentationFlyout

        calls: list[tuple] = []
        flyout_module = sys.modules["editor.Ironica.utils.documentation_flayout"]
        monkeypatch.setattr(
            flyout_module, "bind_popup_to_anchor", lambda popup, anchor=None: calls.append((popup, anchor))
        )
        window = _main_window(qapp)
        owner = QLabel("editor", window)
        flyout = DocumentationFlyout(parent=owner)
        try:
            flyout.show_at(owner.mapToGlobal(QPoint(10, 10)))

            assert calls and calls[0][0] is flyout
        finally:
            flyout.hide()
            flyout.deleteLater()
            window.deleteLater()

    def test_navigation_popup_binds_to_editor(self, qapp, monkeypatch) -> None:
        """The go-to navigation popup binds itself to the editor before showing."""
        import sys

        from editor.Ironica.code_editor import CodeEditor
        from editor.Ironica.plugins.cpp.navigation.popup import NavigationPopup

        calls: list[tuple] = []
        popup_module = sys.modules["editor.Ironica.plugins.cpp.navigation.popup"]
        monkeypatch.setattr(
            popup_module, "bind_popup_to_anchor", lambda popup, anchor=None: calls.append((popup, anchor))
        )
        window = _main_window(qapp)
        editor = CodeEditor(window)
        window.setCentralWidget(editor)
        popup = NavigationPopup(window)
        try:
            popup.show_at_cursor(editor)

            assert (popup, editor) in calls
        finally:
            popup.hide()
            popup.deleteLater()
            window.deleteLater()


def _native_descendants(window) -> list[str]:
    """Return the non-window descendants of *window* that own a native window.

    Args:
        window: Top-level widget to inspect.

    Returns:
        Class names of every native child widget.
    """
    from PyQt6.QtWidgets import QWidget

    return [
        type(widget).__name__
        for widget in window.findChildren(QWidget)
        if not widget.isWindow() and widget.windowHandle() is not None
    ]


def _window_with_splitter(qapp):
    """Create a main window holding a splitter with an editor-like child in the middle.

    The anchor is a scroll area (viewport and scroll bars), like the code editor: those children
    are what Qt forces native when the popup is made native.

    Args:
        qapp: Live QApplication instance.

    Returns:
        ``(window, splitter, anchor)``.
    """
    from PyQt6.QtWidgets import QLabel, QPlainTextEdit, QSplitter

    window = _main_window(qapp)
    splitter = QSplitter(Qt.Orientation.Horizontal, window)
    window.setCentralWidget(splitter)
    splitter.addWidget(QLabel("left"))
    splitter.addWidget(QPlainTextEdit("text"))
    splitter.addWidget(QLabel("right"))
    anchor = splitter.widget(1)
    qapp.processEvents()
    return window, splitter, anchor


class TestBindingKeepsWidgetsNonNative:
    """Binding a popup must not turn the IDE's widgets into native subsurfaces.

    A native widget tree on Wayland routes clicks on splitter handles to neighbouring
    subsurfaces, which froze the side-panel splitters after the first hover popup.
    """

    def test_popup_parented_to_child_keeps_tree_non_native(self, qapp, wayland) -> None:
        """A popup whose parent is a child widget leaves every child non-native."""
        from PyQt6.QtWidgets import QFrame

        window, splitter, anchor = _window_with_splitter(qapp)
        popup = QFrame(anchor, Qt.WindowType.ToolTip | Qt.WindowType.FramelessWindowHint)
        try:
            wayland.bind_popup_to_anchor(popup)

            assert popup.windowHandle() is not None
            assert popup.windowHandle().transientParent() is window.windowHandle()
            assert _native_descendants(window) == []
            assert splitter.handle(1).windowHandle() is None
        finally:
            popup.deleteLater()
            window.deleteLater()

    def test_documentation_flyout_keeps_tree_non_native(self, qapp, wayland) -> None:
        """Showing the hover documentation flyout leaves the editor's widgets non-native."""
        from PyQt6.QtCore import QPoint

        from editor.Ironica.utils.documentation_flayout import DocumentationFlyout

        window, _splitter, anchor = _window_with_splitter(qapp)
        flyout = DocumentationFlyout(parent=anchor)
        try:
            flyout.show_at(anchor.mapToGlobal(QPoint(5, 5)))
            qapp.processEvents()

            assert flyout.windowHandle() is not None
            assert _native_descendants(window) == []
        finally:
            flyout.hide()
            flyout.deleteLater()
            window.deleteLater()
