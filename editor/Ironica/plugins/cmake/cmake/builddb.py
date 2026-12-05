"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.
CMake build-directory discovery and compile-database access.
"""

from __future__ import annotations

import json
import logging
import os
import shlex
import shutil
import subprocess
import threading
import time
from pathlib import Path

from editor.utils.platform_support import hidden_console_kwargs

logger = logging.getLogger("DreamStudio.CMake.BuildDB")

_SKIP_DIRECTORIES = frozenset(
    {
        ".git",
        ".hg",
        ".svn",
        ".venv",
        "venv",
        "env",
        ".env",
        ".idea",
        ".vscode",
        ".vs",
        "node_modules",
        "__pycache__",
        ".pytest_cache",
        ".tox",
        ".ds",
    }
)
_MAX_SEARCH_DEPTH = 4
_MAX_SEARCH_DIRECTORIES = 3000
_MAX_RECONFIGURE_SECONDS = 90
_RECONFIGURE_COOLDOWN = 120.0
_CACHE_SECONDS = 5.0

_build_cache: dict = {}
_entries_cache: dict = {}
_reconfigure_state: dict = {}

#: File name of the per-user list of CMake projects the user allowed to be reconfigured automatically.
_TRUST_FILE_NAME = "cmake_trusted_roots.json"

_trust_lock = threading.Lock()
_untrusted_notified: set = set()


def _trust_file() -> Path:
    """Return the per-user trust list (``$DREAMSTUDIO_HOME`` or ``~/.dreamstudio``, ``settings/``)."""
    home = os.environ.get("DREAMSTUDIO_HOME")
    base = Path(home).expanduser() if home else Path.home() / ".dreamstudio"
    return base / "settings" / _TRUST_FILE_NAME


def _root_key(cmake_root: str) -> str:
    """Return the normalised key a CMake project directory is trusted under."""
    return os.path.normcase(os.path.realpath(cmake_root))


def _load_trusted_roots() -> set:
    """Return the set of trusted CMake project directories (empty when none or unreadable)."""
    try:
        with open(_trust_file(), encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return set()
    roots = data.get("roots") if isinstance(data, dict) else None
    return {str(item) for item in roots} if isinstance(roots, list) else set()


def is_reconfigure_trusted(cmake_root: str) -> bool:
    """Return ``True`` when the user allowed *cmake_root* to be reconfigured automatically.

    Configuring a CMake project runs its scripts (``execute_process`` and friends), so the background
    indexer only does it for projects the user approved.

    Args:
        cmake_root: Directory containing the top-level ``CMakeLists.txt``.

    Returns:
        Whether automatic reconfiguration is allowed.
    """
    with _trust_lock:
        return _root_key(cmake_root) in _load_trusted_roots()


def trust_reconfigure(cmake_root: str) -> None:
    """Allow automatic reconfiguration of *cmake_root* from now on (persisted per user).

    Args:
        cmake_root: Directory containing the top-level ``CMakeLists.txt``.
    """
    from editor.utils.io import save_json

    with _trust_lock:
        roots = _load_trusted_roots()
        roots.add(_root_key(cmake_root))
        save_json(str(_trust_file()), {"roots": sorted(roots)}, indent=2)
        _untrusted_notified.discard(_root_key(cmake_root))


def _notify_untrusted(cmake_root: str) -> None:
    """Tell the user once per session that *cmake_root* needs an explicit reconfigure."""
    key = _root_key(cmake_root)
    with _trust_lock:
        if key in _untrusted_notified:
            return
        _untrusted_notified.add(key)
    logger.info("CMake reconfigure of %s skipped: project not trusted", cmake_root)
    try:
        from editor.utils.notifications.notification_manager import get_notification_manager

        get_notification_manager().add_info(
            "CMake Configuration Out of Date",
            f"IntelliSense data for {cmake_root} is older than its CMake files. Use "
            "Code > Reconfigure CMake Project to refresh it; this runs the project's CMake scripts.",
            "C++",
        )
    except Exception as exc:
        logger.debug("CMake trust notification failed: %s", exc)


def _skip_directory(name: str) -> bool:
    """Return ``True`` when *name* should not be searched."""
    lowered = name.lower()
    return lowered in _SKIP_DIRECTORIES or (
        name.startswith(".") and lowered not in (".build",)
    )


def _cmake_cache_home(cache_path: str) -> str:
    """Read ``CMAKE_HOME_DIRECTORY`` from a ``CMakeCache.txt`` file."""
    try:
        with open(cache_path, encoding="utf-8", errors="replace") as handle:
            for _ in range(400):
                line = handle.readline()
                if not line:
                    break
                if line.startswith("CMAKE_HOME_DIRECTORY:INTERNAL="):
                    value = line.split("=", 1)[1].strip()
                    return os.path.normcase(os.path.abspath(value))
    except OSError:
        return ""
    return ""


def find_build_directory(cmake_root: str) -> str | None:
    """Locate a configured CMake build directory for *cmake_root*.

    Args:
        cmake_root: Directory containing the top-level ``CMakeLists.txt``.

    Returns:
        The best matching build directory, or ``None``.
    """
    try:
        root = os.path.normcase(os.path.abspath(cmake_root))
    except Exception:
        return None
    cached = _build_cache.get(root)
    now = time.monotonic()
    if cached is not None and now - cached[0] < _CACHE_SECONDS:
        return cached[1]

    best: str | None = None
    best_score: tuple[int, int] | None = None
    visited = 0
    base_depth = root.rstrip(os.sep).count(os.sep)
    for current, directories, files in os.walk(cmake_root, followlinks=False):
        visited += 1
        if visited > _MAX_SEARCH_DIRECTORIES:
            break
        depth = current.rstrip(os.sep).count(os.sep) - base_depth
        directories[:] = [name for name in directories if not _skip_directory(name)]
        if depth >= _MAX_SEARCH_DEPTH:
            directories[:] = []
        if "CMakeCache.txt" not in files:
            continue
        cache_path = os.path.join(current, "CMakeCache.txt")
        home = _cmake_cache_home(cache_path)
        if home != root:
            continue
        score = (depth, len(current))
        if best_score is None or score < best_score:
            best = current
            best_score = score
    _build_cache[root] = (now, best)
    return best


def _newest_cmake_mtime(cmake_root: str) -> float:
    """Return the newest ``CMakeLists.txt`` mtime under *cmake_root*."""
    newest = 0.0
    visited = 0
    base_depth = cmake_root.rstrip(os.sep).count(os.sep)
    for current, directories, files in os.walk(cmake_root, followlinks=False):
        visited += 1
        if visited > _MAX_SEARCH_DIRECTORIES:
            break
        if current.rstrip(os.sep).count(os.sep) - base_depth > _MAX_SEARCH_DEPTH:
            directories[:] = []
            continue
        directories[:] = [name for name in directories if not _skip_directory(name)]
        if "CMakeLists.txt" in files:
            try:
                newest = max(
                    newest,
                    os.path.getmtime(os.path.join(current, "CMakeLists.txt")),
                )
            except OSError:
                continue
    return newest


def ensure_compile_commands(
    cmake_root: str, build_dir: str, allow_reconfigure: bool | None = None
) -> str | None:
    """Ensure ``build_dir`` has a fresh ``compile_commands.json``.

    Reconfigures the existing build tree with ``CMAKE_EXPORT_COMPILE_COMMANDS``
    when the database is missing or older than the project's CMake scripts.
    Reconfiguring runs the project's CMake code, so it only happens when the
    caller allows it explicitly or the user trusted the project; otherwise the
    user is told once and the existing database (if any) is used.

    Args:
        cmake_root: Directory containing the top-level ``CMakeLists.txt``.
        build_dir: Configured CMake build directory.
        allow_reconfigure: ``True`` for an explicit user request (also skips the
            retry cool-down), ``False`` to never reconfigure, ``None`` to follow
            the user's trust list.

    Returns:
        Path to ``compile_commands.json``, or ``None`` when unavailable.
    """
    database = os.path.join(build_dir, "compile_commands.json")
    fresh = False
    if os.path.isfile(database):
        try:
            fresh = os.path.getmtime(database) >= _newest_cmake_mtime(cmake_root)
        except OSError:
            fresh = False
    explicit = allow_reconfigure is True
    if fresh and not explicit:
        return database

    if allow_reconfigure is None:
        if not is_reconfigure_trusted(cmake_root):
            _notify_untrusted(cmake_root)
            return database if os.path.isfile(database) else None
    elif not allow_reconfigure:
        return database if os.path.isfile(database) else None

    now = time.monotonic()
    last_attempt = _reconfigure_state.get(build_dir, 0.0)
    if not explicit and now - last_attempt < _RECONFIGURE_COOLDOWN:
        return database if os.path.isfile(database) else None
    _reconfigure_state[build_dir] = now

    cmake = shutil.which("cmake")
    if not cmake:
        return database if os.path.isfile(database) else None
    try:
        result = subprocess.run(
            [
                cmake,
                "-S",
                cmake_root,
                "-B",
                build_dir,
                "-DCMAKE_EXPORT_COMPILE_COMMANDS=ON",
            ],
            capture_output=True,
            timeout=_MAX_RECONFIGURE_SECONDS,
            **hidden_console_kwargs(),
        )
    except Exception as exc:
        logger.debug("cmake reconfigure failed for %s: %s", build_dir, exc)
        return database if os.path.isfile(database) else None
    if result.returncode != 0:
        logger.debug(
            "cmake reconfigure exited with %d for %s",
            result.returncode,
            build_dir,
        )
        return database if os.path.isfile(database) else None
    return database if os.path.isfile(database) else None


def _load_entries(database: str) -> dict:
    """Load *database* into ``{normalised_source: arguments}`` with caching."""
    try:
        mtime = os.stat(database).st_mtime_ns
    except OSError:
        return {}
    cached = _entries_cache.get(database)
    if cached is not None and cached[0] == mtime:
        return cached[1]
    entries: dict = {}
    try:
        with open(database, encoding="utf-8") as handle:
            raw = json.load(handle)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        logger.debug("Could not read compile database %s: %s", database, exc)
        return {}
    for entry in raw if isinstance(raw, list) else []:
        if not isinstance(entry, dict):
            continue
        source = entry.get("file")
        directory = entry.get("directory") or os.path.dirname(database)
        if not isinstance(source, str) or not source:
            continue
        arguments = entry.get("arguments")
        if not isinstance(arguments, list):
            command = entry.get("command")
            if not isinstance(command, str):
                continue
            try:
                arguments = shlex.split(command, posix=os.name != "nt")
            except ValueError:
                continue
        full = os.path.normcase(
            os.path.abspath(
                source if os.path.isabs(source) else os.path.join(directory, source)
            )
        )
        entries.setdefault(full, [str(item) for item in arguments])
    _entries_cache[database] = (mtime, entries)
    return entries


def arguments_for_file(database: str, source_path: str) -> list[str]:
    """Return the recorded compiler arguments for *source_path*.

    Args:
        database: Path to a ``compile_commands.json`` file.
        source_path: Source file to look up.

    Returns:
        The full argument vector from the database, or an empty list.
    """
    entries = _load_entries(database)
    if not entries:
        return []
    key = os.path.normcase(os.path.abspath(source_path))
    return list(entries.get(key, []))


__all__ = [
    "arguments_for_file",
    "ensure_compile_commands",
    "find_build_directory",
]


def reconfigure_workspace_projects(workspace: str) -> tuple[list[str], list[str]]:
    """Trust and reconfigure every configured CMake project below *workspace* (explicit user request).

    Args:
        workspace: Workspace root to search for CMake projects.

    Returns:
        ``(refreshed, skipped)``: compile databases that were regenerated, and project folders that
        have no configured build directory (or whose configure step failed).
    """
    from editor.Ironica.plugins.cpp.intellisense.index import CppIndexer

    refreshed: list[str] = []
    skipped: list[str] = []
    for cmake_root in CppIndexer._cmake_project_roots(workspace):
        build_dir = find_build_directory(cmake_root)
        if not build_dir:
            skipped.append(cmake_root)
            continue
        trust_reconfigure(cmake_root)
        before = _database_mtime(build_dir)
        database = ensure_compile_commands(cmake_root, build_dir, allow_reconfigure=True)
        if database and _database_mtime(build_dir) != before:
            refreshed.append(database)
        else:
            skipped.append(cmake_root)
    return refreshed, skipped


def _database_mtime(build_dir: str) -> int:
    """Return the ``compile_commands.json`` modification time in *build_dir* (0 when missing)."""
    try:
        return os.stat(os.path.join(build_dir, "compile_commands.json")).st_mtime_ns
    except OSError:
        return 0
