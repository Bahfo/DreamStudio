"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Single home for operating-system differences (Linux, Windows 10/11, macOS) so the rest of DreamStudio
can call one cross-platform API instead of branching on ``sys.platform`` everywhere.
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys

IS_WINDOWS: bool = sys.platform == "win32"
IS_MACOS: bool = sys.platform == "darwin"
IS_LINUX: bool = sys.platform.startswith("linux")

#: Signal that forcibly ends a process: ``SIGKILL`` on POSIX. Windows has no ``SIGKILL``;
#: ``os.kill(pid, SIGTERM)`` there calls ``TerminateProcess``, which is equally forceful.
KILL_SIGNAL: int = getattr(signal, "SIGKILL", signal.SIGTERM)

#: Windows process-creation flag that stops a console window from flashing up for every
#: background tool (git, ruff, basedpyright, pip, compilers) started by the GUI. ``subprocess``
#: only defines the constant on Windows, so its documented value is used as a fallback.
CREATE_NO_WINDOW: int = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)


def hidden_console_kwargs(platform: str | None = None) -> dict:
    """Return ``subprocess`` keyword arguments that keep background tools windowless.

    Args:
        platform: ``sys.platform``-style string to evaluate (defaults to the running platform).

    Returns:
        ``{"creationflags": CREATE_NO_WINDOW}`` on Windows, otherwise an empty dict.
    """
    resolved = sys.platform if platform is None else platform
    if resolved == "win32":
        return {"creationflags": CREATE_NO_WINDOW}
    return {}


def text_output_kwargs() -> dict:
    """Return ``subprocess`` keyword arguments for decoding tool output as UTF-8.

    ``text=True`` alone decodes with the locale code page, which is cp1252 on most Windows installs
    and raises ``UnicodeDecodeError`` on UTF-8 output from tools such as Ruff or basedpyright.

    Returns:
        Keyword arguments selecting UTF-8 text mode that never raises on undecodable bytes.
    """
    return {"text": True, "encoding": "utf-8", "errors": "replace"}


def background_process_kwargs(platform: str | None = None) -> dict:
    """Return the keyword arguments for a captured, windowless background tool run.

    Args:
        platform: ``sys.platform``-style string to evaluate (defaults to the running platform).

    Returns:
        UTF-8 text decoding plus the hidden-console flag where applicable.
    """
    kwargs = text_output_kwargs()
    kwargs.update(hidden_console_kwargs(platform))
    return kwargs


def qss_path(path: str) -> str:
    """Return *path* in the form Qt style sheets accept inside ``url(...)``.

    Backslashes are escape characters in QSS, so a native Windows path such as
    ``C:\\Users\\me\\icon.png`` silently fails to load; forward slashes work on every platform.

    Args:
        path: A filesystem path.

    Returns:
        The path with forward slashes.
    """
    return str(path).replace("\\", "/")


def shared_library_filenames(stem: str, platform: str | None = None) -> list[str]:
    """Return the file names a native library named *stem* has on the platform.

    Args:
        stem: Library name without prefix or extension (e.g. ``"inspector"``).
        platform: ``sys.platform``-style string to evaluate (defaults to the running platform).

    Returns:
        Candidate file names, most likely first.
    """
    resolved = sys.platform if platform is None else platform
    if resolved == "win32":
        return [f"{stem}.dll", f"lib{stem}.dll"]
    if resolved == "darwin":
        return [f"lib{stem}.dylib", f"lib{stem}.so"]
    return [f"lib{stem}.so"]


def venv_python(venv_root: str, platform: str | None = None) -> str:
    """Return the interpreter path inside the virtual environment *venv_root*.

    Args:
        venv_root: Root directory of a virtual environment.
        platform: ``sys.platform``-style string to evaluate (defaults to the running platform).

    Returns:
        ``Scripts\\python.exe`` on Windows, ``bin/python`` elsewhere.
    """
    resolved = sys.platform if platform is None else platform
    if resolved == "win32":
        return os.path.join(venv_root, "Scripts", "python.exe")
    return os.path.join(venv_root, "bin", "python")
