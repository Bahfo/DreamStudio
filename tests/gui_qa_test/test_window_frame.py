"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Live tests for the frameless main window on every Linux setup: edge resizing, compositor-driven moves
on Wayland, a usable restore geometry after maximize, and title-bar labels that are never clipped.
"""

from __future__ import annotations

import pytest
from harness import pump

pytestmark = [pytest.mark.gui, pytest.mark.regression]


class TestEdgeDetection:
    """The frame controller must recognise the window border."""

    def test_controller_is_attached_to_native_window(self, qapp, qa_window) -> None:
        """The edge-resize filter is installed on the shown window's native handle."""
        controller = qa_window._frame_controller

        assert controller._handle is qa_window.windowHandle()

    def test_edges_at_border_and_interior(self, qapp, qa_window) -> None:
        """Points near the border map to edges, interior points to none."""
        from PyQt6.QtCore import QPointF, Qt

        controller = qa_window._frame_controller
        width, height = qa_window.width(), qa_window.height()

        assert controller.edges_at(QPointF(1, height / 2)) == Qt.Edge.LeftEdge
        assert controller.edges_at(QPointF(width - 1, height / 2)) == Qt.Edge.RightEdge
        assert controller.edges_at(QPointF(width / 2, height - 1)) == Qt.Edge.BottomEdge
        assert controller.edges_at(QPointF(1, 1)) == (Qt.Edge.LeftEdge | Qt.Edge.TopEdge)
        assert controller.edges_at(QPointF(width / 2, height / 2)) == Qt.Edge(0)

    def test_maximized_window_is_not_edge_resizable(self, qapp, qa_window) -> None:
        """Edge resizing is disabled while the window is maximized."""
        qa_window.showMaximized()
        pump(qapp, 50)

        assert qa_window._frame_controller._resizable() is False

        qa_window.showNormal()
        pump(qapp, 50)
        assert qa_window._frame_controller._resizable() is True

    def test_manual_resize_fallback_respects_minimum_size(self, qapp, qa_window) -> None:
        """The manual fallback resizes from an edge and never shrinks below the minimum size."""
        from PyQt6.QtCore import QPoint, QRect, Qt

        qa_window.showNormal()
        pump(qapp, 50)
        controller = qa_window._frame_controller
        start = QRect(qa_window.geometry())
        controller._manual_edges = Qt.Edge.RightEdge
        controller._press_global = QPoint(start.right(), start.center().y())
        controller._press_geometry = QRect(start)

        controller._manual_resize(QPoint(start.right() + 40, start.center().y()))
        pump(qapp, 50)
        assert qa_window.width() == start.width() + 40

        controller._manual_resize(QPoint(start.left() - 5000, start.center().y()))
        pump(qapp, 50)
        assert qa_window.width() >= qa_window.minimumWidth()
        controller._manual_edges = None


class TestRestoreGeometry:
    """Un-maximizing must always leave a usable, smaller-than-screen window."""

    def test_restore_after_maximize_gives_usable_geometry(self, qapp, qa_window) -> None:
        """Toggling maximize twice returns to the restore size, bounded by the window minimum."""
        from editor.base.window_frame import RESTORE_SCREEN_RATIO

        title_bar = qa_window.title_bar
        if not qa_window.isMaximized():
            title_bar.toggle_maximize()
            pump(qapp, 50)
        assert qa_window.isMaximized()

        title_bar.toggle_maximize()
        pump(qapp, 100)

        available = qa_window.screen().availableGeometry()
        restore_width = min(int(available.width() * RESTORE_SCREEN_RATIO), available.width())
        assert not qa_window.isMaximized()
        assert title_bar.btn_maximize.text() == "\u25fb"
        assert qa_window.width() == max(qa_window.minimumWidth(), restore_width)

    def test_screen_sized_normal_window_is_shrunk(self, qapp) -> None:
        """A normal-state window as large as the screen is resized to a centered usable geometry."""
        from PyQt6.QtWidgets import QWidget

        from editor.base.window_frame import (
            RESTORE_SCREEN_RATIO,
            ensure_restorable_geometry,
        )

        window = QWidget()
        try:
            window.show()
            pump(qapp, 50)
            available = window.screen().availableGeometry()
            window.resize(available.size())
            pump(qapp, 50)

            ensure_restorable_geometry(window)
            pump(qapp, 50)

            assert window.width() == int(available.width() * RESTORE_SCREEN_RATIO)
            assert window.height() == int(available.height() * RESTORE_SCREEN_RATIO)
            assert window.width() < available.width()
        finally:
            window.close()
            window.deleteLater()
            pump(qapp, 20)

    def test_small_normal_window_is_left_alone(self, qapp) -> None:
        """A window that already has a usable normal size is not resized."""
        from PyQt6.QtWidgets import QWidget

        from editor.base.window_frame import ensure_restorable_geometry

        window = QWidget()
        try:
            window.resize(300, 200)
            window.show()
            pump(qapp, 50)

            ensure_restorable_geometry(window)
            pump(qapp, 50)

            assert (window.width(), window.height()) == (300, 200)
        finally:
            window.close()
            window.deleteLater()
            pump(qapp, 20)


