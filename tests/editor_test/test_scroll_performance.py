"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Tests for the scroll-path optimisations: colour-swatch lines are scanned once until the text
changes (and still show/clear correctly), and the minimap caches its per-line bars until the
buffer changes.
"""

import pytest


def _destroy_deferred(qapp) -> None:
    """Run pending ``deleteLater`` calls so no editor outlives its test."""
    from PyQt6.QtCore import QCoreApplication, QEvent

    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    qapp.processEvents()


@pytest.fixture
def editor(qapp):
    """Build and show a CodeEditor with one colour literal every ten lines."""
    from editor.Ironica.code_editor import CodeEditor

    widget = CodeEditor()
    lines = [f'c{i} = "#ff0000"' if i % 10 == 0 else f"value_{i} = {i}" for i in range(400)]
    widget.setText("\n".join(lines))
    widget.resize(600, 300)
    widget.show()
    qapp.processEvents()
    yield widget
    widget.close()
    widget.deleteLater()
    _destroy_deferred(qapp)


def _color_marker_lines(editor) -> list[int]:
    """Return the lines that carry a colour-swatch marker."""
    mask = editor._COLOR_MARKER_MASK
    return [line for line in range(editor.lines()) if editor.markersAtLine(line) & mask]


class TestColorIndicatorScrolling:
    """Swatch markers are computed once per visible line until the text changes."""

    def test_visible_color_lines_get_swatches(self, editor):
        editor.update_visible_color_indicators()
        marked = _color_marker_lines(editor)
        assert marked and all(line % 10 == 0 for line in marked)

    def test_rescroll_does_not_rescan_lines(self, editor, monkeypatch):
        editor.update_visible_color_indicators()
        calls = []
        monkeypatch.setattr(editor, "update_line_color_indicator", calls.append)
        editor.update_visible_color_indicators()
        assert calls == []

    def test_text_change_rescans_visible_lines(self, editor, monkeypatch):
        editor.update_visible_color_indicators()
        editor.insertAt("x", 1, 0)
        calls = []
        monkeypatch.setattr(editor, "update_line_color_indicator", calls.append)
        editor.update_visible_color_indicators()
        assert calls

    def test_removed_color_literal_loses_its_swatch(self, editor):
        editor.update_visible_color_indicators()
        assert 0 in _color_marker_lines(editor)
        editor.setSelection(0, 0, 0, len(editor.text(0)))
        editor.replaceSelectedText("plain = 1")
        editor.update_visible_color_indicators()
        assert 0 not in _color_marker_lines(editor)


class TestMinimapBarCache:
    """The minimap classifies each line once and forgets it when the text changes."""

    @pytest.fixture
    def minimap(self, editor):
        from editor.Ironica.utils.minimap import VirtualMinimap

        return VirtualMinimap(editor)

    def test_bars_classify_lines(self, minimap, editor):
        editor.setText('# note\nimport os\nPoint = 1\n    pass\n\n"""doc"""')
        minimap._invalidate_cache()
        assert minimap._line_bar(0) == (6, "_line_comment_color")
        assert minimap._line_bar(1) == (9, "_line_import_color")
        assert minimap._line_bar(2) == (9, "_line_class_color")
        assert minimap._line_bar(3) == (8, "_line_default_color")
        assert minimap._line_bar(4) is None
        assert minimap._line_bar(5)[1] == "_line_string_color"

    def test_bar_cache_is_dropped_on_text_change(self, minimap, editor):
        minimap._line_bar(0)
        assert 0 in minimap._bar_cache
        minimap._flush_text_change()
        assert minimap._bar_cache == {}

    def test_paint_draws_bars(self, qapp, minimap):
        minimap.resize(110, 300)
        image = minimap.grab().toImage()
        background = image.pixelColor(100, 299)
        assert any(image.pixelColor(x, y) != background for x in range(4, 40) for y in range(2, 60))
