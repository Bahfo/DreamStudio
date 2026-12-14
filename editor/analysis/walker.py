"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.
Errors analysis module walker for Python files written using `ast` and `os`.
"""

from editor import *

import io
import logging
import re
import tokenize

from editor.analysis.types import Problem, ProblemProvider, ProblemSeverity
from editor.utils.solution.paths import DEFAULT_EXCLUDES

logger = logging.getLogger(__name__)

_STYLE_MARKER_RE = re.compile(r"\b(TODO|FIXME|XXX|HACK|BUG)\b", re.IGNORECASE)
_MAX_LINE_LENGTH = 120
_MAX_EXTRA_PER_FILE = 30
_MAX_FILE_BYTES = 20 * 1024
_MAJOR_RECENCY_SECONDS = 3600


def find_python_project_root(start: str) -> str:
    """Walk upward from *start* looking for a Python project marker.

    Returns the directory containing the nearest ``pyproject.toml``,
    ``setup.py``, ``setup.cfg``, ``requirements.txt``, ``.git``, or
    ``.ds`` marker.  Falls back to the parent of *start* if none found.
    """
    markers = {
        "pyproject.toml",
        "setup.py",
        "setup.cfg",
        "requirements.txt",
        ".git",
        ".ds",
    }
    current = os.path.abspath(start)
    if os.path.isfile(current):
        current = os.path.dirname(current)
    while True:
        try:
            entries = set(os.listdir(current))
        except OSError:
            break
        if entries & markers:
            return current
        parent = os.path.dirname(current)
        if parent == current:
            break
        current = parent
    return (
        os.path.dirname(os.path.abspath(start))
        if os.path.isfile(start)
        else os.path.abspath(start)
    )


def analyze_source(file_path: str, content: str) -> List[Problem]:
    """Analyze already-loaded *content* for *file_path*."""
    if len(content.encode("utf-8", "ignore")) > _MAX_FILE_BYTES:
        return []
    problems: List[Problem] = []
    try:
        ast.parse(content)
    except SyntaxError as exc:
        problems.append(
            Problem(
                file_path=file_path,
                severity=ProblemSeverity.ERROR,
                message=exc.msg or "Syntax error",
                line=exc.lineno or 1,
                column=exc.offset or 1,
                source="python",
            )
        )
    except (ValueError, MemoryError, RecursionError) as exc:
        problems.append(
            Problem(
                file_path=file_path,
                severity=ProblemSeverity.ERROR,
                message=f"Could not parse file: {exc}",
                line=1,
                column=1,
                source="python",
            )
        )
    problems.extend(_StyleHints(file_path, content).problems())
    return problems


class _StyleHints:
    """Emit cheap WARNING/TYPO diagnostics from an already-read buffer."""

    def __init__(self, file_path: str, content: str) -> None:
        self.file_path = file_path
        self.content = content
        self._problems: List[Problem] = []

    def problems(self) -> List[Problem]:
        """Return collected style diagnostics."""
        extra = 0
        try:
            for lineno, line in enumerate(self.content.splitlines(), 1):
                if extra >= _MAX_EXTRA_PER_FILE:
                    return list(self._problems)
                if len(line) > _MAX_LINE_LENGTH:
                    self._problems.append(
                        Problem(
                            file_path=self.file_path,
                            severity=ProblemSeverity.TYPO,
                            message=f"Line too long ({len(line)} > {_MAX_LINE_LENGTH})",
                            line=lineno,
                            column=_MAX_LINE_LENGTH + 1,
                            end_line=lineno,
                            end_column=len(line.rstrip()) + 1,
                            source="python",
                        )
                    )
                    extra += 1
            try:
                tokens = tokenize.generate_tokens(io.StringIO(self.content).readline)
                for tok in tokens:
                    if extra >= _MAX_EXTRA_PER_FILE:
                        return list(self._problems)
                    if tok.type != tokenize.COMMENT:
                        continue
                    match = _STYLE_MARKER_RE.search(tok.string)
                    if match is None:
                        continue
                    self._problems.append(
                        Problem(
                            file_path=self.file_path,
                            severity=ProblemSeverity.WARNING,
                            message=f"{match.group(1).upper()} marker found",
                            line=tok.start[0],
                            column=tok.start[1] + match.start() + 1,
                            end_line=tok.start[0],
                            end_column=tok.start[1] + match.end() + 1,
                            source="python",
                        )
                    )
                    extra += 1
            except (tokenize.TokenError, SyntaxError, IndentationError):
                pass
        except Exception as exc:
            logger.warning("Style-hint scan failed %s: %s", self.file_path, exc)
        return list(self._problems)


def index_python_files(
    root: str,
    known: Optional[dict] = None,
    seen: Optional[set] = None,
    project_root: Optional[str] = None,
    cancelled: Optional[Callable[[], bool]] = None,
) -> tuple[List[tuple], int]:
    """List analyzable Python files under *root*, "major" files first.

    When *project_root* is given (or inferred from *root*), the walk is
    confined to that directory so vendored/third-party trees are skipped.

    Args:
        root: Directory to index.
        known: ``path -> (mtime, size)`` stamps; unchanged files are omitted.
        seen: Optional set filled with every visited Python path.
        project_root: Directory that confines the walk.
        cancelled: Polled once per directory; when it returns ``True`` the walk stops early and
            the partial result is returned.

    Returns:
        ``([(path, mtime, size), ...], skipped_count)``.
    """
    entries: List[tuple] = []
    skipped = 0
    now = time.time()
    if project_root is None:
        project_root = find_python_project_root(root)
    walk_root = project_root or root
    try:
        for dirpath, dirs, files in os.walk(walk_root, followlinks=False):
            if cancelled is not None and cancelled():
                break
            dirs[:] = [
                directory
                for directory in dirs
                if directory not in DEFAULT_EXCLUDES
                and not os.path.islink(os.path.join(dirpath, directory))
            ]
            # Stop walking outside the project root's subtree
            if not dirpath.startswith(walk_root):
                dirs[:] = []
                continue
            for name in files:
                if not name.endswith((".py", ".pyi")):
                    continue
                path = os.path.join(dirpath, name)
                try:
                    stat = os.stat(path)
                except OSError as exc:
                    skipped += 1
                    logger.debug("Index skip %s: %s", path, exc)
                    continue
                if seen is not None:
                    seen.add(path)
                if stat.st_size > _MAX_FILE_BYTES:
                    skipped += 1
                    continue
                stamp = (stat.st_mtime, stat.st_size)
                if known is not None and known.get(path) == stamp:
                    continue
                entries.append(
                    (path, stamp[0], stamp[1], now - stamp[0] < _MAJOR_RECENCY_SECONDS)
                )
    except OSError as exc:
        logger.warning("Index walk failed for %s: %s", walk_root, exc)
    entries.sort(key=lambda item: (not item[3], -item[2], -item[1], item[0]))
    return [(path, mtime, size) for path, mtime, size, _recent in entries], skipped


class ProblemsAnalyzer(ProblemProvider):
    """Walk a codebase and emit :class:`Problem` diagnostics."""

    def __init__(self, codebase_path: str, project_root: Optional[str] = None):
        self.codebase_path = codebase_path
        self.project_root = project_root or find_python_project_root(codebase_path)
        self.required_extensions = [".py", ".pyi"]
        self.dictionary_of_errors: dict = {"errors": [], "warnings": []}
        self._problems: List[Problem] = []
        self.skipped_files: int = 0

    def collect(self) -> List[Problem]:
        """Walk the codebase and return isolated :class:`Problem` items."""
        self._problems = []
        self.skipped_files = 0
        self.dictionary_of_errors = {"errors": [], "warnings": []}
        entries, skipped = index_python_files(
            self.codebase_path, project_root=self.project_root
        )
        self.skipped_files += skipped
        for file_path, _mtime, _size in entries:
            try:
                with open(file_path, "r", encoding="utf-8") as handle:
                    content = handle.read()
            except (OSError, UnicodeDecodeError) as exc:
                self.skipped_files += 1
                logger.warning("Walker skip %s: %s", file_path, exc)
                continue
            except Exception as exc:
                self.skipped_files += 1
                logger.warning("Walker read error %s: %s", file_path, exc)
                continue
            self._problems.extend(analyze_source(file_path, content))
        return list(self._problems)

    def return_analysis_result(self) -> None:
        """Legacy entry point — populates ``dictionary_of_errors``."""
        self.collect()

    def return_errors(self) -> dict:
        """Legacy entry point returning the old dict shape."""
        if not self._problems:
            self.collect()
        errors = []
        for problem in self._problems:
            errors.append(
                {
                    "file_path": problem.file_path,
                    "error_line": problem.line,
                    "error_offset": problem.column,
                    "error_msg": problem.message,
                    "severity": problem.severity.value,
                    "message": problem.message,
                    "line": problem.line,
                    "column": problem.column,
                }
            )
        self.dictionary_of_errors = {"errors": errors, "warnings": []}
        return self.dictionary_of_errors

    def to_problems(self, result: Optional[dict] = None) -> List[Problem]:
        """Convert a legacy result dict to :class:`Problem` objects."""
        if result is None:
            return list(self._problems)
        from editor.debugger.problems import _normalize_problems

        return _normalize_problems(
            result.get("errors", []) + result.get("warnings", [])
        )
