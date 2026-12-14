"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Editor popup lifecycle: documentation hover is only requested for code (never for comments or
string literals, in Python and C/C++), and every transient popup is dismissed when the IDE window
is minimized or loses focus, without late results re-opening it.
"""

import pytest
from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtWidgets import QFrame

from harness import code_editor, pump, pump_until

from editor.Ironica.utils.completion import CompletionItem

pytestmark = [pytest.mark.gui, pytest.mark.e2e]

PY_SOURCE = (
    "import os\n"
    "\n"
    "\n"
    "def helper(value):\n"
    '    """Docstring mentions helper and os."""\n'
    "    # comment mentions helper\n"
    '    text = "string with helper"\n'
    "    return os.path.join(value, helper)\n"
)

CPP_SOURCE = (
    '#include "local.h"\n'
    "/* block helper\n"
    "   still comment */\n"
    "int helper(int v) {\n"
    "    // line comment helper\n"
    '    const char* s = "helper";\n'
    "    return helper(v);\n"
    "}\n"
)


class _StubProvider:
    """Hover provider that records every documentation request."""

    def __init__(self) -> None:
        self.requests: list = []

    def get_hover_display(self, text, line, col):
        """Return a documentation card and remember the position."""
        self.requests.append((line, col))
        return "## helper", "Documentation for helper."


def _open(qapp, window, workspace, name: str, source: str):
    """Open *source* as *name* and return its editor."""
    (workspace / name).write_text(source, encoding="utf-8")
    tabs = window.hero_window._text_editor_center.tabs
    tabs.open_file_by_path(str(workspace / name))
    pump(qapp, 400)
    editor = code_editor(tabs.currentWidget())
    editor.setFocus()
    return editor


def _hover(qapp, editor, monkeypatch, line: int, word: str, provider: _StubProvider) -> bool:
    """Fire the hover timer over *word* on *line*; return whether the flyout appeared."""
    controller = editor._hover_controller
    controller.provider = provider
    monkeypatch.setattr(controller, "_point_inside_editor", lambda _pos: True)
    editor._dismiss_hover_flyout(force=True)
    controller._target_line = line
    controller._target_col = editor.text(line).index(word) + 1
    controller._on_hover_timeout()
    return pump_until(qapp, lambda: editor._hover_flyout.isVisible(), 600)


@pytest.fixture
def no_diagnostics(monkeypatch):
    """Make sure no diagnostic label pre-empts documentation hover."""
    from editor.Ironica.code_editor import CodeEditor

    monkeypatch.setattr(CodeEditor, "diagnostic_label_at", lambda self, line, col: "")


class TestHoverOnlyForCode:
    """Documentation hover ignores comments and string literals."""

    @pytest.mark.parametrize(
        "line, word, expected",
        [
            (3, "helper", True),
            (7, "os", True),
            (4, "helper", False),
            (5, "helper", False),
            (6, "helper", False),
        ],
        ids=["def-name", "call", "docstring", "comment", "string"],
    )
    def test_python_hover_targets(
        self, qapp, qa_window, sample_tree, monkeypatch, no_diagnostics, line, word, expected
    ):
        """Python: names in code get documentation; docstrings, comments, strings do not."""
        editor = _open(qapp, qa_window, sample_tree, "hover_probe.py", PY_SOURCE)
        provider = _StubProvider()
        shown = _hover(qapp, editor, monkeypatch, line, word, provider)
        assert shown is expected
        assert bool(provider.requests) is expected, "provider was asked about a non-code token"

    @pytest.mark.parametrize(
        "line, word, expected",
        [
            (3, "helper", True),
            (6, "helper", True),
            (1, "helper", False),
            (2, "still", False),
            (4, "helper", False),
            (5, "helper", False),
        ],
        ids=["declaration", "call", "block-comment", "block-comment-2", "line-comment", "string"],
    )
    def test_cpp_hover_targets(
        self, qapp, qa_window, sample_tree, monkeypatch, no_diagnostics, line, word, expected
    ):
        """C/C++: identifiers get documentation; block/line comments and strings do not."""
        editor = _open(qapp, qa_window, sample_tree, "hover_probe.cpp", CPP_SOURCE)
        provider = _StubProvider()
        shown = _hover(qapp, editor, monkeypatch, line, word, provider)
        assert shown is expected
        assert bool(provider.requests) is expected

    def test_include_targets_are_not_treated_as_strings(self, qapp, qa_window, sample_tree):
        """``#include "file.h"`` keeps its hover (it is not a string literal for hover)."""
        editor = _open(qapp, qa_window, sample_tree, "hover_probe.cpp", CPP_SOURCE)
        position = editor.positionFromLineIndex(0, editor.text(0).index("local"))
        assert editor.is_comment_or_string_at(position) is False

    def test_diagnostics_still_show_inside_comments(
        self, qapp, qa_window, sample_tree, monkeypatch
    ):
        """A diagnostic (e.g. a typo) inside a comment still gets its error card, not the flyout."""
        from editor.Ironica.code_editor import CodeEditor

        monkeypatch.setattr(
            CodeEditor, "diagnostic_label_at", lambda self, line, col: "spelling: helpr"
        )
        editor = _open(qapp, qa_window, sample_tree, "hover_probe.py", PY_SOURCE)
        provider = _StubProvider()
        controller = editor._hover_controller
        controller.provider = provider
        monkeypatch.setattr(controller, "_point_inside_editor", lambda _pos: True)
        controller._target_line = 5
        controller._target_col = editor.text(5).index("helper") + 1
        controller._on_hover_timeout()
        assert editor.error_message_visible()
        assert editor.error_message_text() == "spelling: helpr"
        assert not editor._hover_flyout.isVisible()
        assert provider.requests == []


