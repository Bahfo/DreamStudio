"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Tests for the CodeEditor text-highlighter API (``define_highlighter``, ``highlight_range``,
``clear_highlight``, ``clear_all_highlights``, ``highlight_span_at``, ``highlight_spans``) and
the module highlighter it defines.
"""

import pytest


def _destroy_deferred(qapp) -> None:
    """Run pending ``deleteLater`` calls so no editor outlives its test."""
    from PyQt6.QtCore import QCoreApplication, QEvent

    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    qapp.processEvents()


@pytest.fixture
def editor(qapp):
    """Build a CodeEditor holding a small buffer with a non-ASCII prefix."""
    from editor.Ironica.code_editor import CodeEditor

    widget = CodeEditor()
    widget.setText('x = "é"; import numpy\nimport os\n')
    yield widget
    widget.close()
    widget.deleteLater()
    _destroy_deferred(qapp)


def _texts(editor, indicator):
    """Return the highlighted text of every span."""
    data = editor.text().encode("utf-8")
    return [data[a:b].decode("utf-8") for a, b in editor.highlight_spans(indicator)]


class TestModuleHighlighter:
    """The module highlighter is a valid, non-colliding, translucent indicator."""

    def test_module_highlighter_uses_reserved_slot(self, editor):
        assert editor.module_highlighter == editor.MODULE_HL_SLOT == 19

    def test_module_highlighter_slot_is_outside_diagnostic_slots(self, editor):
        assert editor.module_highlighter not in editor._DIAGNOSTIC_SLOT_RANGE
        assert editor.module_highlighter not in (
            editor.BRACKET_HL_SLOT,
            editor.BRACKET_BAD_SLOT,
            editor.OCCURRENCE_HL_SLOT,
        )

    @pytest.mark.parametrize("theme", ["dark", "light", "monokai", "solarized_light"])
    def test_module_highlighter_follows_theme_info_colour(self, editor, theme):
        from PyQt6.Qsci import QsciScintilla
        from PyQt6.QtGui import QColor

        from editor.Ironica.retheme import diagnostic_palette

        editor.retheme(theme)
        slot = editor.module_highlighter
        expected = QColor(diagnostic_palette(theme)["INFO"])
        assert editor.module_highlight_color().name() == expected.name()
        fore = editor.SendScintilla(QsciScintilla.SCI_INDICGETFORE, slot)
        assert fore == editor._scintilla_rgb(expected.name())
        dark = editor.paper().lightness() < 128
        fill, outline = editor.MODULE_HL_DARK_ALPHAS if dark else editor.MODULE_HL_LIGHT_ALPHAS
        assert editor.SendScintilla(QsciScintilla.SCI_INDICGETALPHA, slot) == fill
        assert editor.SendScintilla(QsciScintilla.SCI_INDICGETOUTLINEALPHA, slot) == outline

    def test_module_highlighter_is_flat_rectangle_under_text(self, editor):
        from PyQt6.Qsci import QsciScintilla

        slot = editor.module_highlighter
        assert editor.SendScintilla(QsciScintilla.SCI_INDICGETSTYLE, slot) == QsciScintilla.INDIC_FULLBOX
        assert editor.SendScintilla(QsciScintilla.SCI_INDICGETOUTLINEALPHA, slot) == 0
        assert editor.SendScintilla(QsciScintilla.SCI_INDICGETUNDER, slot) == 1
        assert editor.SendScintilla(QsciScintilla.SCI_INDICGETALPHA, slot) < 128


class TestHighlightRange:
    """Ranges are painted, followed through edits, queried and cleared."""

    def test_highlight_range_uses_character_columns(self, editor):
        col = editor.text(0).index("numpy")
        editor.highlight_range(0, col, 0, col + 5, editor.module_highlighter)
        assert _texts(editor, editor.module_highlighter) == ["numpy"]

    def test_highlight_follows_inserted_lines(self, editor):
        col = editor.text(0).index("numpy")
        editor.highlight_range(0, col, 0, col + 5, editor.module_highlighter)
        editor.insertAt("# header\n", 0, 0)
        assert _texts(editor, editor.module_highlighter) == ["numpy"]

    def test_highlight_survives_retheme(self, editor):
        col = editor.text(0).index("numpy")
        editor.highlight_range(0, col, 0, col + 5, editor.module_highlighter)
        editor.retheme("light")
        assert _texts(editor, editor.module_highlighter) == ["numpy"]

    def test_span_at_reports_run_and_misses_outside(self, editor):
        col = editor.text(0).index("numpy")
        editor.highlight_range(0, col, 0, col + 5, editor.module_highlighter)
        inside = editor.positionFromLineIndex(0, col + 2)
        outside = editor.positionFromLineIndex(1, 0)
        start, end = editor.highlight_span_at(inside, editor.module_highlighter)
        assert editor.text().encode("utf-8")[start:end] == b"numpy"
        assert editor.highlight_span_at(outside, editor.module_highlighter) is None
        assert editor.highlight_span_at(-1, editor.module_highlighter) is None

    def test_clear_highlight_removes_only_its_range(self, editor):
        editor.highlight_range(
            0, editor.text(0).index("numpy"), 0, len('x = "é"; import numpy'), editor.module_highlighter
        )
        editor.highlight_range(1, 7, 1, 9, editor.module_highlighter)
        editor.clear_highlight(1, 0, 1, 9, editor.module_highlighter)
        assert _texts(editor, editor.module_highlighter) == ["numpy"]

    def test_clear_all_highlights_empties_buffer(self, editor):
        editor.highlight_range(0, 0, 0, 1, editor.module_highlighter)
        editor.highlight_range(1, 7, 1, 9, editor.module_highlighter)
        editor.clear_all_highlights(editor.module_highlighter)
        assert editor.highlight_spans(editor.module_highlighter) == []

    def test_define_highlighter_returns_requested_slot(self, editor):
        from PyQt6.QtGui import QColor

        assert editor.define_highlighter(20, QColor("#FF0000"), fill_alpha=40) == 20
        editor.highlight_range(1, 7, 1, 9, 20)
        assert _texts(editor, 20) == ["os"]
        assert _texts(editor, editor.module_highlighter) == []
