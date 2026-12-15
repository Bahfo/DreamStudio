"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Live signature help: typing a call in the real window shows the parameter hints from the real
Python provider, the explicit trigger command works, and Escape closes the hints.
"""

import time
from pathlib import Path

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtTest import QTest

from harness import assert_alive, code_editor, pump, type_text

pytestmark = [pytest.mark.gui, pytest.mark.e2e]


def _editor_for(qapp, window, path: Path):
    """Open *path* and return its focused CodeEditor with the caret at the end.

    Args:
        qapp: Live QApplication instance.
        window: The DreamStudio main window.
        path: File to open.

    Returns:
        The CodeEditor.
    """
    window.hero_window._text_editor_center.tabs.open_file_by_path(str(path))
    pump(qapp, 300)
    editor = code_editor(window.hero_window._text_editor_center.current_editor())
    editor.setFocus()
    last = editor.lines() - 1
    editor.setCursorPosition(last, len(editor.text(last)))
    pump(qapp, 50)
    return editor


def _wait(qapp, predicate, timeout: float = 10.0) -> bool:
    """Process events until *predicate* holds.

    Args:
        qapp: Live QApplication instance.
        predicate: Condition to wait for.
        timeout: Seconds to wait (Jedi may be cold).

    Returns:
        Whether the condition became true.
    """
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        pump(qapp, 30)
        if predicate():
            return True
    return predicate()


class TestSignatureHelpLive:
    """Parameter hints in the live IDE."""

    def test_typing_a_call_shows_the_parameters(self, qapp, qa_window, sample_tree):
        """Typing ``greet(`` shows ``name: str`` emphasised; Escape closes it."""
        window = qa_window
        editor = _editor_for(qapp, window, Path(sample_tree) / "main.py")
        controller = editor._signature_help
        assert controller is not None, "the Python editor has no signature help"

        type_text(qapp, editor, "\ngreet(")
        assert _wait(qapp, controller.is_visible), "parameter hints did not appear"
        assert ">name: str</u>" in controller.popup.label.text()

        QTest.keyClick(editor, Qt.Key.Key_Escape)
        pump(qapp, 50)
        assert not controller.is_visible()
        assert_alive(qapp, window)

    def test_trigger_command_inside_an_existing_call(
        self, qapp, qa_window, sample_tree
    ):
        """The Trigger Parameter Hints command opens hints for a call already typed."""
        window = qa_window
        editor = _editor_for(qapp, window, Path(sample_tree) / "helpers.py")
        type_text(qapp, editor, "\nadd(1, 2)")
        pump(qapp, 50)
        line, column = editor.getCursorPosition()
        editor.setCursorPosition(line, column - 1)
        controller = editor._signature_help
        controller.hide()

        window.set_trigger_parameter_hints()
        assert _wait(qapp, controller.is_visible), "trigger command did not show hints"
        assert ">b: int</u>" in controller.popup.label.text()
        assert_alive(qapp, window)
