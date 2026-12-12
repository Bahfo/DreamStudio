"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Diagnostic card shown under a token after a Problems row is activated: the card carries the
severity, rule code and source given by the caller, stays calm on light and dark surfaces, keeps
its pointer, and the workspace passes the structured fields instead of one joined string.
"""

import pytest
from PyQt6.QtGui import QColor

from harness import pump

from editor.widgets.QErrorMessage import QErrorMessage

pytestmark = [pytest.mark.gui]


class TestCardContent:
    """Message, severity, code and source."""

    def test_details_are_stored(self, qapp):
        """``set_details`` keeps the code and the source for the footer."""
        card = QErrorMessage("undefined name 'foo'")
        card.set_details("F821", "ruff")
        assert (card.code(), card.source()) == ("F821", "ruff")
        card.set_details()
        assert (card.code(), card.source()) == ("", "")

    def test_every_severity_has_an_icon(self, qapp):
        """Each severity resolves an existing icon asset."""
        card = QErrorMessage("x")
        for severity in QErrorMessage.SEVERITY_ACCENTS:
            card.set_severity(severity)
            assert not card._severity_icon().isNull(), severity

    def test_footer_adds_to_the_height(self, qapp):
        """The fitted height holds padding, the message, the footer and the pointer."""
        card = QErrorMessage("short")
        height = card.fitted_size(420).height()
        assert height >= card.PADDING * 2 + card.FOOTER_HEIGHT + card.ARROW_HEIGHT + card.ICON_SIZE

    @pytest.mark.parametrize("surface", ["#2B2B2B", "#FFFFFF"])
    def test_fill_is_a_slight_lift_of_the_surface(self, qapp, surface):
        """The card fill stays close to the editor surface, the text contrasts strongly."""
        card = QErrorMessage("x")
        card.set_theme_color(surface)
        _accent, fill, text = card.style_colors()
        base = QColor(surface)
        assert abs(QColor(fill).lightness() - base.lightness()) <= 24
        assert abs(QColor(text).lightness() - base.lightness()) >= 150

    def test_card_paints_on_both_surfaces(self, qapp):
        """Painting with either pointer direction keeps Qt alive and draws the card."""
        for surface, up in (("#2B2B2B", True), ("#FFFFFF", False)):
            card = QErrorMessage("a message " * 8)
            card.set_theme_color(surface)
            card.set_details("E1", "tool")
            card.set_arrow_up(up)
            card.resize(card.fitted_size(420))
            card.set_arrow_x_position(60)
            image = card.grab().toImage()
            centre = image.pixelColor(image.width() // 2, image.height() // 2)
            assert centre.alpha() > 0


class TestEditorIntegration:
    """``CodeEditor.show_error_message`` forwards the structured fields."""

    def test_show_error_message_applies_severity_code_and_source(self, qapp):
        """The card shown by the editor carries the given severity, code and source."""
        from PyQt6.QtWidgets import QMainWindow

        from editor.Ironica.code_editor import CodeEditor

        window = QMainWindow()
        editor = CodeEditor(window)
        window.setCentralWidget(editor)
        window.resize(900, 500)
        window.show()
        editor.setText("x = foo\n")
        pump(qapp, 30)
        try:
            shown = editor.show_error_message(
                0, 4, 0, 7, "undefined name 'foo'", severity="warning", code="F821", source="ruff"
            )
            assert shown
            card = editor._error_popup_widget()
            assert card.message == "undefined name 'foo'"
            assert card.severity() == "warning"
            assert (card.code(), card.source()) == ("F821", "ruff")
        finally:
            editor.hide_error_message()
            window.close()
            window.deleteLater()
            pump(qapp, 20)

    def test_workspace_passes_structured_fields(self, qapp):
        """The workspace shows the plain message and hands code and source separately."""
        from editor.analysis.types import Problem
        from editor.workspace_container import WorkspaceContainer

        calls = []

        class _Editor:
            def show_error_message(self, *args, **kwargs):
                calls.append((args, kwargs))
                return True

        problem = Problem("/w/a.py", "error", "undefined name 'foo'", 3, 5, code="F821", source="ruff")
        WorkspaceContainer._show_problem_message(None, _Editor(), problem)
        (args, kwargs), = calls
        assert args[:4] == (2, 4, 2, 5)
        assert args[4] == "undefined name 'foo'"
        assert kwargs == {"severity": "error", "code": "F821", "source": "ruff"}
