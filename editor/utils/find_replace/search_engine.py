"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Search and replace engine for the Find/Replace popup: query compilation, file and folder filters,
scope targets, occurrence scanning with line/column positions, and a background search worker.
"""

import fnmatch
import os
import re
from dataclasses import dataclass, field
from typing import Iterable, Iterator, Optional

from PyQt6.QtCore import QThread, pyqtSignal

DEFAULT_IGNORED_DIRS = {
    "venv",
    ".venv",
    "env",
    ".env",
    "site-packages",
    "node_modules",
    ".next",
    ".nuxt",
    ".git",
    ".hg",
    ".svn",
    ".idea",
    ".vscode",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".tox",
    ".nox",
    "build",
    "dist",
    ".eggs",
    "bin",
    "obj",
    "__pypackages__",
    ".ruff_cache",
    ".hypothesis",
    "covhtml",
    ".scannerwork",
}

SCOPE_DOCUMENT = "document"
SCOPE_OPEN_DOCUMENTS = "open_documents"
SCOPE_DIRECTORY = "directory"
SCOPE_PROJECT = "project"
SCOPES = (SCOPE_DOCUMENT, SCOPE_OPEN_DOCUMENTS, SCOPE_DIRECTORY, SCOPE_PROJECT)

#: Files larger than this are skipped by search and replace.
MAX_FILE_BYTES = 5 * 1024 * 1024
#: The search stops reporting once this many occurrences were found.
MAX_OCCURRENCES = 5000
#: Line snippets longer than this are cut down to a window around the match.
MAX_SNIPPET_CHARS = 600
_SNIPPET_LEAD = 120


def split_patterns(raw: object) -> list[str]:
    """Split a comma-separated pattern field into clean patterns.

    Args:
        raw: Field text, or an iterable of patterns.

    Returns:
        Non-empty, whitespace-stripped patterns.
    """
    if raw is None:
        return []
    items = raw.split(",") if isinstance(raw, str) else list(raw)
    return [str(item).strip() for item in items if str(item).strip()]


def _normalise_pattern(pattern: str) -> str:
    """Return *pattern* with forward slashes and no leading ``./`` or trailing slash."""
    pattern = pattern.replace("\\", "/").strip()
    while pattern.startswith("./"):
        pattern = pattern[2:]
    return pattern.strip("/")


@dataclass(frozen=True)
class SearchOptions:
    """Everything that describes one search query.

    Attributes:
        term: Text or regular expression to look for.
        match_case: Case-sensitive matching.
        match_word: Whole-word matching.
        is_regex: Treat *term* as a regular expression.
        file_includes: File name / relative path globs; empty means every file.
        file_excludes: File globs to skip; a pattern ending in ``/`` also skips folders.
        folder_includes: Folder globs; when set only files below a matching folder are searched.
        folder_excludes: Folder globs whose whole subtree is skipped.
    """

    term: str
    match_case: bool = False
    match_word: bool = False
    is_regex: bool = False
    file_includes: tuple[str, ...] = ()
    file_excludes: tuple[str, ...] = ()
    folder_includes: tuple[str, ...] = ()
    folder_excludes: tuple[str, ...] = ()


def compile_pattern(options: SearchOptions) -> re.Pattern:
    """Compile the search pattern described by *options*.

    Args:
        options: The query.

    Returns:
        The compiled, multiline-aware pattern.

    Raises:
        re.error: When a regular-expression term is invalid.
    """
    body = options.term if options.is_regex else re.escape(options.term)
    if options.match_word:
        body = rf"\b(?:{body})\b"
    flags = re.MULTILINE | (0 if options.match_case else re.IGNORECASE)
    return re.compile(body, flags)


def expand_replacement(match: re.Match, replacement: str, is_regex: bool) -> str:
    """Return the text that replaces *match*.

    Args:
        match: The match being replaced.
        replacement: Replacement field text.
        is_regex: Regular-expression mode, where group references are expanded.

    Returns:
        The replacement text for this match (the raw text when expansion fails).
    """
    if not is_regex:
        return replacement
    try:
        return match.expand(replacement)
    except (re.error, IndexError):
        return replacement


def replace_in_text(
    text: str, pattern: re.Pattern, replacement: str, is_regex: bool
) -> tuple[str, int]:
    """Replace every non-empty match of *pattern* in *text*.

    Args:
        text: Source text.
        pattern: Compiled search pattern.
        replacement: Replacement field text.
        is_regex: Regular-expression mode.

    Returns:
        The new text and the number of replacements made.
    """
    count = 0

    def _sub(match: re.Match) -> str:
        nonlocal count
        if match.end() == match.start():
            return match.group(0)
        count += 1
        return expand_replacement(match, replacement, is_regex)

    return pattern.sub(_sub, text), count


class PathFilter:
    """Decides which folders are walked and which files are searched below a root.

    Attributes:
        options: The query whose include/exclude fields drive the filter.
    """

    def __init__(self, options: SearchOptions) -> None:
        self.options = options
        self._file_includes = [_normalise_pattern(p) for p in options.file_includes]
        self._file_excludes = []
        self._folder_excludes = [_normalise_pattern(p) for p in options.folder_excludes]
        for raw in options.file_excludes:
            if raw.replace("\\", "/").rstrip().endswith("/"):
                self._folder_excludes.append(_normalise_pattern(raw))
            else:
                self._file_excludes.append(_normalise_pattern(raw))
        self._folder_includes = [_normalise_pattern(p) for p in options.folder_includes]

    @staticmethod
    def _matches(rel_path: str, patterns: Iterable[str]) -> bool:
        """Return ``True`` when *rel_path* or its final component matches any pattern."""
        name = rel_path.rsplit("/", 1)[-1]
        for pattern in patterns:
            if not pattern:
                continue
            lowered = pattern.lower()
            if fnmatch.fnmatch(rel_path.lower(), lowered) or fnmatch.fnmatch(
                name.lower(), lowered
            ):
                return True
        return False

    def _explicitly_included(self, rel_dir: str) -> bool:
        """Return ``True`` when a folder include names *rel_dir* or something below it."""
        for pattern in self._folder_includes:
            if self._matches(rel_dir, [pattern]) or pattern.lower().startswith(
                rel_dir.lower() + "/"
            ):
                return True
        return False

    def walk_dir(self, name: str, rel_dir: str) -> bool:
        """Return ``True`` when the folder *rel_dir* (named *name*) should be descended into.

        Args:
            name: Folder name.
            rel_dir: Folder path relative to the search root, with ``/`` separators.

        Returns:
            Whether the walk continues into the folder.
        """
        if self._matches(rel_dir, self._folder_excludes):
            return False
        default_ignored = (
            name.startswith(".")
            or name.endswith(".egg-info")
            or name in DEFAULT_IGNORED_DIRS
        )
        if default_ignored and not self._explicitly_included(rel_dir):
            return False
        return True

    def search_file(self, rel_path: str) -> bool:
        """Return ``True`` when the file at *rel_path* passes every file and folder filter.

        Args:
            rel_path: File path relative to the search root, with ``/`` separators.

        Returns:
            Whether the file is searched.
        """
        if self._matches(rel_path, self._file_excludes):
            return False
        if self._file_includes and not self._matches(rel_path, self._file_includes):
            return False
        if self._folder_includes:
            parts = rel_path.split("/")[:-1]
            ancestors = ["/".join(parts[: i + 1]) for i in range(len(parts))]
            if not any(self._matches(a, self._folder_includes) for a in ancestors):
                return False
        if self._folder_excludes:
            parts = rel_path.split("/")[:-1]
            ancestors = ["/".join(parts[: i + 1]) for i in range(len(parts))]
            if any(self._matches(a, self._folder_excludes) for a in ancestors):
                return False
        return True

    def iter_files(self, root: str) -> Iterator[str]:
        """Yield every searchable file below *root*.

        Args:
            root: Directory to walk.

        Returns:
            Iterator of absolute file paths.
        """
        if not root or not os.path.isdir(root):
            return
        for current, dirs, files in os.walk(root):
            rel_current = os.path.relpath(current, root).replace(os.sep, "/")
            rel_current = "" if rel_current == "." else rel_current
            kept = []
            for name in dirs:
                rel_dir = f"{rel_current}/{name}" if rel_current else name
                if self.walk_dir(name, rel_dir):
                    kept.append(name)
            dirs[:] = sorted(kept)
            for name in sorted(files):
                rel_path = f"{rel_current}/{name}" if rel_current else name
                if self.search_file(rel_path):
                    yield os.path.join(current, name)


def path_key(path: str) -> str:
    """Return a normalised key for comparing file paths across spellings.

    Args:
        path: File path.

    Returns:
        The case- and separator-normalised absolute path.
    """
    return os.path.normcase(os.path.normpath(os.path.abspath(path)))


@dataclass(frozen=True)
class SearchTarget:
    """One document to search: a file on disk, or an in-memory buffer.

    Attributes:
        key: Stable identity (normalised path, or ``untitled:<id>`` for unsaved buffers).
        display_path: Path or tab title shown in the results.
        text: Buffer text; ``None`` reads the file from disk.
    """

    key: str
    display_path: str
    text: Optional[str] = None


@dataclass(frozen=True)
class Occurrence:
    """One match inside a document.

    Attributes:
        line: 1-based line number.
        column: 1-based column of the match start.
        length: Match length in characters.
        snippet: The line text (cut to a window around the match for very long lines).
        start: Index of the match inside *snippet*.
    """

    line: int
    column: int
    length: int
    snippet: str
    start: int


def _snippet(line: str, start: int, length: int) -> tuple[str, int]:
    """Return a display snippet of *line* and the match start inside it."""
    if len(line) <= MAX_SNIPPET_CHARS:
        return line, start
    lo = max(0, start - _SNIPPET_LEAD)
    hi = min(len(line), lo + MAX_SNIPPET_CHARS)
    lo = max(0, hi - MAX_SNIPPET_CHARS)
    return line[lo:hi], start - lo


def find_in_text(
    text: str, pattern: re.Pattern, limit: int = MAX_OCCURRENCES
) -> list[Occurrence]:
    """Return every non-empty match of *pattern* in *text*, line by line.

    Args:
        text: Document text.
        pattern: Compiled search pattern.
        limit: Maximum number of occurrences returned.

    Returns:
        Occurrences in document order.
    """
    found: list[Occurrence] = []
    for index, raw_line in enumerate(text.split("\n")):
        line = raw_line[:-1] if raw_line.endswith("\r") else raw_line
        for match in pattern.finditer(line):
            if match.end() == match.start():
                continue
            snippet, start = _snippet(line, match.start(), match.end() - match.start())
            found.append(
                Occurrence(
                    line=index + 1,
                    column=match.start() + 1,
                    length=match.end() - match.start(),
                    snippet=snippet,
                    start=start,
                )
            )
            if len(found) >= limit:
                return found
    return found


def read_searchable(path: str) -> Optional[str]:
    """Read *path* for searching, skipping large, binary and unreadable files.

    Args:
        path: File to read.

    Returns:
        The decoded text, or ``None`` when the file is skipped.
    """
    try:
        if os.path.getsize(path) > MAX_FILE_BYTES:
            return None
        with open(path, "rb") as handle:
            raw = handle.read()
    except OSError:
        return None
    if b"\x00" in raw[:4096]:
        return None
    return raw.decode("utf-8", errors="replace")


@dataclass
class SearchRequest:
    """What one background search covers.

    Attributes:
        options: The query.
        roots: Directories walked with the query's path filter.
        targets: Explicit documents (open buffers or single files), searched first.
        overrides: Buffer text for open files, keyed by :func:`path_key`, used instead of disk.
    """

    options: SearchOptions
    roots: list[str] = field(default_factory=list)
    targets: list[SearchTarget] = field(default_factory=list)
    overrides: dict[str, str] = field(default_factory=dict)


class SearchWorker(QThread):
    """Runs a :class:`SearchRequest` off the GUI thread and reports matches per file.

    Signals:
        file_matched(str, str, object): target key, display path and ``list[Occurrence]``.
        search_finished(int, int, bool): total occurrences, matched files, truncated flag.
        error(str): a query or I/O error message.
    """

    file_matched = pyqtSignal(str, str, object)
    search_finished = pyqtSignal(int, int, bool)
    error = pyqtSignal(str)

    def __init__(self, request: SearchRequest) -> None:
        super().__init__()
        self.request = request
        self._is_cancelled = False

    def cancel(self) -> None:
        """Ask the worker to stop at the next file or line."""
        self._is_cancelled = True

    def _iter_targets(self) -> Iterator[SearchTarget]:
        """Yield the explicit targets, then every filtered file below the roots once."""
        seen: set[str] = set()
        for target in self.request.targets:
            if target.key not in seen:
                seen.add(target.key)
                yield target
        path_filter = PathFilter(self.request.options)
        for root in self.request.roots:
            for path in path_filter.iter_files(root):
                key = path_key(path)
                if key in seen:
                    continue
                seen.add(key)
                yield SearchTarget(
                    key=key, display_path=path, text=self.request.overrides.get(key)
                )

    def run(self) -> None:
        """Search every target and emit the results."""
        try:
            pattern = compile_pattern(self.request.options)
        except re.error as exc:
            self.error.emit(f"Invalid pattern: {exc}")
            return
        total = 0
        files = 0
        truncated = False
        try:
            for target in self._iter_targets():
                if self._is_cancelled:
                    return
                text = target.text
                if text is None:
                    text = read_searchable(target.display_path)
                if not text:
                    continue
                found = find_in_text(text, pattern, MAX_OCCURRENCES - total)
                if not found:
                    continue
                total += len(found)
                files += 1
                self.file_matched.emit(target.key, target.display_path, found)
                if total >= MAX_OCCURRENCES:
                    truncated = True
                    break
        except Exception as exc:
            self.error.emit(str(exc))
            return
        if not self._is_cancelled:
            self.search_finished.emit(total, files, truncated)
