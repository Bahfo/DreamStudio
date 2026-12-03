"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Code-editor shortcut tests: each line-editing shortcut is pressed on a real ``CodeEditor`` and the
resulting buffer is checked, including language-aware comments and read-only protection.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from PyQt6.QtTest import QTest

pytestmark = [pytest.mark.gui]


def _pump(qapp, rounds: int = 3) -> None:
    """Process pending events a few times.

    Args:
        qapp: Live QApplication.
        rounds: Number of processing rounds.
    """
    for _ in range(rounds):
        qapp.processEvents()


@pytest.fixture
def editor(qapp):
    """Return a shown, focused ``CodeEditor`` holding three Python lines.

    Args:
        qapp: Live QApplication.

    Yields:
        The editor.
    """
    from editor.Ironica.code_editor import CodeEditor

    widget = CodeEditor(None)
    widget.current_file_path = "sample.py"
    widget.setText("alpha\n    beta\ngamma")
    widget.resize(600, 300)
    widget.show()
    widget.activateWindow()
    widget.setFocus()
    _pump(qapp)
    yield widget
    widget.close()
    widget.deleteLater()
    _pump(qapp)


def _press(qapp, widget, sequence: str) -> None:
    """Send a key sequence to *widget* through Qt's shortcut machinery.

    Args:
        qapp: Live QApplication.
        widget: Target widget.
        sequence: Key sequence text.
    """
    QTest.keySequence(widget, sequence)
    _pump(qapp)


class TestEditorShortcutKeys:
    """Pressing the keys runs the bound command on the focused editor."""

    def test_ctrl_slash_toggles_python_comment(self, qapp, editor) -> None:
        """Ctrl+/ comments the cursor line with '#' and a second press restores it."""
        editor.setCursorPosition(1, 2)
        _press(qapp, editor, "Ctrl+/")
        assert editor.text(1).rstrip("\n") == "    # beta"
        _press(qapp, editor, "Ctrl+/")
        assert editor.text(1).rstrip("\n") == "    beta"

    def test_alt_down_moves_line(self, qapp, editor) -> None:
        """Alt+Down swaps the cursor line with the next one."""
        editor.setCursorPosition(0, 0)
        _press(qapp, editor, "Alt+Down")
        assert editor.text().split("\n")[:2] == ["    beta", "alpha"]

    def test_alt_up_moves_line(self, qapp, editor) -> None:
        """Alt+Up swaps the cursor line with the previous one."""
        editor.setCursorPosition(2, 0)
        _press(qapp, editor, "Alt+Up")
        assert editor.text().split("\n") == ["alpha", "gamma", "    beta"]

    def test_shift_alt_down_duplicates_line(self, qapp, editor) -> None:
        """Shift+Alt+Down copies the cursor line below itself."""
        editor.setCursorPosition(0, 1)
        _press(qapp, editor, "Shift+Alt+Down")
        assert editor.text().split("\n")[:2] == ["alpha", "alpha"]
        assert editor.getCursorPosition()[0] == 1

    def test_ctrl_shift_k_deletes_line(self, qapp, editor) -> None:
        """Ctrl+Shift+K removes the whole cursor line."""
        editor.setCursorPosition(1, 3)
        _press(qapp, editor, "Ctrl+Shift+K")
        assert editor.text() == "alpha\ngamma"

    def test_ctrl_shift_k_on_last_line(self, qapp, editor) -> None:
        """Deleting the last line also removes the preceding line break."""
        editor.setCursorPosition(2, 0)
        _press(qapp, editor, "Ctrl+Shift+K")
        assert editor.text() == "alpha\n    beta"

    def test_ctrl_enter_inserts_indented_line_below(self, qapp, editor) -> None:
        """Ctrl+Enter opens a line below with the current indentation."""
        editor.setCursorPosition(1, 2)
        _press(qapp, editor, "Ctrl+Return")
        assert editor.text().split("\n") == ["alpha", "    beta", "    ", "gamma"]
        assert editor.getCursorPosition() == (2, 4)

    def test_ctrl_shift_enter_inserts_line_above(self, qapp, editor) -> None:
        """Ctrl+Shift+Enter opens a line above the cursor line."""
        editor.setCursorPosition(0, 3)
        _press(qapp, editor, "Ctrl+Shift+Return")
        assert editor.text().split("\n")[:2] == ["", "alpha"]

    def test_ctrl_bracket_indents_and_outdents(self, qapp, editor) -> None:
        """Ctrl+] indents the cursor line and Ctrl+[ undoes it."""
        editor.setCursorPosition(0, 0)
        _press(qapp, editor, "Ctrl+]")
        assert editor.text(0).startswith(" ")
        _press(qapp, editor, "Ctrl+[")
        assert editor.text(0).rstrip("\n") == "alpha"

    def test_ctrl_l_selects_and_extends_lines(self, qapp, editor) -> None:
        """Ctrl+L selects the cursor line and a second press extends the selection."""
        editor.setCursorPosition(0, 2)
        _press(qapp, editor, "Ctrl+L")
        assert editor.getSelection() == (0, 0, 1, 0)
        _press(qapp, editor, "Ctrl+L")
        assert editor.getSelection() == (0, 0, 2, 0)

    def test_chord_adds_and_removes_comments(self, qapp, editor) -> None:
        """Ctrl+K Ctrl+C comments the selected lines and Ctrl+K Ctrl+U uncomments them."""
        editor.setSelection(0, 0, 1, 3)
        _press(qapp, editor, "Ctrl+K, Ctrl+C")
        assert editor.text().split("\n")[:2] == ["# alpha", "#     beta"]
        editor.setSelection(0, 0, 1, 3)
        _press(qapp, editor, "Ctrl+K, Ctrl+U")
        assert editor.text().split("\n")[:2] == ["alpha", "    beta"]

    def test_scintilla_keys_do_not_shadow_ide_shortcuts(self, qapp, editor) -> None:
        """QScintilla's own Ctrl+L / Ctrl+Shift+U bindings are released for the IDE."""
        from PyQt6.QtGui import QKeySequence

        claimed = {
            QKeySequence(text)[0].toCombined() for text in ("Ctrl+L", "Ctrl+Shift+U", "Ctrl+/")
        }
        for command in editor.standardCommands().commands():
            assert command.key() not in claimed, command.description()
            assert command.alternateKey() not in claimed, command.description()


