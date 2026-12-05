"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.
Single spill/resolve implementation for analysis wire protocol.
"""

import itertools
import logging
import os
import stat
import threading

logger = logging.getLogger(__name__)

_SPILL_THRESHOLD_BYTES = 1_000_000
_spill_counter = itertools.count()
_spill_lock = threading.Lock()

SPILL_DIR_NAME = "dreamstudio_analysis"

_private_dir_lock = threading.Lock()
_private_dir: str | None = None


def _owner_suffix() -> str:
    """Return a per-user suffix for the spill folder name."""
    getuid = getattr(os, "getuid", None)
    if getuid is not None:
        return str(getuid())
    import getpass

    try:
        name = getpass.getuser()
    except Exception:
        name = "user"
    return "".join(ch for ch in name if ch.isalnum() or ch in "-_") or "user"


def _is_private_directory(path: str) -> bool:
    """Return ``True`` when *path* is a real directory only the current user can use.

    On POSIX the folder must not be a symlink, must belong to the current user and must not be
    accessible to the group or to others. Windows temp folders are already per user.
    """
    try:
        info = os.lstat(path)
    except OSError:
        return False
    if not stat.S_ISDIR(info.st_mode):
        return False
    getuid = getattr(os, "getuid", None)
    if getuid is None:
        return True
    return info.st_uid == getuid() and stat.S_IMODE(info.st_mode) & 0o077 == 0


def spill_dir() -> str:
    """Return this user's private folder for spilled sources, creating it on first use.

    The folder lives in the system temp directory, but a folder another user created there (or one with
    loose permissions or a symlink in its place) is never used; a fresh unique folder is made instead.

    Returns:
        Absolute path of a directory only the current user can access.
    """
    global _private_dir
    with _private_dir_lock:
        if _private_dir is not None and _is_private_directory(_private_dir):
            return _private_dir
        import tempfile

        candidate = os.path.join(tempfile.gettempdir(), f"{SPILL_DIR_NAME}-{_owner_suffix()}")
        try:
            os.mkdir(candidate, 0o700)
        except FileExistsError:
            pass
        except OSError as exc:
            logger.debug("Spill folder %s unavailable: %s", candidate, exc)
        if not _is_private_directory(candidate):
            logger.warning("Refusing shared spill folder %s; using a private one", candidate)
            candidate = tempfile.mkdtemp(prefix=f"{SPILL_DIR_NAME}-")
        _private_dir = candidate
        return candidate


def _open_new_file(path: str):
    """Create *path* exclusively (never following a symlink) and return a UTF-8 text handle."""
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    fd = os.open(path, flags, 0o600)
    return os.fdopen(fd, "w", encoding="utf-8")


def spill_large_strings(payload):
    """Replace oversized top-level strings with file refs."""
    packed = []
    spilled: list = []
    for item in payload:
        if isinstance(item, str) and len(item) >= _SPILL_THRESHOLD_BYTES // 3:
            with _spill_lock:
                number = next(_spill_counter)
            path = os.path.join(spill_dir(), f"src-{os.getpid()}-{number}.txt")
            try:
                with _open_new_file(path) as handle:
                    handle.write(item)
            except OSError as exc:
                logger.debug("Source spill failed, sending inline: %s", exc)
                packed.append(item)
                continue
            spilled.append(path)
            packed.append({"__spilled_source__": path})
        else:
            packed.append(item)
    return type(payload)(packed), spilled


def resolve_spills(payload):
    """Restore spilled file refs to source strings."""
    resolved = []
    for item in payload:
        if isinstance(item, dict) and "__spilled_source__" in item:
            try:
                with open(item["__spilled_source__"], "r", encoding="utf-8") as handle:
                    resolved.append(handle.read())
            except OSError as exc:
                logger.warning("Missing spilled source: %s", exc)
                resolved.append("")
        else:
            resolved.append(item)
    return type(payload)(resolved)


def discard_spills(spilled) -> None:
    """Remove temporary spill files."""
    for path in spilled or []:
        try:
            os.unlink(path)
        except OSError:
            pass
