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


class TestHoverUsesTheSameCard:
    """Hovering a diagnostic opens the same ``QErrorMessage`` card as a Problems click."""

    @pytest.fixture
    def hovered_editor(self, qapp, monkeypatch):
        """Return ``(editor, controller)`` for a shown editor with one painted diagnostic."""
        from PyQt6.QtCore import QPoint
        from PyQt6.QtWidgets import QMainWindow, QWidget

        from editor.Ironica.code_editor import CodeEditor
        from editor.Ironica.utils.hover_controller import HoverController

        class _Flyout(QWidget):
            """Hidden documentation flyout that records every display."""

            def __init__(self):
                super().__init__()
                self.shown = []

            def set_documentation(self, title, body):
                self.shown.append((title, body))

            def show_at(self, anchor):
                self.shown.append(anchor)

        window = QMainWindow()
        editor = CodeEditor(window)
        window.setCentralWidget(editor)
        window.resize(900, 500)
        window.show()
        editor.setText("x = foo\n")
        editor.set_diagnostic_labels(
            [
                {
                    "start_line": 0,
                    "start_col": 4,
                    "end_line": 0,
                    "end_col": 7,
                    "text": "F821\nundefined name 'foo'\nSource: ruff",
                    "message": "undefined name 'foo'",
                    "severity": "warning",
                    "code": "F821",
                    "source": "ruff",
                }
            ]
        )
        pump(qapp, 30)
        flyout = _Flyout()
        controller = HoverController(editor=editor, flyout=flyout, provider=None)
        monkeypatch.setattr(controller, "_point_inside_editor", lambda _pos: True)
        monkeypatch.setattr(controller, "_position_flyout_anchor", lambda _l, _c: QPoint(1, 1))
        yield editor, controller, flyout
        controller.shutdown()
        editor.hide_error_message()
        window.close()
        window.deleteLater()
        pump(qapp, 20)

    def test_hover_opens_the_error_card_with_structured_fields(self, hovered_editor):
        """The hover card carries the diagnostic's message, severity, code and source."""
        editor, controller, flyout = hovered_editor
        controller._target_line, controller._target_col = 0, 5
        controller._on_hover_timeout()

        assert editor.error_message_visible()
        card = editor._error_popup_widget()
        assert card.message == "undefined name 'foo'"
        assert card.severity() == "warning"
        assert (card.code(), card.source()) == ("F821", "ruff")
        assert card._anchor == (0, 4, 0, 7)
        assert flyout.shown == []

    def test_hover_and_click_cards_match(self, hovered_editor):
        """A Problems click and a hover on the same diagnostic produce an identical card."""
        from editor.analysis.types import Problem
        from editor.workspace_container import WorkspaceContainer

        editor, controller, _flyout = hovered_editor
        controller._target_line, controller._target_col = 0, 5
        controller._on_hover_timeout()
        card = editor._error_popup_widget()
        hovered = (card.message, card.severity(), card.code(), card.source(), card._anchor)
        editor.hide_error_message()

        problem = Problem(
            "/w/a.py", "warning", "undefined name 'foo'", 1, 5,
            end_line=1, end_column=8, code="F821", source="ruff",
        )
        WorkspaceContainer._show_problem_message(None, editor, problem)
        clicked = (card.message, card.severity(), card.code(), card.source(), card._anchor)
        assert editor.error_message_visible()
        assert clicked == hovered

    def test_card_closes_when_the_mouse_leaves(self, hovered_editor, monkeypatch):
        """The hover-opened card closes once the mouse is off both the token and the card."""
        from PyQt6.QtCore import QPoint

        from editor.Ironica.utils import hover_controller as module

        editor, controller, _flyout = hovered_editor
        controller._target_line, controller._target_col = 0, 5
        controller._on_hover_timeout()
        assert controller.diagnostic_card_visible()

        far = editor.viewport().mapToGlobal(QPoint(editor.viewport().width() - 5, 300))
        monkeypatch.setattr(module.QCursor, "pos", staticmethod(lambda: far))
        controller._on_diagnostic_close_poll()
        assert not editor.error_message_visible()

    def test_hover_leaves_a_clicked_card_alone(self, hovered_editor):
        """Hovering plain code never closes a card opened from the Problems panel."""
        editor, controller, _flyout = hovered_editor
        assert editor.show_error_message(0, 4, 0, 7, "clicked", severity="error")
        controller.hide_diagnostic_card()
        assert editor.error_message_visible()

    def test_painted_labels_carry_structured_fields(self, qapp):
        """The Problems panel hands the editor message, severity, code and source per label."""
        from editor.analysis.types import Problem
        from editor.debugger.problems.painting import ProblemsPaintingMixin

        labels = []

        class _Editor:
            def set_diagnostic_ranges(self, ranges):
                pass

            def clear_diagnostics(self):
                pass

            def set_diagnostic_labels(self, items):
                labels.extend(items)

        class _Panel(ProblemsPaintingMixin):
            _underlined_groups = set()

        problem = Problem("/w/a.py", "warning", "undefined name 'foo'", 1, 5, code="F821", source="ruff")
        _Panel()._paint_editor(_Editor(), [problem])
        (label,) = labels
        assert label["message"] == "undefined name 'foo'"
        assert (label["severity"], label["code"], label["source"]) == ("warning", "F821", "ruff")


