"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Regression tests: the terminal must render its text at the display's physical resolution. A backing
store sized in logical pixels is stretched on scaled displays (HiDPI or 125%/150% fractional scaling,
common on Linux Mint/Cinnamon), which made terminal text look blurry.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = [pytest.mark.gui, pytest.mark.regression]

_PROJECT_ROOT = Path(__file__).resolve().parents[2]

_PROBE = """
import sys
sys.path.insert(0, {root!r})
from PyQt6.QtWidgets import QApplication
app = QApplication(sys.argv)
import logging; logging.disable(logging.CRITICAL)
from editor.terminal.Emulator.terminal_display import TerminalDisplay
display = TerminalDisplay(); display.resize(400, 100); display.show()
for _ in range(5): app.processEvents()
display.feed("hello world\\r\\n$ ")
for _ in range(10): app.processEvents()
display.repaint()
store = display._backing_store
print(display.devicePixelRatioF(), store.width(), store.height(), store.devicePixelRatio())
"""


def _store_at_scale(scale: str) -> tuple[float, int, int, float]:
    """Render a terminal in a fresh Qt process at *scale* and report its backing store.

    Args:
        scale: Value for ``QT_SCALE_FACTOR``.

    Returns:
        ``(widget dpr, store width, store height, store dpr)``.
    """
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_SCALE_FACTOR=scale)
    result = subprocess.run(
        [sys.executable, "-c", _PROBE.format(root=str(_PROJECT_ROOT))],
        capture_output=True,
        text=True,
        env=env,
        timeout=60,
        check=False,
    )
    lines = [line for line in result.stdout.splitlines() if line.strip()]
    assert lines, f"probe produced no output: {result.stderr[-500:]}"
    dpr, width, height, store_dpr = lines[-1].split()
    return float(dpr), int(width), int(height), float(store_dpr)


class TestBackingStoreResolution:
    """The terminal's offscreen buffer must match the physical pixel grid."""

    @pytest.mark.parametrize("scale", ["2", "1.25"])
    def test_scaled_display_renders_at_physical_resolution(self, scale: str) -> None:
        """On a scaled display the store has ``size * dpr`` pixels and is tagged with that ratio."""
        dpr, width, height, store_dpr = _store_at_scale(scale)

        assert dpr == pytest.approx(float(scale))
        assert store_dpr == pytest.approx(dpr)
        assert width >= round(400 * dpr) - 1
        assert height >= round(100 * dpr) - 1

    def test_unscaled_display_is_unchanged(self, qapp) -> None:
        """At 100% the store is exactly the widget size, as before."""
        from editor.terminal.Emulator.terminal_display import TerminalDisplay

        display = TerminalDisplay()
        display.resize(300, 80)
        store = display._create_backing_store()

        assert store.devicePixelRatio() == pytest.approx(display.devicePixelRatioF())
        assert store.deviceIndependentSize().toSize() == display.size()

    def test_store_is_recreated_when_scaling_changes(self, qapp, monkeypatch) -> None:
        """Moving to a screen with another scale factor invalidates and rebuilds the store."""
        from editor.terminal.Emulator.terminal_display import TerminalDisplay

        display = TerminalDisplay()
        display.resize(300, 80)
        display._backing_store = display._create_backing_store()
        assert display._backing_store_stale() is False

        monkeypatch.setattr(display, "devicePixelRatioF", lambda: 2.0)
        assert display._backing_store_stale() is True

        store = display._create_backing_store()
        assert store.devicePixelRatio() == pytest.approx(2.0)
        assert (store.width(), store.height()) == (600, 160)

    def test_store_is_recreated_on_resize(self, qapp) -> None:
        """A size change still invalidates the store."""
        from editor.terminal.Emulator.terminal_display import TerminalDisplay

        display = TerminalDisplay()
        display.resize(300, 80)
        display._backing_store = display._create_backing_store()
        display.resize(320, 80)

        assert display._backing_store_stale() is True
