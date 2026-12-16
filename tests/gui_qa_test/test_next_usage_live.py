"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Live "Go to Next Usage": the Code menu command selects the next whole-word occurrence of the
identifier under the cursor in the real window, wraps around, and reports when there is none.
"""

from pathlib import Path

import pytest

from harness import assert_alive, code_editor, pump

pytestmark = [pytest.mark.gui, pytest.mark.e2e]

_SOURCE = "total = 0\ntotals = [total]\nprint(total)\n"


def _editor_with(qapp, window, path: Path, text: str):
    """Open *path*, replace its buffer with *text*, and return the focused CodeEditor.

    Args:
        qapp: Live QApplication instance.
        window: The DreamStudio main window.
        path: File to open.
        text: Buffer contents to use.

    Returns:
        The CodeEditor.
    """
    window.hero_window._text_editor_center.tabs.open_file_by_path(str(path))
    pump(qapp, 300)
    editor = code_editor(window.hero_window._text_editor_center.current_editor())
    editor.setText(text)
    editor.setFocus()
    pump(qapp, 50)
    return editor


class TestNextUsageLive:
    """Go to Next Usage in the live IDE."""

    def test_command_cycles_through_usages(self, qapp, qa_window, sample_tree):
        """The command visits each ``total`` (never ``totals``) and wraps to the first."""
        window = qa_window
        editor = _editor_with(qapp, window, Path(sample_tree) / "main.py", _SOURCE)
        editor.setCursorPosition(0, 1)

        visited = []
        for _ in range(3):
            window.set_goto_next_usage()
            pump(qapp, 20)
            visited.append(editor.getSelection())

        assert visited == [(1, 10, 1, 15), (2, 6, 2, 11), (0, 0, 0, 5)]
        assert_alive(qapp, window)

    def test_lone_identifier_is_reported(self, qapp, qa_window, sample_tree):
        """With no other usage the cursor stays and an info notification explains why."""
        from editor.utils.notifications.notification_manager import (
            get_notification_manager,
        )

        window = qa_window
        editor = _editor_with(qapp, window, Path(sample_tree) / "main.py", "single = 1\n")
        editor.setCursorPosition(0, 2)
        manager = get_notification_manager()
        earlier = list(manager.get_all_notifications())  # NOTE: held so no id is reused
        seen = {id(note) for note in earlier}

        window.set_goto_next_usage()
        pump(qapp, 50)

        assert editor.getCursorPosition() == (0, 2)
        assert not editor.hasSelectedText()
        new = [n for n in manager.get_all_notifications() if id(n) not in seen]
        assert any(note.title == "Go to Next Usage" for note in new)
        assert_alive(qapp, window)
