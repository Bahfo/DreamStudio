"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Signature help core: the call-context scanner, parameter offsets, popup rendering, and the
controller's trigger/dismiss behaviour driven through a real CodeEditor with a scripted provider.
"""

import time

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor
from PyQt6.QtTest import QTest

from editor.Ironica.language_engine import BaseLanguageProvider
from editor.Ironica.utils.signature_help import (
    SignatureHelp,
    SignatureHelpController,
    SignatureInformation,
    find_call_context,
    parameter_offsets,
    render_signature_html,
)


def _context(source: str, language: str = "python"):
    """Run the scanner with the caret at ``|`` in *source*.

    Args:
        source: Text containing one ``|`` caret marker.
        language: Language id.

    Returns:
        ``(open_paren_offset, active_argument)`` or None.
    """
    offset = source.index("|")
    text = source.replace("|", "")
    found = find_call_context(text, offset, language)
    return None if found is None else (found.open_paren, found.active_argument)


class TestFindCallContext:
    """The scanner finds the innermost call and the argument under the caret."""

    @pytest.mark.parametrize(
        ("source", "expected"),
        [
            ("foo(|", (3, 0)),
            ("foo(a, b|", (3, 1)),
            ("foo(a, (1, 2), |", (3, 2)),
            ("foo(a, [1, 2], {3: 4}, |", (3, 3)),
            ("outer(inner(1, |", (11, 1)),
            ("outer(inner(1), |", (5, 1)),
            ("print(x, |", (5, 1)),
            ("foo('a, b', |", (3, 1)),
            ('foo("""x(, """, |', (3, 1)),
            ("foo(a # c, d\n, |", (3, 1)),
        ],
    )
    def test_python_calls(self, source, expected) -> None:
        """Python strings, comments and nesting are respected."""
        assert _context(source) == expected

    @pytest.mark.parametrize(
        "source",
        ["foo(a)|", "if (|", "x = (1, |", "while (a, |", "foo('unterminated, |", ""],
    )
    def test_python_non_calls(self, source) -> None:
        """Closed calls, keyword parentheses, tuples and open strings give no context."""
        if not source:
            assert find_call_context("", 0) is None
            return
        assert _context(source) is None

    @pytest.mark.parametrize(
        ("source", "expected"),
        [
            ("add(1, /* , */ 2, |", (3, 2)),
            ("add(1, // ,\n |", (3, 1)),
            ("f(\"a)\", 'b', |", (1, 2)),
            ('f(R"(a,b))", |', (1, 1)),
            ("v<int>(1, |", (6, 1)),
            ('s.m("x", |', (3, 1)),
        ],
    )
    def test_cpp_calls(self, source, expected) -> None:
        """C++ comments, char/string/raw-string literals and templates are respected."""
        assert _context(source, "cpp") == expected

    @pytest.mark.parametrize(
        "source", ["if (x, |", "call([&]{ int y = (1, |", "switch (|"]
    )
    def test_cpp_non_calls(self, source) -> None:
        """Statements and lambda bodies end the call context."""
        assert _context(source, "cpp") is None

    def test_argument_start_points_past_the_last_comma(self) -> None:
        """``argument_start`` is where the current argument begins."""
        text = "add(1, 2, "
        found = find_call_context(text, len(text), "cpp")
        assert found is not None
        assert text[: found.argument_start] == "add(1, 2,"


class TestRendering:
    """Labels are split into parameters and the active one is emphasised."""

    def test_parameter_offsets_find_each_parameter(self) -> None:
        """Offsets follow the parameters left to right, even with repeated text."""
        label = "f(a: int, b: int) -> int"
        spans = parameter_offsets(label, ["a: int", "b: int"], label.index("("))
        assert [label[s:e] for s, e in spans] == ["a: int", "b: int"]

    def test_active_parameter_is_bold_and_escaped(self) -> None:
        """The active parameter is wrapped in bold; markup in the label is escaped."""
        label = "f(vector<int> v, int n)"
        signature = SignatureInformation(
            label=label,
            parameters=parameter_offsets(label, ["vector<int> v", "int n"], 1),
        )
        rendered = render_signature_html(
            signature, 1, 0, 1, QColor("#888888"), QColor("#00aaff")
        )
        assert "vector&lt;int&gt; v" in rendered
        assert '<u style="color:#00aaff">int n</u>' in rendered

    def test_overload_counter_only_with_several_signatures(self) -> None:
        """The ``n/m`` counter appears only when there are overloads."""
        signature = SignatureInformation(label="f()")
        single = render_signature_html(
            signature, -1, 0, 1, QColor("gray"), QColor("blue")
        )
        many = render_signature_html(
            signature, -1, 1, 3, QColor("gray"), QColor("blue")
        )
        assert "2/3" in many
        assert "/1" not in single


class _ScriptedProvider(BaseLanguageProvider):
    """Provider returning a fixed two-overload signature for any call."""

    def __init__(self) -> None:
        """Create the provider and its call log."""
        super().__init__()
        self.calls: list[tuple[int, int]] = []

    def get_hover_hint(self, text, line, col):
        """Return nothing."""
        return None

    def get_definition_location(self, text, line, col):
        """Return nothing."""
        return None

    def format_source(self, source_code):
        """Return the source unchanged."""
        return source_code

    def get_signature_help(self, text, line, col, file_path=None):
        """Return two overloads of ``add``."""
        self.calls.append((line, col))
        first = "add(a, b)"
        second = "add(a, b, c)"
        return SignatureHelp(
            signatures=(
                SignatureInformation(first, parameter_offsets(first, ["a", "b"], 3)),
                SignatureInformation(
                    second, parameter_offsets(second, ["a", "b", "c"], 3)
                ),
            ),
            active_signature=0,
            active_parameter=-1,
        )


@pytest.fixture
def scripted_editor(qapp):
    """Provide a visible CodeEditor with a signature-help controller on a scripted provider.

    Args:
        qapp: Live QApplication.

    Yields:
        ``(editor, controller, provider)``.
    """
    from editor.Ironica.code_editor import CodeEditor

    editor = CodeEditor()
    editor.resize(600, 300)
    editor.show()
    editor.activateWindow()
    editor.setFocus()
    provider = _ScriptedProvider()
    editor.current_provider = provider
    controller = SignatureHelpController(editor, provider, "python")
    yield editor, controller, provider
    controller.shutdown()
    editor.close()
    editor.deleteLater()
    qapp.processEvents()


def _wait(qapp, predicate, timeout: float = 3.0) -> bool:
    """Process events until *predicate* holds.

    Args:
        qapp: Live QApplication.
        predicate: Condition to wait for.
        timeout: Seconds to wait.

    Returns:
        Whether the condition became true.
    """
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        qapp.processEvents()
        if predicate():
            return True
        time.sleep(0.01)
    return predicate()


class TestController:
    """Typing a call opens the hints; leaving it, Escape or focus loss closes them."""

    def test_open_paren_shows_hints_and_comma_moves_the_argument(
        self, qapp, scripted_editor
    ) -> None:
        """``(`` opens the popup; ``,`` advances the highlighted argument."""
        editor, controller, _provider = scripted_editor
        QTest.keyClicks(editor, "add(")
        assert _wait(qapp, controller.is_visible), "popup did not open"
        assert "<u" in controller.popup.label.text()
        assert ">a</u>" in controller.popup.label.text()

        QTest.keyClicks(editor, "1, ")
        assert _wait(qapp, lambda: ">b</u>" in controller.popup.label.text())

    def test_arrows_cycle_overloads(self, qapp, scripted_editor) -> None:
        """Down shows the next overload while the completion list is closed."""
        editor, controller, _provider = scripted_editor
        QTest.keyClicks(editor, "add(")
        assert _wait(qapp, controller.is_visible)
        assert "1/2" in controller.popup.label.text()
        QTest.keyClick(editor, Qt.Key.Key_Down)
        assert "2/2" in controller.popup.label.text()
        assert ", b, c)</code>" in controller.popup.label.text()

    def test_escape_and_leaving_the_call_hide_the_popup(
        self, qapp, scripted_editor
    ) -> None:
        """Escape closes the popup; typing the closing parenthesis also closes it."""
        editor, controller, _provider = scripted_editor
        QTest.keyClicks(editor, "add(")
        assert _wait(qapp, controller.is_visible)
        QTest.keyClick(editor, Qt.Key.Key_Escape)
        assert not controller.is_visible()

        QTest.keyClicks(editor, "1,")
        assert _wait(qapp, controller.is_visible)
        editor.setText("add(1)")
        editor.setCursorPosition(0, 6)
        assert _wait(qapp, lambda: not controller.is_visible())

    def test_plain_typing_never_queries_the_provider(
        self, qapp, scripted_editor
    ) -> None:
        """Without ``(``/``,`` or an explicit trigger the provider is not asked."""
        editor, _controller, provider = scripted_editor
        QTest.keyClicks(editor, "value = 1")
        _wait(qapp, lambda: False, timeout=0.3)
        assert provider.calls == []

    def test_explicit_trigger_inside_existing_call(self, qapp, scripted_editor) -> None:
        """``trigger()`` shows hints for a call typed earlier."""
        editor, controller, _provider = scripted_editor
        editor.setText("add(1, 2)")
        editor.setCursorPosition(0, 7)
        controller.trigger()
        assert _wait(qapp, controller.is_visible)
        assert ">b</u>" in controller.popup.label.text()

    def test_provider_change_hides_the_popup(self, qapp, scripted_editor) -> None:
        """When the editor's provider changes (binary view, language switch) hints stop."""
        editor, controller, _provider = scripted_editor
        QTest.keyClicks(editor, "add(")
        assert _wait(qapp, controller.is_visible)
        editor.current_provider = None
        QTest.keyClicks(editor, "1, ")
        assert _wait(qapp, lambda: not controller.is_visible())