def _show_popups(qapp, editor):
    """Open the hover flyout and the completion popup over *editor*.

    NOTE: the offscreen platform activates the flyout window despite WA_ShowWithoutActivating,
    and completion closes itself on window deactivation; the main window is re-activated first.
    """
    anchor = editor.mapToGlobal(QPoint(20, 20))
    editor._hover_flyout.set_documentation("## helper", "Documentation.")
    editor._hover_flyout.show_at(anchor)
    pump(qapp, 30)
    editor.window().activateWindow()
    editor.setFocus()
    pump(qapp, 30)
    completion = editor._autocompletion_widget
    completion._show_popup([CompletionItem("helper"), CompletionItem("helpers")])
    pump(qapp, 50)
    assert editor._hover_flyout.isVisible(), "flyout did not open"
    assert completion.popup.isVisible(), "completion did not open"
    return completion


@pytest.fixture
def restore_window(qa_window, qapp):
    """Bring the window back after a minimize test."""
    yield qa_window
    qa_window.showNormal()
    pump(qapp, 50)


class TestPopupsOnMinimize:
    """Minimizing (or deactivating) the IDE removes its popups."""

    def test_minimize_hides_editor_popups(self, qapp, restore_window, sample_tree):
        """Hover flyout and completion popup close when the window is minimized."""
        window = restore_window
        editor = _open(qapp, window, sample_tree, "hover_probe.py", PY_SOURCE)
        completion = _show_popups(qapp, editor)
        window.showMinimized()
        pump(qapp, 50)
        assert not editor._hover_flyout.isVisible()
        assert not completion.popup.isVisible()

    def test_minimize_hides_pinned_flyout_and_other_popups(
        self, qapp, restore_window, sample_tree
    ):
        """Pinned documentation and any other popup/tooltip window close on minimize."""
        window = restore_window
        editor = _open(qapp, window, sample_tree, "hover_probe.py", PY_SOURCE)
        _show_popups(qapp, editor)
        editor._hover_flyout._is_pinned = True
        tooltip = QFrame(window, Qt.WindowType.ToolTip | Qt.WindowType.FramelessWindowHint)
        tooltip.show()
        floating = QFrame(window, Qt.WindowType.Window)
        floating.setObjectName("FloatingPanelFrame")
        floating.show()
        pump(qapp, 30)
        try:
            window.showMinimized()
            pump(qapp, 50)
            assert not editor._hover_flyout.isVisible(), "pinned flyout survived minimize"
            assert not tooltip.isVisible(), "tooltip window survived minimize"
            assert floating.isVisible(), "a floating tool window must not be closed"
        finally:
            editor._hover_flyout._is_pinned = False
            tooltip.deleteLater()
            floating.deleteLater()

    def test_late_results_do_not_reopen_popups(self, qapp, restore_window, sample_tree):
        """Completion and hover results arriving while minimized show nothing."""
        window = restore_window
        editor = _open(qapp, window, sample_tree, "hover_probe.py", PY_SOURCE)
        window.showMinimized()
        pump(qapp, 30)
        completion = editor._autocompletion_widget
        completion._show_popup([CompletionItem("helper")])
        editor._hover_flyout.set_documentation("## helper", "Documentation.")
        editor._hover_flyout.show_at(editor.mapToGlobal(QPoint(20, 20)))
        pump(qapp, 30)
        assert not completion.popup.isVisible()
        assert not editor._hover_flyout.isVisible()

    def test_popups_work_again_after_restore(self, qapp, restore_window, sample_tree):
        """After restoring the window, popups open normally again."""
        window = restore_window
        editor = _open(qapp, window, sample_tree, "hover_probe.py", PY_SOURCE)
        window.showMinimized()
        pump(qapp, 30)
        window.showNormal()
        pump(qapp, 50)
        _show_popups(qapp, editor)

    def test_losing_focus_keeps_pinned_documentation(self, qapp, restore_window, sample_tree):
        """When the IDE loses focus, unpinned popups close but pinned documentation stays."""
        window = restore_window
        editor = _open(qapp, window, sample_tree, "hover_probe.py", PY_SOURCE)
        completion = _show_popups(qapp, editor)
        editor._hover_flyout._is_pinned = True
        try:
            window._popup_guard._on_application_state(Qt.ApplicationState.ApplicationInactive)
            pump(qapp, 30)
            assert not completion.popup.isVisible()
            assert editor._hover_flyout.isVisible()
        finally:
            editor._hover_flyout._is_pinned = False
            editor._dismiss_hover_flyout(force=True)


