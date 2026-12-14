"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Tests that hover lookups run off the UI thread and only show results that are still current.
"""

from __future__ import annotations

import threading
import time

import pytest
from PyQt6.QtCore import QPoint
from PyQt6.QtWidgets import QWidget


class _SlowProvider:
    """Hover provider that blocks like a cold Jedi or libclang lookup."""

    def __init__(self, delay: float = 0.4) -> None:
        self.delay = delay
        self.threads: list[str] = []
        self.calls: list[tuple] = []

    def get_hover_display(self, text, line, col, file_path=None):
        """Return markdown for the symbol after a deliberate delay."""
        self.threads.append(threading.current_thread().name)
        self.calls.append((line, col, file_path))
        time.sleep(self.delay)
        return (f"## sym{line}", f"body {line}:{col}")


class _FakeFlyout(QWidget):
    """Hidden flyout widget that records what the controller asks it to show."""

    def __init__(self) -> None:
        super().__init__()
        self.shown: list[tuple] = []
        self._title = ""
        self._body = ""

    def set_documentation(self, title, body):
        """Remember the documentation to display."""
        self._title, self._body = title, body

    def show_at(self, anchor):
        """Record one display without actually showing a window."""
        self.shown.append((self._title, self._body))


def _pump(qapp, until, timeout: float = 3.0) -> bool:
    """Process events until *until()* is true or *timeout* passes."""
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        qapp.processEvents()
        if until():
            return True
        time.sleep(0.01)
    return until()


@pytest.fixture
def hover(qapp, monkeypatch):
    """Return ``(controller, provider, flyout, editor)`` with geometry checks stubbed."""
    from editor.Ironica.code_editor import CodeEditor
    from editor.Ironica.utils.hover_controller import HoverController

    editor = CodeEditor()
    editor.setText("alpha = 1\nbeta = alpha\n")
    editor.current_file_path = "/tmp/hover_case.py"
    provider = _SlowProvider()
    flyout = _FakeFlyout()
    controller = HoverController(editor=editor, flyout=flyout, provider=provider)
    monkeypatch.setattr(controller, "_point_inside_editor", lambda _pos: True)
    monkeypatch.setattr(controller, "_position_flyout_anchor", lambda _l, _c: QPoint(1, 1))
    monkeypatch.setattr(controller, "_update_target_token_rect", lambda: None)
    monkeypatch.setattr(controller, "_track_cursor", lambda: None)
    yield controller, provider, flyout, editor
    controller.shutdown()
    editor.deleteLater()
    qapp.processEvents()


def _aim(controller, line: int, col: int) -> None:
    """Point the controller at *line*/*col* as a mouse rest would."""
    controller._target_line = line
    controller._target_col = col


class TestHoverRunsOffTheUiThread:
    """The provider never runs on the GUI thread."""

    def test_timeout_returns_immediately_and_shows_later(self, qapp, hover):
        """A slow lookup does not block the timer slot; the flyout appears when done."""
        controller, provider, flyout, _editor = hover
        _aim(controller, 1, 8)

        started = time.monotonic()
        controller._on_hover_timeout()
        elapsed = time.monotonic() - started

        assert elapsed < 0.1
        assert _pump(qapp, lambda: flyout.shown)
        assert flyout.shown == [("## sym1", "body 1:8")]
        assert provider.threads == ["DreamStudio-HoverWorker"]

    def test_editor_file_path_reaches_the_provider(self, qapp, hover):
        """The worker passes the hovering editor's own path."""
        controller, provider, flyout, _editor = hover
        _aim(controller, 0, 1)

        controller._on_hover_timeout()

        assert _pump(qapp, lambda: flyout.shown)
        assert provider.calls == [(0, 1, "/tmp/hover_case.py")]


class TestStaleResultsAreDropped:
    """Only the newest lookup for the symbol still under the mouse is shown."""

    def test_moving_to_another_symbol_discards_the_old_result(self, qapp, hover):
        """A result for an old target never replaces the current one."""
        controller, _provider, flyout, _editor = hover
        _aim(controller, 0, 1)
        controller._on_hover_timeout()
        _aim(controller, 1, 8)
        controller._on_hover_timeout()

        assert _pump(qapp, lambda: flyout.shown, timeout=4.0)
        _pump(qapp, lambda: False, timeout=0.6)

        assert flyout.shown == [("## sym1", "body 1:8")]

    def test_cancel_drops_a_late_result(self, qapp, hover):
        """Navigation cancels the lookup that is still running."""
        controller, _provider, flyout, _editor = hover
        _aim(controller, 1, 8)
        controller._on_hover_timeout()

        controller.cancel_pending_hover()
        _pump(qapp, lambda: False, timeout=0.8)

        assert flyout.shown == []

    def test_edited_buffer_drops_a_late_result(self, qapp, hover):
        """Typing while the lookup runs means the answer is no longer trusted."""
        controller, _provider, flyout, editor = hover
        _aim(controller, 1, 8)
        controller._on_hover_timeout()

        editor.setText("alpha = 1\nbeta = alpha + 1\n")
        _pump(qapp, lambda: False, timeout=0.8)

        assert flyout.shown == []


class TestDiagnosticsStayImmediate:
    """Diagnostic labels need no lookup and still show synchronously."""

    def test_diagnostic_label_shows_without_the_provider(self, qapp, hover, monkeypatch):
        """A problem under the mouse opens the error card at once, never the flyout."""
        controller, provider, flyout, editor = hover
        monkeypatch.setattr(editor, "diagnostic_label_at", lambda _l, _c: "E1: bad")
        cards = []
        monkeypatch.setattr(
            editor, "show_diagnostic_card", lambda *args: cards.append(args) or True
        )
        _aim(controller, 1, 8)

        controller._on_hover_timeout()

        assert cards == [(1, 8, "E1: bad")]
        assert flyout.shown == []
        assert provider.calls == []