class TestWaylandMove:
    """Title-bar drags must be handed to the compositor on Wayland."""

    def test_title_bar_drag_uses_system_move_on_wayland(self, qapp, qa_window, monkeypatch) -> None:
        """On Wayland the drag calls startSystemMove instead of QWidget.move."""
        from PyQt6.QtCore import QPoint, QPointF, Qt
        from PyQt6.QtGui import QMouseEvent

        import editor.base.titleBar as title_module

        calls: list[object] = []
        moves: list[object] = []
        monkeypatch.setattr(title_module, "prefers_system_move", lambda: True)
        monkeypatch.setattr(title_module, "start_system_move", lambda win: calls.append(win) or True)
        monkeypatch.setattr(qa_window, "move", lambda *args: moves.append(args))

        title_bar = qa_window.title_bar
        title_bar.offset = QPoint(10, 10)
        event = QMouseEvent(
            QMouseEvent.Type.MouseMove,
            QPointF(50, 10),
            QPointF(60, 20),
            Qt.MouseButton.NoButton,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
        title_bar.mouseMoveEvent(event)

        assert calls == [qa_window]
        assert moves == []
        assert title_bar.offset is None


class TestTitleBarLabels:
    """Title-bar text buttons must fit their label in any font."""

    @pytest.mark.parametrize(("attr", "min_size"), [("icon_btn", (120, 30)), ("free_trial_btn", (115, 25))])
    def test_text_buttons_fit_their_label(self, qapp, qa_window, attr: str, min_size) -> None:
        """Buttons keep their original size as a minimum and grow to fit wider fonts."""
        from PyQt6.QtGui import QFont

        button = getattr(qa_window.title_bar, attr)
        assert button.width() >= max(min_size[0], button.sizeHint().width())
        assert button.height() >= min_size[1]

        wide = QFont(button.font())
        wide.setPointSizeF(max(wide.pointSizeF(), 9.0) * 1.6)
        button.setFont(wide)
        qa_window.title_bar._fit_text_buttons()

        assert button.width() >= button.sizeHint().width()
        assert button.width() >= min_size[0]


class TestScreenFit:
    """The window must always fit the screen it is maximized on."""

    def test_window_minimum_never_exceeds_screen(self, qapp, qa_window) -> None:
        """The minimum size is clamped to the available screen area."""
        available = qa_window.screen().availableGeometry()

        assert qa_window.minimumWidth() <= available.width()
        assert qa_window.minimumHeight() <= available.height()

    def test_options_bar_does_not_dictate_window_width(self, qapp, qa_window) -> None:
        """The toolbar's minimum width stays below the sum of all its items."""
        bar = qa_window.options_menu
        full_width = sum(bar._item_width(widget) for widget, _ in bar._leading_items)

        assert bar.minimumSizeHint().width() < full_width or bar.minimumWidth() <= 1
        assert qa_window.layout().totalMinimumSize().width() < 1366

    def test_indexing_message_elides_instead_of_widening(self, qapp, qa_window) -> None:
        """A long indexing message shrinks to an elided label; the full text stays in the tooltip."""
        indexing = qa_window.status_bar.indexing_bar
        message = "Please wait while DreamStudio indexes C++ sources " * 4
        indexing.start_indexing(10, message)
        try:
            assert indexing.label.minimumSizeHint().width() <= 40
            assert indexing.label.text() == message
            assert indexing.label.toolTip() == message
            assert indexing.minimumSizeHint().width() < 200
        finally:
            indexing.finish_indexing()

    def test_title_menubar_can_shrink(self, qapp, qa_window) -> None:
        """The title-bar menu bar may shrink (menus move to its extension button)."""
        from PyQt6.QtWidgets import QSizePolicy

        menubar = qa_window.title_bar.menubar
        assert menubar.sizePolicy().horizontalPolicy() == QSizePolicy.Policy.Preferred
        assert menubar.minimumSizeHint().width() < menubar.sizeHint().width()

    def test_fit_minimum_clamps_oversized_layout(self, qapp) -> None:
        """A window whose layout is wider than the screen gets a screen-sized minimum."""
        from PyQt6.QtWidgets import QHBoxLayout, QWidget

        from editor.base.window_frame import fit_minimum_to_screen

        window = QWidget()
        try:
            available = window.screen().availableGeometry()
            child = QWidget(window)
            child.setMinimumWidth(available.width() + 500)
            QHBoxLayout(window).addWidget(child)

            fit_minimum_to_screen(window)

            assert window.minimumWidth() == available.width()
        finally:
            window.deleteLater()
            pump(qapp, 20)


class TestOptionsBarOverflow:
    """Toolbar items that do not fit move into the overflow menu."""

    _NARROW_WIDTH = 420

    def _resize_bar(self, qapp, bar, width: int) -> None:
        """Give the options bar *width* pixels, then let it re-flow.

        NOTE: since the UI redesign (f4bfe68) the bar fits inside the window's minimum width, so a
        narrower bar is pinned on the bar itself (a plain resize is undone by the parent layout);
        a width that the window can provide releases the pin again.

        Args:
            qapp: Live QApplication instance.
            bar: The options bar.
            width: Target bar width in pixels.
        """
        window = bar.window()
        window.showNormal()
        if width < window.minimumWidth():
            bar.setFixedWidth(width)
        else:
            bar.setMinimumWidth(1)
            bar.setMaximumWidth(16777215)
        window.resize(max(width, window.minimumWidth()), window.height())
        pump(qapp, 50)
        bar._update_overflow()
        pump(qapp, 30)

    def test_wide_bar_shows_every_item(self, qapp, qa_window) -> None:
        """With enough room nothing overflows and the overflow button stays hidden."""
        bar = qa_window.options_menu
        self._resize_bar(qapp, bar, 2000)

        assert bar._overflow_button.isHidden()
        assert bar._hidden_items() == []

    def test_narrow_bar_overflows_trailing_items(self, qapp, qa_window) -> None:
        """A narrow bar hides trailing items, keeps leading ones and shows the overflow button."""
        bar = qa_window.options_menu
        self._resize_bar(qapp, bar, self._NARROW_WIDTH)

        hidden = bar._hidden_items()
        assert hidden
        assert not bar._overflow_button.isHidden()
        first_widget, _ = bar._leading_items[0]
        assert not first_widget.isHidden()
        assert all(widget.isHidden() for widget, _ in hidden)
        for widget in bar._trailing_widgets:
            assert not widget.isHidden()

        self._resize_bar(qapp, bar, 2000)
        assert bar._hidden_items() == []

    def test_overflow_menu_mirrors_hidden_items(self, qapp, qa_window) -> None:
        """The overflow menu exposes hidden dropdowns as submenus and buttons as actions."""
        bar = qa_window.options_menu
        self._resize_bar(qapp, bar, self._NARROW_WIDTH)

        bar._populate_overflow_menu()
        actions = [a for a in bar._overflow_menu.actions() if not a.isSeparator()]
        titles = [a.text() for a in actions]

        hidden_entries = [(w, i) for w, i in bar._hidden_items() if i.get("id") != "sep"]
        assert hidden_entries, "nothing overflowed at the narrow width"
        assert len(actions) == len(hidden_entries), f"overflow menu does not mirror: {titles}"
        for widget, item in hidden_entries:
            if item.get("id") == "menu":
                assert any(a.menu() is widget.menu for a in actions), f"submenu missing: {item}"
            else:
                label = (item.get("text") or "").strip() or item.get("tooltip", "")
                assert label in titles, f"hidden button '{label}' missing from the overflow menu"

        clicks: list[bool] = []
        button_items = [(w, i) for w, i in bar._hidden_items() if i.get("id") == "btn" and w.isEnabled()]
        if button_items:
            widget, item = button_items[0]
            widget.clicked.connect(lambda *_: clicks.append(True))
            label = (item.get("text") or "").strip() or item.get("tooltip", "")
            next(a for a in actions if a.text() == label).trigger()
            assert clicks == [True]

        self._resize_bar(qapp, bar, 2000)
