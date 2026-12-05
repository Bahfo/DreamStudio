"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Single home for operating-system differences (Linux, Windows 10/11, macOS) so the rest of DreamStudio
can call one cross-platform API instead of branching on ``sys.platform`` everywhere.
"""

from __future__ import annotations

import errno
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


#: Windows process-creation flag that gives a child its own process group.
CREATE_NEW_PROCESS_GROUP: int = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)


def process_group_kwargs(platform: str | None = None) -> dict:
    """Return ``subprocess`` keyword arguments that start a windowless child in its own process group.

    The group lets :func:`terminate_process_tree` stop the child together with everything it started
    (a ``shell=True`` command, ``pip``, ``cmake`` and their children).

    Args:
        platform: ``sys.platform``-style string to evaluate (defaults to the running platform).

    Returns:
        ``start_new_session=True`` on POSIX; the new-group and hidden-console flags on Windows.
    """
    resolved = sys.platform if platform is None else platform
    if resolved == "win32":
        return {"creationflags": CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP}
    return {"start_new_session": True}


def terminate_process_tree(process: subprocess.Popen, timeout: float = 5.0) -> None:
    """Stop *process* and every process it started, escalating to a forced kill.

    *process* must have been started with :func:`process_group_kwargs`.

    Args:
        process: The child to stop.
        timeout: Seconds to wait for a graceful exit before forcing it.
    """
    if process.poll() is not None:
        return
    if IS_WINDOWS:
        try:
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(process.pid)],
                capture_output=True,
                timeout=timeout,
                check=False,
                **hidden_console_kwargs(),
            )
        except (OSError, subprocess.SubprocessError):
            pass
    else:
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except (ProcessLookupError, PermissionError, OSError):
            pass
    try:
        process.wait(timeout=timeout)
        return
    except subprocess.TimeoutExpired:
        pass
    if not IS_WINDOWS:
        try:
            os.killpg(process.pid, KILL_SIGNAL)
        except (ProcessLookupError, PermissionError, OSError):
            pass
    try:
        process.kill()
    except OSError:
        pass
    try:
        process.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        pass


def _native_rename_no_replace(source: str, target: str) -> bool:
    """Rename via the kernel's no-replace primitive; return ``False`` when it is unavailable.

    Raises:
        OSError: When the rename itself fails (``FileExistsError`` when *target* exists).
    """
    import ctypes
    import ctypes.util

    libc_name = ctypes.util.find_library("c")
    if not libc_name:
        return False
    try:
        libc = ctypes.CDLL(libc_name, use_errno=True)
    except OSError:
        return False
    src = os.fsencode(source)
    dst = os.fsencode(target)
    if IS_LINUX and hasattr(libc, "renameat2"):
        at_fdcwd, rename_noreplace = -100, 1
        result = libc.renameat2(at_fdcwd, src, at_fdcwd, dst, rename_noreplace)
    elif IS_MACOS and hasattr(libc, "renamex_np"):
        rename_excl = 0x00000004
        result = libc.renamex_np(src, dst, rename_excl)
    else:
        return False
    if result == 0:
        return True
    code = ctypes.get_errno()
    if code in (errno.ENOSYS, errno.EINVAL, errno.ENOTSUP, errno.EOPNOTSUPP):
        return False
    raise OSError(code, os.strerror(code), target)


def rename_no_replace(source: str, target: str) -> None:
    """Rename *source* to *target*, failing instead of overwriting an existing *target*.

    Linux and macOS use their atomic no-replace rename calls; Windows ``os.rename`` already refuses to
    overwrite. Filesystems without such a call fall back to check-then-rename. A rename that only
    changes letter case of the same file on a case-insensitive filesystem is allowed.

    Args:
        source: Existing path.
        target: New path.

    Raises:
        FileExistsError: When *target* already exists as a different file.
        OSError: When the rename fails for another reason.
    """
    if os.path.lexists(target):
        try:
            same = os.path.samefile(source, target)
        except OSError:
            same = False
        if not same:
            raise FileExistsError(errno.EEXIST, "File exists", target)
        os.rename(source, target)
        return
    if IS_WINDOWS:
        os.rename(source, target)
        return
    if _native_rename_no_replace(source, target):
        return
    if os.path.lexists(target):
        raise FileExistsError(errno.EEXIST, "File exists", target)
    os.rename(source, target)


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
