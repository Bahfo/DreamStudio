"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Prompt-X path and threading tests: relative paths must resolve against the shell's own current folder
(never the IDE process's working directory), downloads must time out, and a slow command must not
freeze the GUI thread.
"""

from __future__ import annotations

import socket
import time
import zipfile
from pathlib import Path

import pytest
from PyQt6.QtCore import QEvent, Qt
from PyQt6.QtGui import QKeyEvent

from editor.promptx import engine as promptx_engine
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


class TestRelativePaths:
    """Relative arguments are resolved against ``currentDir``."""

    def test_erase_removes_the_file_in_the_shell_folder(self, shell, tmp_path: Path) -> None:
        """``erase`` deletes the shell folder's file, never the process folder's."""
        shell.onecmd("erase --file=x.txt")

        assert not (tmp_path / "shell" / "x.txt").exists()
        assert (tmp_path / "process" / "x.txt").exists()

    def test_changedir_is_relative_to_the_current_folder(self, shell, tmp_path: Path) -> None:
        """``changedir --path=sub`` enters the shell folder's sub folder."""
        (tmp_path / "shell" / "sub").mkdir()

        shell.onecmd("changedir --path=sub")

        assert shell.currentDir == str(tmp_path / "shell" / "sub")

    def test_clone_head_and_rename_use_the_shell_folder(self, shell, tmp_path: Path) -> None:
        """File commands read and write inside the shell folder."""
        shell.onecmd("clone --source=x.txt --destination=y.txt")
        head = shell.onecmd("head --file=y.txt")
        shell.onecmd("rename --source=y.txt --destination=z.txt")

        assert head == "shell"
        assert (tmp_path / "shell" / "z.txt").read_text(encoding="utf-8") == "shell\n"
        assert not (tmp_path / "process" / "y.txt").exists()

    @pytest.mark.parametrize("command", ["deletedir --path=empty", "deletedir empty"])
    def test_deletedir_accepts_flag_and_bare_path(self, shell, tmp_path: Path, command: str) -> None:
        """``deletedir`` works with ``--path=`` and a bare path, relative to the shell folder."""
        (tmp_path / "shell" / "empty").mkdir()
        (tmp_path / "process" / "empty").mkdir()

        result = shell.onecmd(command)

        assert "removed" in result
        assert not (tmp_path / "shell" / "empty").exists()
        assert (tmp_path / "process" / "empty").exists()

    def test_zip_writes_the_archive_in_the_shell_folder(self, shell, tmp_path: Path) -> None:
        """``zip`` takes and writes relative paths inside the shell folder."""
        shell.onecmd("zip --source=x.txt --destination=out.zip")

        with zipfile.ZipFile(tmp_path / "shell" / "out.zip") as archive:
            assert archive.namelist() == ["x.txt"]
        assert not (tmp_path / "process" / "out.zip").exists()


def test_download_times_out_on_a_silent_server(shell, monkeypatch) -> None:
    """A server that never answers makes ``download`` fail instead of hanging."""
    monkeypatch.setattr(promptx_engine, "DOWNLOAD_TIMEOUT_SECONDS", 1)
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    port = server.getsockname()[1]
    started = time.monotonic()
    try:
        result = shell.onecmd(f"download --url=http://127.0.0.1:{port}/file.bin")
    finally:
        server.close()

    assert result.startswith("Error 51")
    assert time.monotonic() - started < 10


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