class TestEditorCommandSafety:
    """Commands respect the buffer's language and protection."""

    def test_read_only_buffer_is_not_changed(self, qapp, editor) -> None:
        """Line-editing shortcuts do nothing in a read-only editor."""
        editor.setReadOnly(True)
        before = editor.text()
        editor.setCursorPosition(0, 0)
        for sequence in ("Ctrl+/", "Alt+Down", "Ctrl+Shift+K", "Shift+Alt+Down", "Ctrl+Return"):
            _press(qapp, editor, sequence)
        assert editor.text() == before

    @pytest.mark.parametrize(
        ("file_name", "expected"),
        [("main.cpp", "// alpha"), ("query.sql", "-- alpha"), ("page.html", "<!-- alpha -->")],
    )
    def test_comment_marker_follows_language(self, qapp, editor, file_name, expected) -> None:
        """Comments use the line-comment marker of the file's language."""
        from editor.utils.shortcuts.editor_commands import toggle_line_comment

        editor.current_file_path = str(Path("/tmp") / file_name)
        editor.setCursorPosition(0, 0)
        toggle_line_comment(editor)
        assert editor.text(0).rstrip("\n") == expected
        toggle_line_comment(editor)
        assert editor.text(0).rstrip("\n") == "alpha"

    def test_toggle_comments_when_any_line_is_uncommented(self, qapp, editor) -> None:
        """A mixed selection is commented, not uncommented."""
        from editor.utils.shortcuts.editor_commands import toggle_line_comment

        editor.setText("# alpha\nbeta")
        editor.setSelection(0, 0, 1, 2)
        toggle_line_comment(editor)
        assert editor.text() == "# # alpha\n# beta"

    def test_go_to_line_moves_cursor(self, qapp, editor) -> None:
        """Go to Line places the cursor on the requested 1-based line, clamped to the buffer."""
        from editor.utils.shortcuts.editor_commands import go_to_line

        go_to_line(editor, 3)
        assert editor.getCursorPosition() == (2, 0)
        go_to_line(editor, 99)
        assert editor.getCursorPosition() == (2, 0)