MULTILINE_SOURCE = "value = call(\n    alpha,\n    beta)\nafter = 1\n"
LONG_SOURCE = "items = [\n" + "".join(f"    item_{index},\n" for index in range(200)) + "]\n"


@pytest.fixture
def shown_editor(qapp):
    """Return a factory that shows a ``CodeEditor`` with the given text in a sized window."""
    from PyQt6.QtWidgets import QMainWindow

    from editor.Ironica.code_editor import CodeEditor

    windows = []

    def make(text: str):
        window = QMainWindow()
        editor = CodeEditor(window)
        window.setCentralWidget(editor)
        window.resize(900, 500)
        window.show()
        editor.setText(text)
        pump(qapp, 30)
        windows.append((window, editor))
        return editor

    yield make
    for window, editor in windows:
        editor.hide_error_message()
        window.close()
        window.deleteLater()
    pump(qapp, 20)


def _label(start_line, start_col, end_line, end_col, message="unclosed call"):
    """Build a structured diagnostic label like the Problems panel paints."""
    return {
        "start_line": start_line,
        "start_col": start_col,
        "end_line": end_line,
        "end_col": end_col,
        "text": message,
        "message": message,
        "severity": "error",
        "code": "E999",
        "source": "ruff",
    }


class TestLineSeparation:
    """Underlines and hit-testing stop at every line break."""

    def test_range_ending_at_next_line_start_stays_on_its_line(self, shown_editor):
        """A range that ends at column 0 of the next line never reaches that line."""
        editor = shown_editor(MULTILINE_SOURCE)
        assert editor.diagnostic_line_segments(3, 0, 4, 0) == [(3, 0, 9)]
        assert editor.diagnostic_line_segments(0, 8, 1, 0) == [(0, 8, 13)]

    def test_multi_line_range_splits_per_line(self, shown_editor):
        """Each line keeps its own segment; continuation lines skip their indentation."""
        editor = shown_editor(MULTILINE_SOURCE)
        assert editor.diagnostic_line_segments(0, 8, 3, 0) == [(0, 8, 13), (1, 4, 10), (2, 4, 9)]

    def test_hit_testing_never_crosses_a_line_break(self, shown_editor):
        """Positions resolve to the problem only inside a line's own segment."""
        editor = shown_editor(MULTILINE_SOURCE)
        editor.set_diagnostic_labels([_label(0, 8, 3, 0)])
        assert editor.diagnostic_label_at(0, 10)
        assert editor.diagnostic_label_at(1, 6)
        assert editor.diagnostic_label_at(2, 8)
        assert not editor.diagnostic_label_at(1, 1)
        assert not editor.diagnostic_label_at(3, 0)
        assert not editor.diagnostic_label_at(0, 2)

    def test_underline_skips_line_breaks_and_the_next_line(self, shown_editor):
        """The squiggle covers each segment but neither the line break nor the next line."""
        from PyQt6.Qsci import QsciScintilla

        editor = shown_editor(MULTILINE_SOURCE)
        editor.set_diagnostic_ranges([(0, 8, 3, 0, "#E5484D", "error")])
        slot = editor._diagnostic_slot("#E5484D")

        def underlined(line, col):
            position = editor.positionFromLineIndex(line, col)
            return bool(editor.SendScintilla(QsciScintilla.SCI_INDICATORVALUEAT, slot, position))

        assert underlined(0, 8) and underlined(1, 4) and underlined(2, 4)
        assert not underlined(0, 13)
        assert not underlined(1, 0)
        assert not underlined(3, 0)


