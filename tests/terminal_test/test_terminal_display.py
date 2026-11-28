"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Tests for TerminalDisplay.
"""

import time

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFontMetrics
from PyQt6.QtWidgets import QApplication

from editor.terminal.Emulator.terminal_display import TerminalDisplay


class TestTerminalDisplayBasic:
    def test_instantiation(self, qapp):
        td = TerminalDisplay()
        assert td is not None
        td.deleteLater()
        qapp.processEvents()

    def test_feed_text_updates_screen(self, qapp):
        td = TerminalDisplay()
        td.show()
        qapp.processEvents()
        td.feed("Hello")
        screen = td._screen
        # screen display contains Hello
        row = screen.display[0]
        assert "H" in "".join(row)
        td.deleteLater()

    def test_feed_newline(self, qapp):
        td = TerminalDisplay()
        td.show()
        qapp.processEvents()
        td.feed("A\nB")
        screen = td._screen
        assert "A" in "".join(screen.display[0])
        assert "B" in "".join(screen.display[1])
        td.deleteLater()

    def test_resize(self, qapp):
        td = TerminalDisplay()
        td.resized.emit if False else None
        td._apply_resize() if False else None
        # trigger resize via widget resize
        td.resize(400, 200)
        qapp.processEvents()
        td.deleteLater()

    def test_clear_reset(self, qapp):
        td = TerminalDisplay()
        td.show()
        qapp.processEvents()
        td.feed("Hello")
        td.reset()
        screen = td._screen
        assert "H" not in "".join(screen.display[0])
        td.deleteLater()

    def test_cursor_position_after_text(self, qapp):
        td = TerminalDisplay()
        td.show()
        qapp.processEvents()
        td.feed("abc")
        assert td._screen.cursor.x == 3
        td.deleteLater()


class TestTerminalDisplayMetrics:
    def test_glyph_advance_matches_cell_grid(self, qapp):
        """A drawn run must advance exactly one cell per column so the
        cursor never drifts away from the text."""
        td = TerminalDisplay()
        fm = QFontMetrics(td._font)
        for text in ("a" * 80, "W" * 80, "i" * 80):
            assert fm.horizontalAdvance(text) == 80 * td._cw
        td.deleteLater()
        qapp.processEvents()

    def test_theme_background_applied(self, qapp):
        """The emulator adopts the background colour handed to it."""
        td = TerminalDisplay()
        td.set_theme("#191A1C", "#BCBEC4", "#233558")
        assert td._bg.name().lower() == "#191a1c"
        td.deleteLater()
        qapp.processEvents()

    def test_text_is_inset_from_widget_edges(self, qapp):
        """Content must not touch the widget's top-left corner."""
        td = TerminalDisplay()
        td.resize(400, 200)
        td.show()
        qapp.processEvents()
        td.feed("X")
        qapp.processEvents()

        image = td.grab().toImage()
        first_x = first_y = None
        for y in range(image.height()):
            for x in range(image.width()):
                if image.pixelColor(x, y) != td._bg:
                    first_x, first_y = x, y
                    break
            if first_x is not None:
                break

        assert first_x is not None, "no text pixels rendered"
        # 5px padding on all sides
        assert first_x >= td._PADDING_X
        assert first_y >= td._PADDING_Y
        assert td._PADDING_X == 5
        assert td._PADDING_Y == 5
        td.deleteLater()
        qapp.processEvents()
