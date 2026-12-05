"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Windows 10/11 compatibility tests, run on the Linux host by simulating Windows conditions
(no ``signal.SIGKILL``, ``ntpath`` path semantics, pywinpty's API, Windows file locks).
"""

from __future__ import annotations

import ntpath
import os
import signal
import subprocess
import sys
import types
from pathlib import Path

import pytest

pytestmark = [pytest.mark.unit, pytest.mark.regression]

_PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _windows_os() -> types.SimpleNamespace:
    """Return an ``os`` stand-in whose path functions follow Windows rules.

    Returns:
        A namespace exposing ``path`` (``ntpath``) and ``sep``.
    """
    return types.SimpleNamespace(path=ntpath, sep="\\")


class TestStartupWithoutPosixSignals:
    """Windows has no ``signal.SIGKILL``; importing DreamStudio must not depend on it."""

    def test_startup_chain_imports_without_sigkill(self) -> None:
        """The main window module (and everything it imports) loads when SIGKILL is missing."""
        probe = (
            "import signal, sys\n"
            "del signal.SIGKILL\n"
            f"sys.path.insert(0, {str(_PROJECT_ROOT)!r})\n"
            "from PyQt6.QtWidgets import QApplication\n"
            "app = QApplication([])\n"
            "import logging; logging.disable(logging.CRITICAL)\n"
            "import ui_build, editor.terminal.Emulator.emulator, editor.promptx.engine\n"
            "from editor.utils.platform_support import KILL_SIGNAL\n"
            "print('OK', KILL_SIGNAL == signal.SIGTERM)\n"
        )
        result = subprocess.run(
            [sys.executable, "-c", probe],
            capture_output=True,
            text=True,
            env=dict(os.environ, QT_QPA_PLATFORM="offscreen"),
            timeout=120,
            check=False,
        )
        assert "OK True" in result.stdout, result.stderr[-2000:]

    def test_kill_signal_is_sigkill_on_posix(self) -> None:
        """POSIX keeps the forceful SIGKILL."""
        from editor.utils.platform_support import KILL_SIGNAL

        assert KILL_SIGNAL == getattr(signal, "SIGKILL", signal.SIGTERM)


class TestProcessHelpers:
    """Background tools are windowless and decode UTF-8 on every platform."""

    def test_process_group_kwargs_hide_the_console_on_windows(self) -> None:
        """Process-group launches still hide the console on Windows and start a session on POSIX."""
        from editor.utils.platform_support import process_group_kwargs

        windows = process_group_kwargs("win32")
        assert windows["creationflags"] & 0x08000000
        assert windows["creationflags"] & 0x00000200
        assert process_group_kwargs("linux") == {"start_new_session": True}

    def test_hidden_console_only_on_windows(self) -> None:
        """CREATE_NO_WINDOW is passed on Windows and nothing elsewhere."""
        from editor.utils.platform_support import hidden_console_kwargs

        assert hidden_console_kwargs("win32") == {"creationflags": 0x08000000}
        assert hidden_console_kwargs("linux") == {}

    def test_background_kwargs_decode_utf8_without_raising(self) -> None:
        """Tool output is decoded as UTF-8 with replacement instead of the ANSI code page."""
        from editor.utils.platform_support import background_process_kwargs

        kwargs = background_process_kwargs("win32")
        assert kwargs["encoding"] == "utf-8"
        assert kwargs["errors"] == "replace"
        assert kwargs["text"] is True
        assert kwargs["creationflags"] == 0x08000000

    def test_utf8_tool_output_round_trips(self, tmp_path: Path) -> None:
        """Non-ASCII output of a child process survives the shared decoding settings."""
        from editor.utils.platform_support import background_process_kwargs

        result = subprocess.run(
            [sys.executable, "-c", "import sys; sys.stdout.buffer.write('caf\u00e9 \u2713'.encode())"],
            capture_output=True,
            timeout=30,
            check=False,
            **background_process_kwargs(),
        )
        assert result.stdout == "caf\u00e9 \u2713"


class TestSourceGuards:
    """Static guards so Windows-incompatible patterns are not reintroduced."""

    @staticmethod
    def _python_files() -> list[Path]:
        """Return the product Python files (no tests, venv or tooling).

        Returns:
            Product source files.
        """
        roots = [_PROJECT_ROOT / "editor", _PROJECT_ROOT / "config"]
        files = [path for root in roots for path in root.rglob("*.py")]
        return files + [_PROJECT_ROOT / "ui_build.py", _PROJECT_ROOT / "startup.py"]

    def test_text_files_are_opened_with_explicit_encoding(self) -> None:
        """Every text-mode ``open()`` names its encoding (Windows defaults to cp1252)."""
        import ast

        offenders = []
        for path in self._python_files():
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)):
                    continue
                if node.func.id != "open":
                    continue
                mode = "r"
                if len(node.args) > 1 and isinstance(node.args[1], ast.Constant):
                    mode = str(node.args[1].value)
                for keyword in node.keywords:
                    if keyword.arg == "mode" and isinstance(keyword.value, ast.Constant):
                        mode = str(keyword.value.value)
                if "b" in mode or any(k.arg == "encoding" for k in node.keywords):
                    continue
                offenders.append(f"{path.relative_to(_PROJECT_ROOT)}:{node.lineno}")
        assert offenders == []

    def test_background_subprocesses_do_not_flash_consoles(self) -> None:
        """Every subprocess launch either hides its console on Windows or is POSIX-only."""
        import ast

        allowed_posix_only = {
            "editor/terminal/Emulator/emulator.py",  # UnixPty; Windows uses pywinpty
            "editor/utils/explorer/api.py",  # xdg-open/open branch; Windows uses os.startfile
            "editor/utils/terminal/native_terminal.py",  # opens a visible terminal on purpose
        }
        offenders = []
        for path in self._python_files():
            relative = str(path.relative_to(_PROJECT_ROOT))
            if relative in allowed_posix_only:
                continue
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
                    continue
                if node.func.attr not in ("run", "Popen", "check_output", "call", "check_call"):
                    continue
                target = node.func.value
                if not (isinstance(target, ast.Name) and target.id == "subprocess"):
                    continue
                spread = [
                    k.value.func.id
                    for k in node.keywords
                    if k.arg is None and isinstance(k.value, ast.Call) and isinstance(k.value.func, ast.Name)
                ]
                has_flags = any(k.arg == "creationflags" for k in node.keywords)
                hiding = {"hidden_console_kwargs", "background_process_kwargs", "process_group_kwargs"}
                if has_flags or hiding & set(spread):
                    continue
                offenders.append(f"{relative}:{node.lineno}")
        assert offenders == []


class TestQssPaths:
    """Paths embedded in Qt style sheets must use forward slashes."""

    def test_qss_path_converts_backslashes(self) -> None:
        """A Windows path becomes a QSS-safe url path."""
        from editor.utils.platform_support import qss_path

        assert qss_path("C:\\Users\\me\\assets\\menus\\x.png") == "C:/Users/me/assets/menus/x.png"
        assert qss_path("/home/me/assets/x.png") == "/home/me/assets/x.png"

    def test_theme_urls_are_absolute_forward_slash_paths(self, monkeypatch) -> None:
        """Theme ``url(assets/...)`` rewriting never emits backslashes, even with a Windows root."""
        import config.resources as resources

        monkeypatch.setattr(resources, "_FROZEN_ASSETS_ROOT", None)
        monkeypatch.setattr(resources.os.path, "join", ntpath.join)
        qss = "QCheckBox::indicator { image: url(assets/menus/check.png); }"

        rewritten = resources._rewrite_qss_urls(qss, base_dir="C:\\DreamStudio")

        assert "url(C:/DreamStudio/assets/menus/check.png)" in rewritten
        assert "\\" not in rewritten

    def test_tab_close_icon_style_has_no_backslashes(self, qapp, tab_editor_parent) -> None:
        """The tab bar's close-button stylesheet uses a forward-slash path."""
        from editor.Ironica.tab_editor import DreamTabbedEditor

        tabs = DreamTabbedEditor(tab_editor_parent)
        tabs._apply_tab_style("#FFFFFF")

        assert "\\" not in tabs.styleSheet()


class TestTerminalOnWindows:
    """Terminal integration with pywinpty / ConPTY and Windows shells."""

    @pytest.fixture
    def fake_winpty(self, monkeypatch):
        """Install a fake ``winpty`` module that records how it is called."""
        calls: dict = {}

        class _FakeProcess:
            pid = 4242

            @classmethod
            def spawn(cls, argv, cwd=None, env=None, dimensions=(24, 80)):
                calls.update(argv=argv, cwd=cwd, env=env, dimensions=dimensions)
                return cls()

            def read(self, size=65536):
                return "C:\\> dir \u2713"

            def write(self, text):
                calls["written"] = text

        module = types.ModuleType("winpty")
        module.PtyProcess = _FakeProcess
        monkeypatch.setitem(sys.modules, "winpty", module)
        return calls

    def test_spawn_uses_pywinpty_api(self, fake_winpty) -> None:
        """pywinpty is imported as ``winpty`` and receives ``dimensions=(rows, cols)``."""
        from editor.terminal.Emulator.emulator import WinPty

        pty = WinPty()
        pid = pty.spawn(["cmd.exe"], "C:\\work", {"A": "1"}, rows=30, cols=100)

        assert pid == 4242
        assert fake_winpty["argv"] == ["cmd.exe"]
        assert fake_winpty["dimensions"] == (30, 100)

    def test_read_returns_bytes_for_the_reader_thread(self, fake_winpty) -> None:
        """pywinpty's decoded text is re-encoded so the incremental decoder gets bytes."""
        from editor.terminal.Emulator.emulator import WinPty

        pty = WinPty()
        pty.spawn(["cmd.exe"], None, {})

        data = pty.read()
        assert isinstance(data, bytes)
        assert data.decode("utf-8") == "C:\\> dir \u2713"

    def test_missing_pywinpty_reports_how_to_install(self, monkeypatch) -> None:
        """Without pywinpty the terminal fails with an actionable message, not an import crash."""
        from editor.terminal.Emulator import emulator

        monkeypatch.setitem(sys.modules, "winpty", None)
        monkeypatch.setitem(sys.modules, "pywinpty", None)
        with pytest.raises(RuntimeError, match="pip install pywinpty"):
            emulator.WinPty().spawn(["cmd.exe"], None, {})

    def test_windows_default_shell_uses_comspec(self, monkeypatch) -> None:
        """On Windows the default shell is %COMSPEC% (cmd.exe), run without POSIX flags."""
        from editor.terminal.Emulator import emulator

        monkeypatch.setattr(emulator.sys, "platform", "win32")
        monkeypatch.setenv("COMSPEC", sys.executable)

        shell = emulator._default_shell()
        assert shell == sys.executable
        assert emulator._default_shell_args("C:\\Windows\\System32\\cmd.exe") == [
            "C:\\Windows\\System32\\cmd.exe"
        ]
        assert emulator._default_shell_args("powershell.exe") == ["powershell.exe"]

    def test_requested_shell_is_started(self, qapp, monkeypatch) -> None:
        """A shell chosen in the terminal menu (e.g. PowerShell) is the one that is spawned."""
        from editor.terminal.Emulator import emulator

        spawned: dict = {}

        def _spawn(self, argv, cwd, env, rows=24, cols=80):
            spawned["argv"] = argv
            raise OSError("stop before a real process starts")

        monkeypatch.setattr(emulator.UnixPty, "spawn", _spawn)
        shell = emulator.ShellEmulator()
        with pytest.raises(RuntimeError):
            shell.start(cwd=str(_PROJECT_ROOT), shell="/bin/sh")

        assert spawned["argv"][0] == "/bin/sh"
        assert shell.shell == "/bin/sh"

    @pytest.mark.parametrize(
        ("shell", "expected"),
        [
            ("C:\\Windows\\System32\\cmd.exe", '"C:\\Program Files\\Py\\python.exe" app.py "a b"'),
            ("powershell.exe", "& 'C:\\Program Files\\Py\\python.exe' 'app.py' 'a b'"),
            ("pwsh", "& 'C:\\Program Files\\Py\\python.exe' 'app.py' 'a b'"),
        ],
    )
    def test_run_command_line_quoting_per_windows_shell(self, shell: str, expected: str) -> None:
        """cmd.exe gets CRT quoting; PowerShell gets the call operator and literal single quotes."""
        from editor.terminal.Emulator.terminal_workspace import format_command_line

        argv = ["C:\\Program Files\\Py\\python.exe", "app.py", "a b"]
        assert format_command_line(argv, shell=shell, platform="win32") == expected

    @pytest.mark.parametrize("name", ["x&calc.py", "a|b.py", "a>b.py", "a^b.py", "(x).py"])
    def test_cmd_metacharacters_are_always_quoted(self, name: str) -> None:
        """A file name with cmd.exe operators is wrapped in quotes, so the operators stay literal."""
        from editor.terminal.Emulator.terminal_workspace import format_command_line

        line = format_command_line(["py.exe", name], shell="cmd.exe", platform="win32")

        assert line == f'py.exe "{name}"'

    @pytest.mark.parametrize("name", ["100%PATH%.py", "a!b!.py", 'a"&calc".py', "a\nb.py"])
    def test_cmd_refuses_arguments_it_would_expand(self, name: str) -> None:
        """Characters cmd.exe interprets even inside quotes are refused instead of mis-quoted."""
        from editor.terminal.Emulator.terminal_workspace import format_command_line

        with pytest.raises(ValueError):
            format_command_line(["py.exe", name.replace("\\n", "\n")], shell="cmd.exe", platform="win32")

    def test_cmd_trailing_backslash_does_not_escape_the_quote(self) -> None:
        """A quoted argument ending in a backslash doubles it so the closing quote survives."""
        from editor.terminal.Emulator.terminal_workspace import format_command_line

        line = format_command_line(["py.exe", "C:\\dir name\\"], shell="cmd.exe", platform="win32")

        assert line == 'py.exe "C:\\dir name\\\\"'

    def test_powershell_arguments_are_literal(self) -> None:
        """``$()``, ``;`` and backticks are inert inside PowerShell single quotes."""
        from editor.terminal.Emulator.terminal_workspace import format_command_line

        line = format_command_line(["py.exe", "x;$(calc)`.py", "it's"], shell="pwsh", platform="win32")

        assert line == "& 'py.exe' 'x;$(calc)`.py' 'it''s'"

    def test_run_command_line_on_linux_is_unchanged(self) -> None:
        """Linux keeps POSIX quoting."""
        from editor.terminal.Emulator.terminal_workspace import format_command_line

        assert format_command_line(["python3", "a b.py"], shell="/bin/bash", platform="linux") == (
            "python3 'a b.py'"
        )

    def test_enter_key_per_platform(self) -> None:
        """ConPTY submits with carriage return; POSIX PTYs keep the line feed."""
        from editor.terminal.Emulator.terminal_workspace import submit_key

        assert submit_key("win32") == "\r"
        assert submit_key("linux") == "\n"


class TestNativeLibraries:
    """The native inspector is looked up under each platform's library name."""

    def test_library_names_per_platform(self) -> None:
        """Windows DLL, macOS dylib and Linux so names are produced."""
        from editor.utils.platform_support import shared_library_filenames

        assert shared_library_filenames("inspector", "win32")[0] == "inspector.dll"
        assert shared_library_filenames("inspector", "darwin")[0] == "libinspector.dylib"
        assert shared_library_filenames("inspector", "linux") == ["libinspector.so"]

    def test_visual_studio_output_folder_is_searched(self) -> None:
        """Multi-config generators' Release folder is part of the search path."""
        from editor.Ironica.inspector import binding

        folders = [str(path) for path in binding._library_dirs()]
        assert any(folder.endswith(os.path.join("native", "build", "lib", "Release")) for folder in folders)

    def test_inspector_cmake_supports_msvc(self) -> None:
        """The inspector build exports symbols and places the DLL where the IDE looks for it."""
        for cmake in ("hex-editor/CMakeLists.txt", "lib/CMakeLists.txt"):
            text = (_PROJECT_ROOT / cmake).read_text(encoding="utf-8")
            assert "WINDOWS_EXPORT_ALL_SYMBOLS ON" in text
            assert "RUNTIME_OUTPUT_DIRECTORY" in text
            assert "if(MSVC)" in text


class TestWindowsPathKeys:
    """Paths from Qt (C:/...), os.walk (C:\\...) and git must address the same file on Windows."""

    def test_diagnostics_found_across_separator_styles(self, qapp, monkeypatch) -> None:
        """Disk results stored with backslashes are found for an editor path with slashes."""
        from editor.analysis import diagnostic_store
        from editor.analysis.types import Problem, ProblemSeverity

        monkeypatch.setattr(diagnostic_store, "os", _windows_os())
        store = diagnostic_store.DiagnosticStore()
        problem = Problem(
            file_path="C:\\ws\\a.py",
            line=1,
            column=1,
            message="boom",
            severity=ProblemSeverity.ERROR,
            source="test",
        )

        store.set_disk_results([("C:\\ws\\a.py", [problem])])

        assert store.problems_for("C:/ws/a.py") == [problem]
        store.mark_dirty("C:/ws/a.py")
        assert store.is_dirty("C:\\ws\\a.py")

    def test_vcs_colors_match_regardless_of_case_and_separator(self, monkeypatch) -> None:
        """A git status reported for C:/Repo is found for Qt's path with a different case."""
        from editor.utils.explorer import proxy, vcs_colors

        monkeypatch.setattr(vcs_colors, "os", _windows_os())
        monkeypatch.setattr(proxy, "os", _windows_os())

        index = vcs_colors.build_status_index("C:/Repo", {"src/a.py": "M"})
        fake = types.SimpleNamespace(
            _vcs_index=index,
            _vcs_colors={vcs_colors.MODIFIED_KIND: "modified", vcs_colors.ADDED_KIND: "added"},
        )

        assert proxy.ExplorerFilterProxy.vcs_color_for_path(fake, "c:/repo/src/a.py") == "modified"
        assert proxy.ExplorerFilterProxy.vcs_color_for_path(fake, "C:\\Repo\\src") == "modified"


class TestSavingUnderWindowsFileLocks:
    """A file held open by another process (antivirus, indexer) still saves."""

    def test_locked_rename_falls_back_to_in_place_write(self, tmp_path: Path, monkeypatch) -> None:
        """``PermissionError`` from the atomic rename falls back to writing the file in place."""
        from editor.Ironica import document_io

        target = tmp_path / "locked.py"
        target.write_bytes(b"old\r\n")

        def _locked(*_args, **_kwargs):
            raise PermissionError("The process cannot access the file")

        monkeypatch.setattr(document_io.os, "replace", _locked)
        document_io.atomic_write_bytes(str(target), b"new\r\n")

        assert target.read_bytes() == b"new\r\n"
        assert sorted(p.name for p in tmp_path.iterdir()) == ["locked.py"]


class TestDesktopIntegration:
    """Window manager and shell integration choices per platform."""

    def test_system_move_on_windows_and_wayland_only(self, monkeypatch) -> None:
        """Windows gets native Aero Snap drags; X11 keeps the original manual drag."""
        from editor.base import window_frame

        monkeypatch.setattr(window_frame, "is_wayland", lambda: False)
        assert window_frame.prefers_system_move("win32") is True
        assert window_frame.prefers_system_move("linux") is False

        monkeypatch.setattr(window_frame, "is_wayland", lambda: True)
        assert window_frame.prefers_system_move("linux") is True

    def test_windows_app_id_is_registered(self, monkeypatch) -> None:
        """On Windows the taskbar identity is set; elsewhere nothing is called."""
        import ctypes

        import startup

        calls: list[str] = []
        shell32 = types.SimpleNamespace(SetCurrentProcessExplicitAppUserModelID=calls.append)
        monkeypatch.setattr(ctypes, "windll", types.SimpleNamespace(shell32=shell32), raising=False)

        monkeypatch.setattr(startup.sys, "platform", "linux")
        startup._register_windows_app_id()
        assert calls == []

        monkeypatch.setattr(startup.sys, "platform", "win32")
        startup._register_windows_app_id()
        assert calls == ["GizmoMicrosystems.DreamStudio.IDE"]

    def test_windows_launcher_exists_with_crlf(self) -> None:
        """``run.bat`` mirrors ``run.sh`` and uses CRLF line endings as cmd.exe expects."""
        launcher = (_PROJECT_ROOT / "run.bat").read_bytes()

        assert b"\r\n" in launcher
        assert b"\n" not in launcher.replace(b"\r\n", b"")
        assert b"Scripts\\python.exe" in launcher
        assert b"startup.py" in launcher

    def test_pywinpty_is_required_only_on_windows(self) -> None:
        """The Windows terminal backend is a platform-conditional requirement."""
        from packaging.requirements import Requirement

        lines = (_PROJECT_ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines()
        entry = next(line for line in lines if line.lower().startswith("pywinpty"))
        requirement = Requirement(entry)

        assert requirement.marker.evaluate({"sys_platform": "win32"}) is True
        assert requirement.marker.evaluate({"sys_platform": "linux"}) is False