class TestMultiLineAnchoring:
    """Cards point at the hovered line (hover) or the first visible line (click)."""

    def test_click_card_points_at_the_first_line_not_the_last(self, shown_editor):
        """A multi-line problem opens its card under its first line."""
        editor = shown_editor(MULTILINE_SOURCE)
        assert editor.show_error_message(0, 8, 3, 0, "unclosed call", severity="error")
        assert editor._error_popup_widget()._anchor == (0, 8, 0, 13)

    def test_click_card_uses_the_first_visible_line(self, shown_editor):
        """With the start scrolled away, the card points at the first segment on screen."""
        editor = shown_editor(LONG_SOURCE)
        editor.setFirstVisibleLine(100)
        assert editor.show_error_message(0, 8, 201, 0, "unclosed list", scroll=False)
        line, first, end_line, last = editor._error_popup_widget()._anchor
        assert line == end_line == editor.firstVisibleLine()
        assert (first, last) == (4, len(editor.text(line).rstrip("\n")))

    def test_hover_card_follows_the_hovered_line_without_scrolling(self, shown_editor, monkeypatch):
        """Hovering deep inside a long problem opens the card on that line and never scrolls."""
        from PyQt6.QtCore import QPoint
        from PyQt6.QtWidgets import QWidget

        from editor.Ironica.utils.hover_controller import HoverController

        editor = shown_editor(LONG_SOURCE)
        editor.set_diagnostic_labels([_label(0, 8, 201, 0, "unclosed list")])
        editor.setFirstVisibleLine(100)
        controller = HoverController(editor=editor, flyout=QWidget(), provider=None)
        monkeypatch.setattr(controller, "_point_inside_editor", lambda _pos: True)
        monkeypatch.setattr(controller, "_position_flyout_anchor", lambda _l, _c: QPoint(1, 1))
        try:
            for line in (110, 112):
                controller._target_line, controller._target_col = line, 6
                controller._on_hover_timeout()
                assert editor.error_message_visible()
                assert editor._error_popup_widget()._anchor[0] == line
            assert editor.firstVisibleLine() == 100
        finally:
            controller.shutdown()


class TestAppearsOnce:
    """The card fades in once: no opaque frame before the fade, no drift on a quick re-show."""

    @pytest.fixture
    def host(self, qapp):
        """Return a shown host widget for the card."""
        from PyQt6.QtWidgets import QWidget

        widget = QWidget()
        widget.resize(800, 400)
        widget.show()
        pump(qapp, 20)
        yield widget
        widget.close()
        widget.deleteLater()
        pump(qapp, 20)

    @pytest.mark.parametrize("card_type", ["error", "update"])
    def test_first_frame_is_transparent(self, qapp, host, card_type):
        """The card is transparent from its first paint and ends fully opaque at its spot."""
        from PyQt6.QtCore import QPoint

        if card_type == "update":
            from editor.widgets.QUpdateMessage import QUpdateMessage

            card = QUpdateMessage(host)
        else:
            card = QErrorMessage("undefined name 'foo'", host)
        card.setGeometry(40, 60, 420, 90)
        card.show()
        assert card.graphicsEffect().opacity() == 0.0
        pump(qapp, 400)
        assert card.graphicsEffect().opacity() == pytest.approx(1.0)
        assert card.pos() == QPoint(40, 60)

    def test_quick_reshow_does_not_drift(self, qapp, host):
        """Hiding and re-showing mid-animation lands the card exactly where it was placed."""
        from PyQt6.QtCore import QPoint

        card = QErrorMessage("undefined name 'foo'", host)
        card.setGeometry(40, 60, 420, 90)
        card.show()
        pump(qapp, 40)
        card.hide()
        card.setGeometry(40, 60, 420, 90)
        card.show()
        card.hide()
        card.show()
        pump(qapp, 400)
        assert card.pos() == QPoint(40, 60)
        assert card.graphicsEffect().opacity() == pytest.approx(1.0)
