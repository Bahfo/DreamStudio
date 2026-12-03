"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

C++ diagnostic backend — uses libclang to produce Problems.
"""

from __future__ import annotations

from typing import List

from editor import *

from editor.analysis.types import Problem, ProblemSeverity
from editor.Ironica.language_engine import LanguageRegistry
from editor.Ironica.plugins.cpp.intellisense import args as cpp_args

logger = logging.getLogger("DreamStudio.Cpp.Diagnostics")

_CLANG_SEVERITY_MAP = {
    0: None,  # Ignored — skip
    1: ProblemSeverity.INFO,  # Note
    2: ProblemSeverity.WARNING,  # Warning
    3: ProblemSeverity.ERROR,  # Error
    4: ProblemSeverity.ERROR,  # Fatal
}


_TOKEN_RE = re.compile(r"[A-Za-z_]\w*|\d[\w.']*|\S")


def _token_end_column(lines: List[str], line: int, col: int) -> int:
    """Return the 1-based exclusive end column of the token at *line*/*col*.

    Args:
        lines: Buffer lines.
        line: 1-based diagnostic line.
        col: 1-based diagnostic column (libclang byte column).

    Returns:
        The column just past the token, or ``col + 1`` when nothing matches.
    """
    if not 0 < line <= len(lines):
        return col + 1
    encoded = lines[line - 1].encode("utf-8")
    text = encoded[col - 1 :].decode("utf-8", "ignore")
    match = _TOKEN_RE.match(text)
    if not match:
        return col + 1
    return col + len(match.group(0).encode("utf-8"))


class CppDiagnosticBackend:
    """Diagnostic backend for C/C++ files."""

    def supported_extensions(self) -> tuple[str, ...]:
        try:
            config = LanguageRegistry.get_config("cpp") or {}
            extensions = config.get("extensions", [])
            if extensions:
                return tuple(
                    sorted(
                        {
                            f".{str(ext).lstrip('.').lower()}"
                            for ext in extensions
                            if str(ext)
                        }
                    )
                )
        except Exception:
            pass
        return (".cpp", ".cc", ".cxx", ".c", ".h", ".hpp", ".hxx", ".hh")

    def _analyze(self, path: str, content: str) -> List[Problem]:
        """Parse *content* as *path* with libclang and convert its diagnostics.

        Args:
            path: File the buffer belongs to.
            content: Current buffer text (parsed instead of the on-disk file).

        Returns:
            Problems located in *path* itself; header diagnostics are dropped.
        """
        problems: List[Problem] = []
        try:
            from clang.cindex import Index, TranslationUnit
        except Exception as exc:
            logger.debug("libclang unavailable for diagnostics: %s", exc)
            return problems

        from editor.Ironica.plugins.cpp.intellisense import pch as pch_support

        def _parse(arguments: list):
            return pch_support.parse_with_pch_fallback(
                Index.create(),
                path,
                arguments,
                unsaved_files=[(path, content)],
                options=TranslationUnit.PARSE_DETAILED_PROCESSING_RECORD,
            )

        try:
            arguments = cpp_args.args_for_file(path, content)
            tu = _parse(arguments)
        except Exception as exc:
            logger.debug("C++ diagnostics parse failed for %s: %s", path, exc)
            return problems

        missing = set()
        for diag in getattr(tu, "diagnostics", []) or []:
            match = re.search(r"'([^']+)' file not found", getattr(diag, "spelling", "") or "")
            if match:
                missing.add(match.group(1))
        if missing:
            try:
                from editor.Ironica.plugins.cpp.intellisense import (
                    headers as header_resolution,
                )

                if header_resolution.resolve_missing(list(missing), path, list(arguments)):
                    tu = _parse(cpp_args.args_for_file(path, content))
            except Exception as exc:
                logger.debug("C++ header resolution failed for %s: %s", path, exc)

        target = os.path.normcase(os.path.abspath(path))
        lines = content.split("\n")
        for diag in tu.diagnostics:
            problem_severity = _CLANG_SEVERITY_MAP.get(int(getattr(diag, "severity", 0)))
            spelling = getattr(diag, "spelling", "") or ""
            if problem_severity is None or not spelling:
                continue
            location = getattr(diag, "location", None)
            diag_file = getattr(getattr(location, "file", None), "name", "") or ""
            if not diag_file or os.path.normcase(os.path.abspath(diag_file)) != target:
                continue
            line = int(getattr(location, "line", 1) or 1)
            col = int(getattr(location, "column", 1) or 1)
            problems.append(
                Problem(
                    file_path=path,
                    line=line,
                    column=col,
                    end_line=line,
                    end_column=_token_end_column(lines, line, col),
                    severity=problem_severity,
                    message=spelling,
                    code="",
                    source="clang",
                )
            )
        return problems

    def analyze_file(self, path: str, content: str, root: str | None) -> List[Problem]:
        try:
            with open(path, "r", encoding="utf-8") as f:
                content = f.read()
        except (OSError, UnicodeDecodeError):
            pass
        return self._analyze(path, content)

    def analyze_buffer(
        self, path: str, content: str, root: str | None
    ) -> List[Problem]:
        return self._analyze(path, content)

    def scan_workspace(self, root: str) -> List[Problem]:
        problems: List[Problem] = []
        try:
            from editor.Ironica.plugins.cpp.navigation.engine import NavigationEngine

            # Use the same project-file discovery as the navigation engine,
            # which respects .git, .ds, venv, node_modules, etc.
            source_path = root
            project_files = NavigationEngine._find_project_files(source_path)
            for file_path in project_files:
                try:
                    content = open(
                        file_path, "r", encoding="utf-8", errors="replace"
                    ).read()
                    problems.extend(self._analyze(file_path, content))
                except Exception:
                    continue
        except Exception:
            pass
        return problems


from editor.analysis.router import DiagnosticRouter

DiagnosticRouter.register(CppDiagnosticBackend())
