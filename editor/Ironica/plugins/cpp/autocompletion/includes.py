"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.
Header-path completion for `#include` lines (project + system headers).
"""

from __future__ import annotations

import os
import re
import logging
import subprocess
from typing import List, Optional, Tuple

from ..models import CppCompletion
from editor.utils.platform_support import hidden_console_kwargs

logger = logging.getLogger("DreamStudio.Cpp.Includes")

_INCLUDE_LINE = re.compile(r"#\s*include\s*(?P<open>[<\"])(?P<partial>[^>\"]*)$")
_HEADER_EXTS = frozenset(
    {
        ".h",
        ".hh",
        ".hpp",
        ".hxx",
        ".ixx",
        ".ccm",
        ".inl",
        ".ipp",
        ".tpp",
        ".cppm",
    }
)

_PLAIN_HEADER_NAME = re.compile(r"[A-Za-z_][\w+.\-]*$")
_MAX_HEADERS = 100
_SYSTEM_DIRS: Optional[List[str]] = None
_SYSTEM_DIRS_BY_LANGUAGE: dict = {}


def parse_include(line_text: str, col: int) -> Optional[Tuple[str, str]]:
    """Parse an `#include` line up to *col*."""
    match = _INCLUDE_LINE.search(line_text[: max(0, col)])
    if not match:
        return None
    return (match.group("open"), match.group("partial"))


def project_include_dirs(
    file_path: Optional[str],
    compile_args: Optional[List[str]] = None,
) -> List[str]:
    """Return project search dirs:"""
    dirs: List[str] = []
    if file_path:
        buffer_dir = os.path.dirname(os.path.abspath(file_path))
        if os.path.isdir(buffer_dir):
            dirs.append(buffer_dir)
    for index, flag in enumerate(compile_args or []):
        value = ""
        if flag == "-I" and index + 1 < len(compile_args or []):
            value = (compile_args or [])[index + 1]
        elif flag.startswith("-I"):
            value = flag[2:]
        if value and os.path.isdir(value) and value not in dirs:
            dirs.append(value)
    return dirs


def system_include_dirs(language: str = "c++") -> List[str]:
    """Return cached system include dirs probed from the active compiler.

    Args:
        language: ``"c++"`` or ``"c"``. C must not see libstdc++'s folder, whose
            ``math.h``/``stdlib.h`` wrappers pull in C++ headers.

    Returns:
        The compiler's ``#include <...>`` search directories for *language*.
    """
    global _SYSTEM_DIRS
    language = "c" if language == "c" else "c++"
    cached = _SYSTEM_DIRS_BY_LANGUAGE.get(language)
    if cached is None and language == "c++" and _SYSTEM_DIRS is not None:
        cached = _SYSTEM_DIRS
    if cached is not None:
        return list(cached)
    if language == "c":
        candidates = [os.environ.get("CC", ""), "clang", "gcc", "cc"]
    else:
        candidates = [os.environ.get("CXX", ""), "clang++", "g++", "c++", "clang"]
    drivers: List[str] = []
    for driver in candidates:
        if driver and driver not in drivers:
            drivers.append(driver)
    directories: List[str] = []
    for driver in drivers:
        try:
            proc = subprocess.run(
                [driver, "-E", "-x", language, "-", "-v"],
                input=b"",
                capture_output=True,
                timeout=10,
                **hidden_console_kwargs(),
            )
        except Exception:
            continue
        capture = False
        for line in proc.stderr.decode(errors="replace").splitlines():
            stripped = line.strip()
            if "search starts here" in stripped:
                capture = True
                continue
            if "End of search list" in stripped:
                break
            if capture and os.path.isdir(stripped):
                resolved = os.path.realpath(stripped)
                if resolved not in directories:
                    directories.append(resolved)
        if directories:
            break
    _SYSTEM_DIRS_BY_LANGUAGE[language] = directories
    if language == "c++":
        _SYSTEM_DIRS = directories
    return list(directories)


def complete_include(
    partial: str,
    open_char: str,
    file_path: Optional[str] = None,
    compile_args: Optional[List[str]] = None,
) -> List[CppCompletion]:
    """
    List headers matching *partial* for quote (`"`) or bracket (`<`).
    """
    if '"' in partial or ">" in partial:
        return []
    search_dirs = project_include_dirs(file_path, compile_args)
    if open_char != '"':
        search_dirs.extend(d for d in system_include_dirs() if d not in search_dirs)
    head, _, base = partial.rpartition("/")
    seen: set[str] = set()
    out: List[CppCompletion] = []
    for root in search_dirs:
        target = os.path.join(root, head) if head else root
        if not os.path.isdir(target):
            continue
        try:
            entries = sorted(os.listdir(target))
        except OSError:
            continue
        for entry in entries:
            if not entry.lower().startswith(base.lower()):
                continue
            full = os.path.join(target, entry)
            display = f"{head}/{entry}" if head else entry
            if display in seen:
                continue
            if os.path.isdir(full):
                seen.add(display)
                out.append(
                    CppCompletion(
                        text=display + "/",
                        insert_text=display + "/",
                        kind="path",
                        signature="directory",
                    )
                )
                continue
            ext = os.path.splitext(entry)[1].lower()
            if ext in _HEADER_EXTS or (not ext and _PLAIN_HEADER_NAME.match(entry)):
                seen.add(display)
                out.append(
                    CppCompletion(
                        text=display,
                        insert_text=display,
                        kind="path",
                        signature="header",
                    )
                )
            if len(out) >= _MAX_HEADERS:
                return out
    return out
