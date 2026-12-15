"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Header/source counterpart resolution for C and C++ files (``foo.h`` <-> ``foo.cpp``). Pure file-system
logic without Qt, safe to run on a worker thread.
"""

from __future__ import annotations

import os
from typing import Iterable, Optional

from editor.utils.solution.paths import DEFAULT_EXCLUDES

HEADER_SUFFIXES = (".h", ".hpp", ".hh", ".hxx", ".h++", ".inl", ".ipp", ".tpp")
SOURCE_SUFFIXES = (
    ".cpp",
    ".cc",
    ".cxx",
    ".c",
    ".c++",
    ".cp",
    ".m",
    ".mm",
    ".cppm",
    ".ixx",
)

_MIRROR_DIRECTORIES = ("include", "inc", "src", "source", "sources", "lib")
_MAX_SCANNED_DIRECTORIES = 20000


def is_header(path: str) -> bool:
    """Tell whether *path* names a C/C++ header.

    Args:
        path: File path.

    Returns:
        True for a header suffix.
    """
    return os.path.splitext(path)[1].lower() in HEADER_SUFFIXES


def is_source(path: str) -> bool:
    """Tell whether *path* names a C/C++ translation unit.

    Args:
        path: File path.

    Returns:
        True for a source suffix.
    """
    return os.path.splitext(path)[1].lower() in SOURCE_SUFFIXES


def counterpart_suffixes(path: str) -> tuple[str, ...]:
    """Return the suffixes of *path*'s counterpart, most likely first.

    The pairs ``.hpp``/``.cpp``, ``.hh``/``.cc`` and ``.hxx``/``.cxx`` are preferred over the
    generic order so mixed-convention trees resolve to the matching style.

    Args:
        path: File path.

    Returns:
        Candidate suffixes, or an empty tuple when *path* is neither a header nor a source.
    """
    suffix = os.path.splitext(path)[1].lower()
    paired = {
        ".hpp": ".cpp",
        ".cpp": ".hpp",
        ".hh": ".cc",
        ".cc": ".hh",
        ".hxx": ".cxx",
        ".cxx": ".hxx",
        ".c": ".h",
        ".m": ".h",
        ".mm": ".h",
    }
    if suffix in HEADER_SUFFIXES:
        pool = SOURCE_SUFFIXES
    elif suffix in SOURCE_SUFFIXES:
        pool = HEADER_SUFFIXES
    else:
        return ()
    preferred = paired.get(suffix)
    if preferred is None:
        return pool
    return (preferred,) + tuple(item for item in pool if item != preferred)


def _existing(directory: str, stem: str, suffixes: Iterable[str]) -> Optional[str]:
    """Return the first ``directory/stem+suffix`` that exists, matching names case-insensitively.

    Args:
        directory: Directory to look in.
        stem: File name without suffix.
        suffixes: Suffixes in preference order.

    Returns:
        The matching file path, or None.
    """
    try:
        names = os.listdir(directory)
    except OSError:
        return None
    by_lower: dict[str, str] = {}
    for name in names:
        by_lower.setdefault(name.lower(), name)
    for suffix in suffixes:
        exact = stem + suffix
        if exact in names and os.path.isfile(os.path.join(directory, exact)):
            return os.path.join(directory, exact)
        folded = by_lower.get(exact.lower())
        if folded is not None and os.path.isfile(os.path.join(directory, folded)):
            return os.path.join(directory, folded)
    return None


def _within(path: str, root: str) -> bool:
    """Tell whether *path* lies inside *root*.

    Args:
        path: Absolute path.
        root: Absolute directory.

    Returns:
        True when *path* is *root* or below it.
    """
    try:
        return os.path.commonpath([path, root]) == root
    except ValueError:
        return False


def _mirrored(
    file_path: str, stem: str, suffixes: tuple[str, ...], root: str
) -> Optional[str]:
    """Look for the counterpart in a mirrored ``include/`` <-> ``src/`` layout.

    Args:
        file_path: Absolute path of the current file.
        stem: Its name without suffix.
        suffixes: Counterpart suffixes in preference order.
        root: Workspace root bounding the walk up.

    Returns:
        The counterpart path, or None.
    """
    directory = os.path.dirname(file_path)
    parts: list[str] = []
    current = directory
    while True:
        name = os.path.basename(current)
        parent = os.path.dirname(current)
        if name.lower() in _MIRROR_DIRECTORIES:
            nested = os.path.join(*reversed(parts)) if parts else ""
            for other in _MIRROR_DIRECTORIES:
                if other == name.lower():
                    continue
                base = os.path.join(parent, other)
                for candidate_dir in (os.path.join(base, nested), base):
                    found = _existing(candidate_dir, stem, suffixes)
                    if found is not None:
                        return found
        if not parent or parent == current or (root and not _within(parent, root)):
            return None
        parts.append(name)
        current = parent


def _common_depth(first: str, second: str) -> int:
    """Return how many leading path components *first* and *second* share.

    Args:
        first: Absolute path.
        second: Absolute path.

    Returns:
        The shared component count.
    """
    a = os.path.normcase(first).split(os.sep)
    b = os.path.normcase(second).split(os.sep)
    depth = 0
    for left, right in zip(a, b):
        if left != right:
            break
        depth += 1
    return depth


def _search_workspace(
    file_path: str, stem: str, suffixes: tuple[str, ...], root: str
) -> Optional[str]:
    """Search *root* for the counterpart, preferring the candidate closest to *file_path*.

    Args:
        file_path: Absolute path of the current file.
        stem: Its name without suffix.
        suffixes: Counterpart suffixes in preference order.
        root: Workspace root.

    Returns:
        The closest counterpart path, or None.
    """
    wanted = {(stem + suffix).lower(): rank for rank, suffix in enumerate(suffixes)}
    best: Optional[tuple[int, int, str]] = None
    scanned = 0
    for directory, dirs, files in os.walk(root):
        scanned += 1
        if scanned > _MAX_SCANNED_DIRECTORIES:
            break
        dirs[:] = [
            d for d in dirs if d not in DEFAULT_EXCLUDES and not d.startswith(".")
        ]
        for name in files:
            rank = wanted.get(name.lower())
            if rank is None:
                continue
            candidate = os.path.join(directory, name)
            key = (-_common_depth(candidate, file_path), rank, candidate)
            if best is None or key < best:
                best = key
    return best[2] if best is not None else None


def find_counterpart(
    file_path: str, workspace_root: Optional[str] = None
) -> Optional[str]:
    """Return the header for a source file, or the source for a header.

    Args:
        file_path: Path of the current file.
        workspace_root: Optional workspace root, bounding the mirrored-layout walk and the search.

    Returns:
        The counterpart path, or None when *file_path* is not C/C++ or has no counterpart.
    """
    if not file_path:
        return None
    file_path = os.path.abspath(file_path)
    suffixes = counterpart_suffixes(file_path)
    if not suffixes:
        return None
    stem = os.path.splitext(os.path.basename(file_path))[0]
    root = os.path.abspath(workspace_root) if workspace_root else ""

    found = _existing(os.path.dirname(file_path), stem, suffixes)
    if found is None:
        found = _mirrored(file_path, stem, suffixes, root)
    if found is None and root and os.path.isdir(root):
        found = _search_workspace(file_path, stem, suffixes, root)
    if found is not None and os.path.normcase(
        os.path.abspath(found)
    ) == os.path.normcase(file_path):
        return None
    return found
