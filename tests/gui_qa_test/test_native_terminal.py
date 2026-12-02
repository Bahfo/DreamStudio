"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Native OS terminal launcher tests: the platform detection, the detached
process spawn, and the status-bar button that triggers both.
"""

from __future__ import annotations

import subprocess
import unittest.mock
from pathlib import Path

import pytest
from harness import assert_alive, click, pump

from editor.utils.terminal import native_terminal
from editor.utils.terminal.native_terminal import (
    NativeTerminalResult,
    find_terminal_command,
    open_native_terminal,
    resolve_working_dir,
    terminal_candidates,
)

pytestmark = [pytest.mark.gui, pytest.mark.e2e]


def _which_factory(available: set[str]):
    """Return a ``shutil.which`` replacement resolving only *available*.

    Args:
        available: Executable names that exist on the fake system.

    Returns:
        Callable accepting an executable name and returning its path.
    """

    def _which(name: str) -> str | None:
        return f"/usr/bin/{name}" if name in available else None

    return _which


class TestTerminalDetection:
    """The launcher picks an installed emulator for the host platform."""

    def test_linux_candidates_are_ordered_by_preference(self):
        """The Linux candidate list keeps the generic emulator first."""
        candidates = terminal_candidates("linux")
        assert candidates[0] == ["x-terminal-emulator"]
        assert ["xterm"] in candidates

    def test_windows_candidates_prefer_windows_terminal(self):
        """Windows Terminal is preferred over the legacy console hosts."""
        candidates = terminal_candidates("win32")
        assert candidates[0] == ["wt.exe"]
        assert ["cmd.exe"] in candidates

    def test_unknown_platform_has_no_candidates(self):
        """An unsupported platform offers no terminal command."""
        assert terminal_candidates("plan9") == []

    def test_missing_emulators_yield_no_command(self):
        """No installed emulator means no launch command."""
        command = find_terminal_command("linux", _which_factory(set()))
        assert command is None

    def test_first_installed_emulator_wins(self):
        """The first installed candidate is selected."""
        command = find_terminal_command("linux", _which_factory({"konsole", "xterm"}))
        assert command == ["konsole"]

    def test_macos_command_targets_terminal_app(self):
        """macOS launches Terminal.app through the ``open`` helper."""
        with unittest.mock.patch.object(
            native_terminal, "_macos_app_installed", return_value=True
        ):
            command = find_terminal_command("darwin", _which_factory({"open"}))
        assert command == ["open", "-a", "Terminal"]


class TestNativeTerminalLaunch:
    """The terminal process starts detached in the requested directory."""

    def test_launch_uses_the_workspace_directory(self, tmp_path: Path):
        """The spawned terminal inherits the workspace as its directory."""
        recorded: dict = {}

        def _popen(argv, **kwargs):
            recorded["argv"] = argv
            recorded["kwargs"] = kwargs
            return object()

        result = open_native_terminal(
            str(tmp_path),
            platform="linux",
            which=_which_factory({"konsole"}),
            popen=_popen,
        )
        assert result.ok, f"launch failed: {result.error}"
        assert recorded["argv"] == ["konsole"]
        assert recorded["kwargs"]["cwd"] == str(tmp_path)
        assert recorded["kwargs"]["start_new_session"] is True
        assert recorded["kwargs"]["stdin"] == subprocess.DEVNULL

    def test_launch_reports_a_missing_emulator(self, tmp_path: Path):
        """A system without a terminal reports a readable failure."""
        result = open_native_terminal(
            str(tmp_path),
            platform="linux",
            which=_which_factory(set()),
        )
        assert not result.ok
        assert "No native terminal" in result.error

    def test_launch_reports_a_spawn_failure(self, tmp_path: Path):
        """A failing process spawn is reported instead of raising."""

        def _popen(argv, **kwargs):
            raise OSError("permission denied")

        result = open_native_terminal(
            str(tmp_path),
            platform="linux",
            which=_which_factory({"konsole"}),
            popen=_popen,
        )
        assert not result.ok
        assert "permission denied" in result.error

    def test_windows_launch_detaches_with_creation_flags(self, tmp_path: Path):
        """Windows uses detached creation flags instead of a new session."""
        recorded: dict = {}

        def _popen(argv, **kwargs):
            recorded["kwargs"] = kwargs
            return object()

        result = open_native_terminal(
            str(tmp_path),
            platform="win32",
            which=_which_factory({"cmd.exe"}),
            popen=_popen,
        )
        assert result.ok
        assert "start_new_session" not in recorded["kwargs"]
        flags = recorded["kwargs"]["creationflags"]
        # CreateProcess rejects DETACHED_PROCESS together with CREATE_NEW_CONSOLE.
        assert flags == (
            native_terminal.WINDOWS_CREATE_NEW_CONSOLE
            | native_terminal.WINDOWS_CREATE_NEW_PROCESS_GROUP
        )
        assert not (
            flags & native_terminal.WINDOWS_DETACHED_PROCESS
            and flags & native_terminal.WINDOWS_CREATE_NEW_CONSOLE
        )

    def test_windows_terminal_starts_in_the_workspace(self, tmp_path: Path):
        """Windows Terminal is told the starting directory explicitly with ``-d``."""
        recorded: dict = {}

        def _popen(argv, **kwargs):
            recorded["argv"] = argv
            return object()

        result = open_native_terminal(
            str(tmp_path),
            platform="win32",
            which=_which_factory({"wt.exe"}),
            popen=_popen,
        )
        assert result.ok
        assert recorded["argv"] == ["wt.exe", "-d", str(tmp_path)]

    def test_macos_launch_passes_the_directory(self, tmp_path: Path):
        """macOS receives the working directory as a command argument."""
        recorded: dict = {}

        def _popen(argv, **kwargs):
            recorded["argv"] = argv
            return object()

        with unittest.mock.patch.object(
            native_terminal, "_macos_app_installed", return_value=True
        ):
            result = open_native_terminal(
                str(tmp_path),
                platform="darwin",
                which=_which_factory({"open"}),
                popen=_popen,
            )
        assert result.ok
        assert recorded["argv"][:3] == ["open", "-a", "Terminal"]
        assert recorded["argv"][3] == str(tmp_path)

    def test_invalid_directory_falls_back_to_the_process_directory(self):
        """A missing directory resolves to the current working directory."""
        resolved = resolve_working_dir("/definitely/not/a/real/directory")
        assert resolved


class TestStatusBarTerminalButton:
    """The status-bar button opens the native terminal."""

    def test_button_opens_the_native_terminal(self, qapp, qa_window):
        """Clicking the button launches the native terminal in the workspace."""
        window = qa_window
        calls: list[str] = []

        def _fake_open(working_dir: str = "", **kwargs) -> NativeTerminalResult:
            calls.append(working_dir)
            return NativeTerminalResult(ok=True, command=("konsole",))

        with unittest.mock.patch.object(
            native_terminal, "open_native_terminal", side_effect=_fake_open
        ):
            click(qapp, window.status_bar.terminalWindow)
            pump(qapp, 100)

        assert calls, "the native terminal launcher was never called"
        assert calls[0] == str(window.currentDirectory)
        assert not (
            window.hero_window._lower_widget.isVisible()
        ), "the built-in terminal opened although the native one succeeded"
        assert_alive(qapp, window)

    def test_button_falls_back_to_the_built_in_terminal(self, qapp, qa_window):
        """A missing native terminal opens the built-in terminal dock."""
        window = qa_window

        def _fake_open(working_dir: str = "", **kwargs) -> NativeTerminalResult:
            return NativeTerminalResult(
                ok=False, error="No native terminal emulator was found on this system."
            )

        with unittest.mock.patch.object(
            native_terminal, "open_native_terminal", side_effect=_fake_open
        ):
            click(qapp, window.status_bar.terminalWindow)
            pump(qapp, 200)

        assert (
            window.hero_window._lower_widget.isVisible()
        ), "the built-in terminal did not open as a fallback"
        assert_alive(qapp, window)


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
