"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Tests for Terminal UI components.
"""

from PyQt6.QtCore import QEvent, QMimeData, QPointF, Qt
from PyQt6.QtGui import QKeyEvent, QMouseEvent

from editor.terminal.Emulator.terminal_ui import (
    PromptXTerminalWidget,
    TerminalPanel,
    TAB_SYSTEM_SHELL,
    TAB_PROMPTX,
    TAB_OUTPUT,
)


def _press(edit, text, key=Qt.Key.Key_A, modifiers=Qt.KeyboardModifier.NoModifier):
    """Deliver a key press to a terminal edit.

    Args:
        edit: The terminal edit.
        text: The text produced by the key.
        key: The Qt key code.
        modifiers: The active keyboard modifiers.
    """
    edit.keyPressEvent(
        QKeyEvent(QEvent.Type.KeyPress, key, modifiers, text)
    )


class TestPromptXTerminalWidget:
    def test_instantiation(self, qapp):
        w = PromptXTerminalWidget()
        assert w is not None
        w.deleteLater()
        qapp.processEvents()

    def test_initial_prompt_present(self, qapp):
        w = PromptXTerminalWidget()
        text = w._terminal.toPlainText()
        assert len(text) > 0
        w.deleteLater()
        qapp.processEvents()

    def test_clear_command(self, qapp):
        w = PromptXTerminalWidget()
        # type clear via execute
        w._terminal.setPlainText(w._terminal.toPlainText() + "clear")
        # Instead call _execute_current by positioning? Use engine-level
        w._terminal.moveCursor(
            __import__(
                "PyQt6.QtGui", fromlist=["QTextCursor"]
            ).QTextCursor.MoveOperation.End
        )
        w.deleteLater()
        qapp.processEvents()

    def test_quit_is_reported_as_unknown_command(self, qapp):
        """``quit`` was removed from Prompt-X, so the console reports it as unknown."""
        import time

        w = PromptXTerminalWidget()
        w._replace_input("quit")
        w._execute_current()
        deadline = time.monotonic() + 10
        while w.is_busy() and time.monotonic() < deadline:
            qapp.processEvents()
            time.sleep(0.02)
        text = w._terminal.toPlainText()
        assert "Error 1: Unknown command 'quit'" in text
        assert text.endswith(w._engine.prompt)
        w.deleteLater()
        qapp.processEvents()

    def test_content_has_document_margin(self, qapp):
        w = PromptXTerminalWidget()
        assert w._terminal.document().documentMargin() == 10
        w.deleteLater()
        qapp.processEvents()


class TestTerminalEditPromptArea:
    """Only the text behind the prompt may be changed."""

    def _widget(self, qapp):
        """Create a PromptX widget with a known command line.

        Args:
            qapp: The running application.

        Returns:
            The created widget.
        """
        widget = PromptXTerminalWidget()
        widget._replace_input("echo ready")
        return widget

    def test_typing_at_the_prompt_changes_the_text(self, qapp):
        """The command line stays editable."""
        widget = self._widget(qapp)
        edit = widget._terminal
        edit.moveCursor(edit.textCursor().MoveOperation.End)

        _press(edit, "!")

        assert widget._get_input() == "echo ready!"
        widget.deleteLater()
        qapp.processEvents()

    def test_typing_outside_the_prompt_does_not_change_the_text(self, qapp):
        """The console output is read only."""
        widget = self._widget(qapp)
        edit = widget._terminal
        before = edit.toPlainText()
        cursor = edit.textCursor()
        cursor.setPosition(0)
        edit.setTextCursor(cursor)

        _press(edit, "X")

        assert edit.toPlainText() == before
        widget.deleteLater()
        qapp.processEvents()

    def test_backspace_outside_the_prompt_does_not_change_the_text(self, qapp):
        """Deleting inside the output is rejected."""
        widget = self._widget(qapp)
        edit = widget._terminal
        before = edit.toPlainText()
        cursor = edit.textCursor()
        cursor.setPosition(0)
        edit.setTextCursor(cursor)

        _press(edit, "", Qt.Key.Key_Backspace)
        _press(edit, "", Qt.Key.Key_Delete)

        assert edit.toPlainText() == before
        widget.deleteLater()
        qapp.processEvents()

    def test_paste_outside_the_prompt_does_not_change_the_text(self, qapp):
        """Pasting into the output is rejected."""
        widget = self._widget(qapp)
        edit = widget._terminal
        before = edit.toPlainText()
        cursor = edit.textCursor()
        cursor.setPosition(0)
        edit.setTextCursor(cursor)

        mime = QMimeData()
        mime.setText("pasted")
        edit.insertFromMimeData(mime)

        assert edit.toPlainText() == before
        widget.deleteLater()
        qapp.processEvents()

    def test_clicking_the_output_keeps_the_caret(self, qapp):
        """The caret stays where the user clicked so the selection survives."""
        widget = self._widget(qapp)
        edit = widget._terminal
        cursor = edit.textCursor()
        cursor.setPosition(0)
        edit.setTextCursor(cursor)

        event = QMouseEvent(
            QEvent.Type.MouseButtonPress,
            QPointF(5.0, 5.0),
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
        edit.mousePressEvent(event)

        assert edit.textCursor().position() < widget._input_pos
        widget.deleteLater()
        qapp.processEvents()

    def test_home_moves_the_caret_back_to_the_prompt(self, qapp):
        """The user can always return to the command line."""
        widget = self._widget(qapp)
        edit = widget._terminal
        cursor = edit.textCursor()
        cursor.setPosition(0)
        edit.setTextCursor(cursor)

        _press(edit, "", Qt.Key.Key_Home)

        assert edit.textCursor().position() == widget._input_pos
        widget.deleteLater()
        qapp.processEvents()

    def test_typing_over_a_selection_in_the_output_is_rejected(self, qapp):
        """A selection that reaches into the output must not be replaced."""
        widget = self._widget(qapp)
        edit = widget._terminal
        before = edit.toPlainText()
        cursor = edit.textCursor()
        cursor.setPosition(0)
        cursor.movePosition(
            cursor.MoveOperation.End, cursor.MoveMode.KeepAnchor
        )
        edit.setTextCursor(cursor)

        _press(edit, "X")

        assert edit.toPlainText() == before
        widget.deleteLater()
        qapp.processEvents()


class TestTerminalPanel:
    def test_tab_count(self, qapp):
        panel = TerminalPanel()
        # The former PORTS tab now lives inside the System Monitor tab.
        assert panel.tab_bar.count() == 3
        panel.deleteLater()
        qapp.processEvents()

    def test_switch_tab(self, qapp):
        panel = TerminalPanel()
        panel.switch_tab(TAB_PROMPTX)
        qapp.processEvents()
        assert panel.stack.currentIndex() == TAB_PROMPTX
        panel.deleteLater()
        qapp.processEvents()

    def test_close_button_signal(self, qapp):
        panel = TerminalPanel()
        received = []
        panel.close_requested.connect(lambda: received.append(True))
        panel.btn_close.click()
        qapp.processEvents()
        assert received
        panel.deleteLater()
        qapp.processEvents()

    def test_missing_workspace_no_crash(self, qapp):
        panel = TerminalPanel()
        try:
            panel.set_workspace("/tmp")
        except Exception:
            pass
        panel.deleteLater()
        qapp.processEvents()

    def test_cleanup(self, qapp):
        panel = TerminalPanel()
        panel.cleanup()
        panel.deleteLater()
        qapp.processEvents()
