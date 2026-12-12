"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Prompt-X path and threading tests: the working directory must resolve against the shell's own current
folder (never the IDE process's working directory), and a slow command must not freeze the GUI thread.
"""

from __future__ import annotations

import time
from pathlib import Path

import pytest
from PyQt6.QtCore import QEvent, Qt
from PyQt6.QtGui import QKeyEvent

from editor.promptx.engine import CommandLine


@pytest.fixture
def shell(tmp_path: Path, monkeypatch) -> CommandLine:
    """Return a shell whose current folder differs from the process working directory.

    Both folders hold a ``x.txt`` so a command resolving against the wrong one is detectable.
    """
    shell_dir = tmp_path / "shell"
    process_dir = tmp_path / "process"
    for folder in (shell_dir, process_dir):
        folder.mkdir()
        (folder / "x.txt").write_text(f"{folder.name}\n", encoding="utf-8")
    monkeypatch.chdir(process_dir)
    return CommandLine(str(shell_dir))


class TestWorkingDirectory:
    """The working directory is resolved against ``currentDirectory``, never the process directory."""

    def test_set_directory_is_relative_to_the_current_folder(self, shell, tmp_path: Path) -> None:
        """``set_directory("sub")`` enters the shell folder's sub folder."""
        (tmp_path / "shell" / "sub").mkdir()

        result = shell.set_directory("sub")

        assert shell.currentDirectory == str(tmp_path / "shell" / "sub")
        assert shell.prompt == f"{tmp_path / 'shell' / 'sub'}$ "
        assert result.startswith("Changed directory to")


class TestCommandThreading:
    """Commands run on a worker thread."""

    def test_slow_command_does_not_block_the_gui_thread(self, qapp, monkeypatch) -> None:
        """Execution returns at once, input is locked while busy and the output arrives later."""
        from editor.terminal.Emulator.terminal_ui import PromptXTerminalWidget

        widget = PromptXTerminalWidget()

        def slow(_line):
            time.sleep(1.0)
            return "slow-done"

        monkeypatch.setattr(widget._engine, "onecmd", slow)
        widget._replace_input("anything")
        started = time.monotonic()
        widget._execute_current()

        assert time.monotonic() - started < 0.5
        assert widget.is_busy()
        before = widget._terminal.toPlainText()
        widget._terminal.keyPressEvent(
            QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_A, Qt.KeyboardModifier.NoModifier, "a")
        )
        assert widget._terminal.toPlainText() == before, "typing must be ignored while busy"

        deadline = time.monotonic() + 10
        while widget.is_busy() and time.monotonic() < deadline:
            qapp.processEvents()
            time.sleep(0.02)

        assert not widget.is_busy()
        assert "slow-done" in widget._terminal.toPlainText()
        assert widget._terminal.toPlainText().endswith(widget._engine.prompt)
        widget.deleteLater()
        qapp.processEvents()

    def test_failing_command_reports_the_error(self, qapp, monkeypatch) -> None:
        """An exception inside a command becomes output instead of escaping the thread."""
        from editor.terminal.Emulator.terminal_ui import PromptXTerminalWidget

        widget = PromptXTerminalWidget()

        def broken(_line):
            raise ValueError("boom")

        monkeypatch.setattr(widget._engine, "onecmd", broken)
        widget._replace_input("anything")
        widget._execute_current()
        deadline = time.monotonic() + 10
        while widget.is_busy() and time.monotonic() < deadline:
            qapp.processEvents()
            time.sleep(0.02)

        assert "Error: boom" in widget._terminal.toPlainText()
        widget.deleteLater()
        qapp.processEvents()
