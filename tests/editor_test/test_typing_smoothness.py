"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Tests for the UI-thread work that runs while the user types (minimap repaint, garbage collection).
"""

from __future__ import annotations

import gc
import time

import pytest


def _pump(qapp, seconds: float) -> None:
    """Process events for *seconds*."""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        qapp.processEvents()
        time.sleep(0.005)


@pytest.fixture
def minimap(qapp, monkeypatch):
    """Return ``(minimap, flushes)`` where *flushes* counts cache rebuilds."""
    from editor.Ironica.code_editor import CodeEditor
    from editor.Ironica.utils.minimap import VirtualMinimap

    editor = CodeEditor()
    editor.setText("line\n" * 50)
    widget = VirtualMinimap(editor)
    flushes: list[float] = []
    original = widget._invalidate_cache

    def counting_invalidate():
        flushes.append(time.monotonic())
        original()

    monkeypatch.setattr(widget, "_invalidate_cache", counting_invalidate)
    yield widget, flushes
    widget.deleteLater()
    editor.deleteLater()
    qapp.processEvents()


class TestMinimapTypingDebounce:
    """The minimap repaints once per typing burst instead of once per keystroke."""

    def test_burst_of_keystrokes_flushes_once(self, qapp, minimap):
        """Ten quick edits produce a single cache rebuild after the burst settles."""
        from editor.Ironica.utils.minimap import _TEXT_REPAINT_DEBOUNCE_MS

        widget, flushes = minimap
        for _ in range(10):
            widget._on_source_text_changed()

        assert flushes == []
        _pump(qapp, _TEXT_REPAINT_DEBOUNCE_MS / 1000.0 + 0.15)

        assert len(flushes) == 1

    def test_continuous_typing_is_never_stale_for_long(self, qapp, minimap):
        """Typing without pauses still refreshes the minimap within the ceiling."""
        from editor.Ironica.utils.minimap import _TEXT_REPAINT_MAX_MS

        widget, flushes = minimap
        started = time.monotonic()
        while time.monotonic() - started < (_TEXT_REPAINT_MAX_MS / 1000.0) * 2.5:
            widget._on_source_text_changed()
            _pump(qapp, 0.04)

        assert len(flushes) >= 2


class TestStartupHeapFreeze:
    """Long-lived startup objects are excluded from later full collections."""

    def test_collects_then_freezes_exactly_once(self, monkeypatch):
        """The first call collects and freezes; later calls do nothing."""
        from editor.utils import gc_tuning

        calls: list[str] = []
        monkeypatch.setattr(gc_tuning, "_frozen", False)
        monkeypatch.setattr(gc, "collect", lambda *a: calls.append("collect") or 0)
        monkeypatch.setattr(gc, "freeze", lambda: calls.append("freeze"))

        assert gc_tuning.freeze_startup_heap() is True
        assert gc_tuning.freeze_startup_heap() is False
        assert calls == ["collect", "freeze"]
