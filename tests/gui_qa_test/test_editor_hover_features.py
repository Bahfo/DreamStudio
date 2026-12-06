"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Editor hover features: the diagnostics ruler tints only the line of a hovered tick, Ctrl+hover
underlines exactly the resolvable identifier under the pointer, and the hover documentation
popup renders structured, theme-coloured content.
"""

from pathlib import Path

import pytest
from PyQt6.QtCore import QEvent, QPoint, QPointF, Qt
from PyQt6.QtGui import QMouseEvent
from PyQt6.QtWidgets import QApplication

from harness import assert_alive, pump, pump_until

pytestmark = [pytest.mark.gui, pytest.mark.e2e]

MARKER = 9
UNDERLINE_SLOT = 24
TEXT_SLOT = 25


def _host(qapp, window, workspace: Path, name: str = "main.py"):
    """Open *name* and return its minimap host.

    Args:
        qapp: Live application.
        window: The DreamStudio main window.
        workspace: Workspace root.
        name: File to open.

    Returns:
        The ``MiniMapHostWidget`` hosting the editor.
    """
    from editor.Ironica.utils.minimap import MiniMapHostWidget

    tabs = window.hero_window._text_editor_center.tabs
    tabs.open_file_by_path(str(workspace / name))
    pump(qapp, 300)
    widget = tabs.currentWidget()
    assert isinstance(widget, MiniMapHostWidget), "editor is not hosted with a minimap"
    return widget


def _tinted_lines(editor) -> list[int]:
    """Return every line carrying the ruler hover marker.

    Args:
        editor: The ``CodeEditor``.

    Returns:
        Line numbers in order.
    """
    lines = []
    line = editor.markerFindNext(0, 1 << MARKER)
    while line != -1:
        lines.append(line)
        line = editor.markerFindNext(line + 1, 1 << MARKER)
    return lines


def _ctrl_move(qapp, editor, point: QPoint, ctrl: bool = True) -> None:
    """Send a real mouse-move event to the editor viewport.

    Args:
        qapp: Live application.
        editor: The ``CodeEditor``.
        point: Viewport position.
        ctrl: Hold Ctrl during the move.
    """
    modifiers = (
        Qt.KeyboardModifier.ControlModifier if ctrl else Qt.KeyboardModifier.NoModifier
    )
    viewport = editor.viewport()
    event = QMouseEvent(
        QEvent.Type.MouseMove,
        QPointF(point),
        QPointF(viewport.mapToGlobal(point)),
        Qt.MouseButton.NoButton,
        Qt.MouseButton.NoButton,
        modifiers,
    )
    QApplication.sendEvent(viewport, event)
    pump(qapp, 20)


def _point_in_token(editor, line: int, column: int) -> QPoint:
    """Return the viewport point over the character at *line*/*column*.

    Args:
        editor: The ``CodeEditor``.
        line: 0-based line.
        column: 0-based column.

    Returns:
        A point inside the character cell.
    """
    from PyQt6.Qsci import QsciScintilla

    position = editor.positionFromLineIndex(line, column)
    x = editor.SendScintilla(QsciScintilla.SCI_POINTXFROMPOSITION, 0, position)
    y = editor.SendScintilla(QsciScintilla.SCI_POINTYFROMPOSITION, 0, position)
    height = editor.SendScintilla(QsciScintilla.SCI_TEXTHEIGHT, line)
    return QPoint(x + 2, y + height // 2)


def _indicator_at(editor, slot: int, position: int) -> bool:
    """Return ``True`` when indicator *slot* covers *position*.

    Args:
        editor: The ``CodeEditor``.
        slot: Indicator number.
        position: Byte position.

    Returns:
        The indicator state.
    """
    from PyQt6.Qsci import QsciScintilla

    return bool(
        editor.SendScintilla(QsciScintilla.SCI_INDICATORVALUEAT, slot, position)
    )


class TestDiagnosticsRulerHover:
    """Hovering the ruler tints the diagnostic's own line, and nothing else."""

    def test_empty_lane_space_does_not_tint_the_editor(
        self, qapp, qa_window, sample_tree
    ):
        """Moving over lane space without a tick leaves the editor untouched."""
        from editor.analysis.types import ProblemSeverity

        host = _host(qapp, qa_window, sample_tree)
        ruler, editor = host.ruler, host.editor
        ruler.set_ticks([(editor.lines() - 1, "#ff0000", ProblemSeverity.ERROR)])
        ruler.resize(ruler.width(), 400)
        pump(qapp, 50)
        tick_y = ruler.y_for_line(editor.lines() - 1)
        empty_y = 1 if tick_y > 40 else 390
        ruler.mouseMoveEvent(
            QMouseEvent(
                QEvent.Type.MouseMove,
                QPointF(4, empty_y),
                QPointF(ruler.mapToGlobal(QPoint(4, empty_y))),
                Qt.MouseButton.NoButton,
                Qt.MouseButton.NoButton,
                Qt.KeyboardModifier.NoModifier,
            )
        )
        pump(qapp, 30)
        assert ruler.hovered_line() == -1
        assert editor.hover_line() == -1
        assert _tinted_lines(editor) == []

    def test_hovering_a_tick_tints_exactly_its_line(self, qapp, qa_window, sample_tree):
        """A hovered tick tints its line only; leaving the lane removes the tint."""
        from editor.analysis.types import ProblemSeverity

        host = _host(qapp, qa_window, sample_tree)
        ruler, editor = host.ruler, host.editor
        target = 10
        ruler.set_ticks([(target, "#ff0000", ProblemSeverity.ERROR)])
        ruler.resize(ruler.width(), 400)
        pump(qapp, 50)
        y = ruler.y_for_line(target) + 1
        ruler.mouseMoveEvent(
            QMouseEvent(
                QEvent.Type.MouseMove,
                QPointF(4, y),
                QPointF(ruler.mapToGlobal(QPoint(4, y))),
                Qt.MouseButton.NoButton,
                Qt.MouseButton.NoButton,
                Qt.KeyboardModifier.NoModifier,
            )
        )
        pump(qapp, 30)
        assert ruler.hovered_line() == target
        assert _tinted_lines(editor) == [target]
        ruler.clear_hover()
        pump(qapp, 30)
        assert _tinted_lines(editor) == []
        assert editor.hover_line() == -1

    def test_tick_tooltip_names_severity_and_line(self):
        """The tooltip text names the loudest severity and the 1-based line."""
        from editor.analysis.types import ProblemSeverity
        from editor.Ironica.utils.diagnostics_ruler import DiagnosticsRuler

        single = DiagnosticsRuler.describe([(41, "#f00", ProblemSeverity.ERROR)])
        assert single == "Error · line 42"
        many = DiagnosticsRuler.describe(
            [(40, "#ff0", ProblemSeverity.WARNING), (43, "#f00", ProblemSeverity.ERROR)]
        )
        assert many == "2 problems · lines 41–44"


class TestCtrlHoverLinks:
    """Ctrl+hover underlines the identifier under the pointer when it resolves."""

    def _prepare(
        self, qapp, window, workspace: Path, text: str, resolves=lambda *a: True
    ):
        """Open a scratch file with *text* and a stub resolver."""
        path = workspace / "links.py"
        path.write_text(text, encoding="utf-8")
        host = _host(qapp, window, workspace, "links.py")
        editor = host.editor
        editor.setFocus()
        editor._goto_link._resolver = resolves
        editor._goto_link.invalidate()
        pump(qapp, 50)
        return editor

    def test_link_covers_exactly_the_identifier(self, qapp, qa_window, sample_tree):
        """The underline spans the identifier's bytes, not its neighbours."""
        editor = self._prepare(
            qapp, qa_window, sample_tree, "value = compute_total(items)\n"
        )
        _ctrl_move(qapp, editor, _point_in_token(editor, 0, 12))
        link = editor._goto_link
        assert pump_until(qapp, lambda: link.link is not None, 2000), "no link appeared"
        start, end = link.link
        assert editor.text()[start:end] == "compute_total"
        for slot in (UNDERLINE_SLOT, TEXT_SLOT):
            assert _indicator_at(editor, slot, start)
            assert _indicator_at(editor, slot, end - 1)
            assert not _indicator_at(editor, slot, start - 1)
            assert not _indicator_at(editor, slot, end)
        assert editor.viewport().cursor().shape() == Qt.CursorShape.PointingHandCursor

    def test_moving_between_identifiers_moves_the_link(
        self, qapp, qa_window, sample_tree
    ):
        """The link follows the pointer to another identifier without leaving residue."""
        editor = self._prepare(qapp, qa_window, sample_tree, "first = second\n")
        link = editor._goto_link
        _ctrl_move(qapp, editor, _point_in_token(editor, 0, 1))
        assert pump_until(qapp, lambda: link.link == (0, 5), 2000)
        _ctrl_move(qapp, editor, _point_in_token(editor, 0, 10))
        assert pump_until(qapp, lambda: link.link == (8, 14), 2000)
        assert not _indicator_at(editor, UNDERLINE_SLOT, 0)

    def test_no_link_without_ctrl_or_definition_or_over_space(
        self, qapp, qa_window, sample_tree
    ):
        """No Ctrl, an unresolvable name and whitespace never show a link."""
        editor = self._prepare(
            qapp,
            qa_window,
            sample_tree,
            "known   unknown\n",
            resolves=lambda _p, text, line, col, *_rest: col < 5,
        )
        link = editor._goto_link
        _ctrl_move(qapp, editor, _point_in_token(editor, 0, 1), ctrl=False)
        pump(qapp, 150)
        assert link.link is None
        _ctrl_move(qapp, editor, _point_in_token(editor, 0, 6))
        pump(qapp, 150)
        assert link.link is None, "whitespace was linked"
        _ctrl_move(qapp, editor, _point_in_token(editor, 0, 10))
        pump(qapp, 200)
        assert link.link is None, "an unresolvable name was linked"
        _ctrl_move(qapp, editor, _point_in_token(editor, 0, 2))
        assert pump_until(qapp, lambda: link.link == (0, 5), 2000)

    def test_link_clears_on_ctrl_release_and_edit(self, qapp, qa_window, sample_tree):
        """Releasing Ctrl or editing removes the link and restores the text cursor."""
        from PyQt6.QtGui import QKeyEvent

        editor = self._prepare(qapp, qa_window, sample_tree, "alpha = beta\n")
        link = editor._goto_link
        _ctrl_move(qapp, editor, _point_in_token(editor, 0, 9))
        assert pump_until(qapp, lambda: link.link is not None, 2000)
        release = QKeyEvent(
            QEvent.Type.KeyRelease, Qt.Key.Key_Control, Qt.KeyboardModifier.NoModifier
        )
        QApplication.sendEvent(editor, release)
        pump(qapp, 20)
        assert link.link is None
        assert editor.viewport().cursor().shape() == Qt.CursorShape.IBeamCursor
        _ctrl_move(qapp, editor, _point_in_token(editor, 0, 9))
        assert pump_until(qapp, lambda: link.link is not None, 2000)
        editor.insertAt("# edit\n", 0, 0)
        pump(qapp, 20)
        assert link.link is None
        assert not _indicator_at(editor, UNDERLINE_SLOT, 8 + len("# edit\n"))

    def test_real_provider_links_a_resolvable_name(self, qapp, qa_window, sample_tree):
        """With the Python provider, a call to a defined function becomes a link."""
        path = sample_tree / "links_real.py"
        path.write_text("def helper():\n    return 1\n\n\nhelper()\n", encoding="utf-8")
        editor = _host(qapp, qa_window, sample_tree, "links_real.py").editor
        editor.setFocus()
        link = editor._goto_link
        _ctrl_move(qapp, editor, _point_in_token(editor, 4, 2))
        assert pump_until(
            qapp, lambda: link.link is not None, 8000
        ), "definition not linked"
        start, end = link.link
        assert editor.text()[start:end] == "helper"
        assert_alive(qapp, qa_window)


class TestCtrlHoverLinkReliability:
    """A link must appear even when the first lookup fails or is slow."""

    def _prepare(self, qapp, window, workspace: Path, text: str, resolver):
        """Open a scratch file with *text* and install *resolver*."""
        path = workspace / "links_retry.py"
        path.write_text(text, encoding="utf-8")
        editor = _host(qapp, window, workspace, "links_retry.py").editor
        editor.setFocus()
        editor._goto_link._resolver = resolver
        editor._goto_link.invalidate()
        pump(qapp, 50)
        return editor

    def test_failed_lookup_is_retried_not_cached(self, qapp, qa_window, sample_tree):
        """A lookup that fails (``None``/exception) is retried while the pointer stays put."""
        outcomes = iter([None, RuntimeError("busy")])

        def flaky(*_args):
            outcome = next(outcomes, True)
            if isinstance(outcome, Exception):
                raise outcome
            return outcome

        editor = self._prepare(qapp, qa_window, sample_tree, "alpha = beta\n", flaky)
        link = editor._goto_link
        _ctrl_move(qapp, editor, _point_in_token(editor, 0, 9))
        assert pump_until(
            qapp, lambda: link.link == (8, 12), 4000
        ), "the link never appeared after a transient lookup failure"

    def test_negative_result_expires(self, qapp, qa_window, sample_tree):
        """A "no definition" answer is re-checked once it is stale."""
        answers = iter([False])
        editor = self._prepare(
            qapp,
            qa_window,
            sample_tree,
            "alpha = beta\n",
            lambda *_a: next(answers, True),
        )
        link = editor._goto_link
        link.NEGATIVE_TTL_S = 0.2
        _ctrl_move(qapp, editor, _point_in_token(editor, 0, 9))
        pump(qapp, 150)
        assert link.link is None
        pump(qapp, 250)
        _ctrl_move(qapp, editor, _point_in_token(editor, 0, 10))
        assert pump_until(
            qapp, lambda: link.link == (8, 12), 2000
        ), "a stale negative result was never re-checked"

    def test_ctrl_autorepeat_release_keeps_the_link(self, qapp, qa_window, sample_tree):
        """Auto-repeated Ctrl release events (held key) do not remove the link."""
        from PyQt6.QtGui import QKeyEvent

        editor = self._prepare(
            qapp, qa_window, sample_tree, "alpha = beta\n", lambda *_a: True
        )
        link = editor._goto_link
        _ctrl_move(qapp, editor, _point_in_token(editor, 0, 9))
        assert pump_until(qapp, lambda: link.link is not None, 2000)
        repeat = QKeyEvent(
            QEvent.Type.KeyRelease,
            Qt.Key.Key_Control,
            Qt.KeyboardModifier.NoModifier,
            "",
            True,
        )
        QApplication.sendEvent(editor, repeat)
        pump(qapp, 20)
        assert link.link == (8, 12), "an auto-repeat release cleared the link"

    def test_provider_quick_check_is_preferred(self, qapp, qa_window):
        """``is_navigable`` replaces the full definition lookup when a provider has it."""
        from editor.Ironica.utils.goto_link import GotoLinkController

        class Provider:
            def __init__(self, answer):
                self.answer = answer
                self.definition_calls = 0

            def is_navigable(self, *_args):
                return self.answer

            def get_definition_location(self, *_args):
                self.definition_calls += 1
                return [("x", 0, 0)]

        resolve = GotoLinkController._default_resolver
        for answer in (True, False, None):
            provider = Provider(answer)
            assert resolve(None, provider, "", 0, 0, None, None) is answer
            assert provider.definition_calls == 0


class TestHoverDocument:
    """Provider hover Markdown becomes a structured document."""

    BODY = (
        "```python\ngreet(name: str, excited: bool=False) -> str\n```\n\n"
        "### Parameters (2)\n\n- **name** `str`\n\n- **excited** `bool` = `False`\n\n"
        "**Returns:** `str`\n\n---\n\nReturn a greeting for *name*.\n\n"
        "Args:\n    name: Person to greet.\n    excited: Add an\n        exclamation mark.\n\n"
        "Returns:\n    The greeting text.\n\nRaises:\n    ValueError: When *name* is empty."
    )

    def test_python_hover_is_structured(self):
        """Signature, parameters, docstring descriptions, returns and raises are separated."""
        from editor.Ironica.utils.hover_document import parse_hover

        doc = parse_hover("## greet (Function)", self.BODY)
        assert (doc.name, doc.kind, doc.language) == ("greet", "Function", "python")
        assert doc.signature.startswith("greet(")
        assert [(p.name, p.type, p.default) for p in doc.params] == [
            ("name", "str", ""),
            ("excited", "bool", "False"),
        ]
        assert doc.params[1].description == "Add an exclamation mark."
        assert (doc.returns, doc.returns_description) == ("str", "The greeting text.")
        assert doc.raises == [("ValueError", "When *name* is empty.")]
        assert doc.description == "Return a greeting for *name*."
        assert doc.fallback_markdown is None

    def test_rest_and_numpy_docstrings(self):
        """reST fields and NumPy sections are parsed like Google sections."""
        from editor.Ironica.utils.hover_document import parse_docstring

        _desc, rest = parse_docstring(
            ":param x: The x.\n:type x: int\n:raises KeyError: Missing."
        )
        assert rest[0] == ("params", [("x", "int", "The x.")], "")
        desc, numpy = parse_docstring(
            "Summary.\n\nParameters\n----------\nx : int\n    The x."
        )
        assert desc == "Summary."
        assert numpy[0] == ("params", [("x", "int", "The x.")], "")

    def test_unrecognised_bodies_fall_back_to_markdown(self):
        """Diagnostics and free-form bodies render as Markdown."""
        from editor.Ironica.utils.hover_document import parse_hover

        doc = parse_hover("## Diagnostic", "Undefined name `foo` (F821)")
        assert doc.fallback_markdown == "Undefined name `foo` (F821)"

    def test_cpp_declarations_are_kept_whole(self):
        """C++ parameter declarations from the provider stay intact."""
        from editor.Ironica.utils.hover_document import parse_hover

        doc = parse_hover(
            "## add (Function)",
            "```cpp\nint add(int a, int b)\n```\n\n### Parameters (2)\n\n- `int a`\n\n- `int b`\n\n"
            "**Returns:** `int`",
        )
        assert [p.name for p in doc.params] == ["int a", "int b"]
        assert doc.returns == "int"


class TestDocumentationPopup:
    """The popup renders the structured document with theme colours."""

    def _flyout(self, qapp, window, workspace):
        """Return the active editor's documentation popup."""
        editor = _host(qapp, window, workspace).editor
        flyout = editor._hover_flyout
        assert flyout is not None, "the Python editor has no documentation popup"
        return flyout

    def test_popup_renders_sections_and_fits_its_content(
        self, qapp, qa_window, sample_tree
    ):
        """The popup shows the sections table and is sized to its content."""
        flyout = self._flyout(qapp, qa_window, sample_tree)
        flyout.set_documentation("## greet (Function)", TestHoverDocument.BODY)
        flyout.show_at(QPoint(50, 50))
        pump(qapp, 100)
        text = flyout.browser.toPlainText()
        for expected in (
            "greet(",
            "Params:",
            "Returns:",
            "Raises:",
            "Person to greet.",
        ):
            assert expected in text
        assert "Function" == flyout._kind_label.text()
        inner = flyout.WIDTH - 2 * flyout.BORDER
        expected = flyout.content_height(inner) + flyout._footer.sizeHint().height() + 2
        assert flyout.height() == max(
            flyout.MIN_HEIGHT, min(flyout.MAX_HEIGHT, expected)
        )
        flyout.dismiss(force=True)

    def test_footer_actions(self, qapp, qa_window, sample_tree):
        """Go to Source emits its signal; Pin keeps the popup open until unpinned."""
        flyout = self._flyout(qapp, qa_window, sample_tree)
        flyout.set_documentation("## greet (Function)", TestHoverDocument.BODY)
        flyout.show_at(QPoint(50, 50))
        hits = []
        flyout.jump_to_source_requested.connect(lambda: hits.append(True))
        flyout.btn_source.click()
        assert hits == [True]
        flyout.show_at(QPoint(50, 50))
        flyout.btn_pin.click()
        assert flyout.is_pinned and flyout.btn_pin.text() == "Pinned"
        flyout.dismiss()
        assert flyout.isVisible(), "a pinned popup closed"
        flyout.btn_dismiss.click()
        assert not flyout.isVisible() and not flyout.is_pinned

    def test_popup_follows_theme_changes(self, qapp, qa_window, sample_tree):
        """Switching themes recolours the popup and its rendered content."""
        flyout = self._flyout(qapp, qa_window, sample_tree)
        flyout.set_documentation("## greet (Function)", TestHoverDocument.BODY)
        dark_bg = flyout.definition_bg.name()
        dark_html = flyout.browser.toHtml()
        qa_window._set_theme_by_name("light")
        pump(qapp, 150)
        assert flyout.definition_bg.name() != dark_bg
        assert flyout.browser.toHtml() != dark_html
        qa_window._set_theme_by_name("dark")
        pump(qapp, 50)