class TestContextMenuGrouping:
    """The editor context menu is short, with actions grouped in submenus."""

    def test_menu_has_clipboard_actions_and_submenus(self, qapp, qa_window, sample_tree):
        """Top level: Cut, Copy, Paste and the submenus; every old action still exists."""
        from editor.Ironica.right_click import RightClickMenu

        editor = _open(qapp, qa_window, sample_tree, "hover_probe.py", PY_SOURCE)
        menu = RightClickMenu(editor)
        try:
            top = [a.text() for a in menu.actions() if not a.isSeparator()]
            assert top == ["Cut", "Copy", "Paste", "Go To", "Find", "Edit", "Folding", "File", "A.I"]
            groups = {
                key: [a.text() for a in sub.actions() if not a.isSeparator()]
                for key, sub in menu._submenus.items()
            }
            assert groups["goto"] == [
                "Go to Definition",
                "Go to Declaration",
                "Go to Implementation",
                "Find References",
                "Go to Usage",
            ]
            assert groups["edit"] == [
                "Undo",
                "Redo",
                "Comment Current Line",
                "Uncomment Current Line",
                "Format Code",
            ]
            assert len(menu._actions) == 24
        finally:
            menu.deleteLater()

    def test_menu_fits_on_a_small_screen(self, qapp, qa_window, sample_tree):
        """The top-level menu is far shorter than a 600 px screen (no second column)."""
        from editor.Ironica.right_click import RightClickMenu

        editor = _open(qapp, qa_window, sample_tree, "hover_probe.py", PY_SOURCE)
        menu = RightClickMenu(editor)
        try:
            menu.aboutToShow.emit()
            assert menu.sizeHint().height() < 450
        finally:
            menu.deleteLater()

    def test_unavailable_groups_are_disabled(self, qapp, qa_window, sample_tree):
        """A submenu with nothing usable (A.I placeholders) is disabled as a whole."""
        from editor.Ironica.right_click import RightClickMenu

        editor = _open(qapp, qa_window, sample_tree, "hover_probe.py", PY_SOURCE)
        menu = RightClickMenu(editor)
        try:
            menu.aboutToShow.emit()
            assert not menu._submenus["ai"].menuAction().isEnabled()
            assert menu._submenus["edit"].menuAction().isEnabled()
            assert menu._actions["format_code"].isEnabled()
        finally:
            menu.deleteLater()
