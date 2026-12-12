"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Pure helpers of the Problems panel: severity colors and counts, language and icon
classification, and problem normalization.
"""

from editor import *

from editor.analysis.types import Problem, ProblemSeverity
from editor.debugger.problems.constants import (
    CATEGORY_ICONS,
    CATEGORY_SEVERITIES,
    OTHER_LANGUAGE,
    SEVERITY_COLORS,
    SEVERITY_GROUPS,
    SEVERITY_ICONS,
    _ASSETS_ICONS,
    _OTHER_LANGUAGE_TITLE,
)


def severity_color(severity) -> str:
    """Return the active theme's squiggle colour for *severity*."""
    fallback = SEVERITY_COLORS.get(severity, "#F14C4C")
    try:
        from editor.Ironica.retheme import diagnostic_palette

        key = str(getattr(severity, "value", severity)).upper()
        return diagnostic_palette().get(key, fallback)
    except Exception:
        return fallback


def _count_severities(problems: Iterable[Problem]) -> tuple:
    """Return ``(errors, warnings, checks, typos)`` for *problems*."""
    counts = {
        ProblemSeverity.ERROR: 0,
        ProblemSeverity.WARNING: 0,
        ProblemSeverity.CHECK: 0,
        ProblemSeverity.TYPO: 0,
    }
    for problem in problems:
        if problem.severity in counts:
            counts[problem.severity] += 1
    return (
        counts[ProblemSeverity.ERROR],
        counts[ProblemSeverity.WARNING],
        counts[ProblemSeverity.CHECK],
        counts[ProblemSeverity.TYPO],
    )


def language_of(file_path: str) -> str:
    """Return the editor language id of *file_path*, or ``OTHER_LANGUAGE``.

    Args:
        file_path: Path of the file a diagnostic belongs to.

    Returns:
        The registered language id (``"python"``, ``"cpp"``, ...) or ``OTHER_LANGUAGE``.
    """
    try:
        from editor.Ironica.language_engine import LanguageRegistry

        return LanguageRegistry.get_language_for_file(file_path or "") or OTHER_LANGUAGE
    except Exception:
        return OTHER_LANGUAGE


def language_title(language: str) -> str:
    """Return the display name of *language* (``"C/C++"`` for ``"cpp"``).

    Args:
        language: A language id or ``OTHER_LANGUAGE``.

    Returns:
        The human-readable language name.
    """
    if not language or language == OTHER_LANGUAGE:
        return _OTHER_LANGUAGE_TITLE
    try:
        from editor.Ironica.language_engine import LanguageRegistry

        config = LanguageRegistry.get_config(language) or {}
        return str(config.get("display_name") or language.title())
    except Exception:
        return language.title()


def icon_asset_for(problem: Problem) -> str:
    """Return the asset file name of the icon representing *problem*.

    The severity decides the icon family. A category icon may only refine it
    when the category belongs to the very same severity, so an error is never
    painted with the spelling or the information icon.

    Args:
        problem: Diagnostic to classify.

    Returns:
        File name of the icon inside ``assets/menus``.
    """
    severity = ProblemSeverity.coerce(problem.severity)
    try:
        from editor.analysis.providers import diagnostic_category

        category = diagnostic_category(problem)
    except Exception:
        category = ""

    expected = CATEGORY_SEVERITIES.get(category)
    if expected is not None and expected == severity:
        asset = CATEGORY_ICONS.get(category)
        if asset:
            return asset
    return SEVERITY_ICONS.get(severity, "problem.png")


def _supported_suffixes() -> tuple[str, ...]:
    """Return file suffixes handled by any registered diagnostic backend."""
    try:
        from editor.analysis.router import DiagnosticRouter

        return DiagnosticRouter.supported_suffixes()
    except Exception:
        return ()


def _python_suffixes() -> tuple[str, ...]:
    """Backward-compatible alias for :func:`_supported_suffixes`."""
    return _supported_suffixes()


def _load_icon(filename: str) -> QIcon:
    """Load a ``QIcon`` from ``assets/menus``."""
    path = _ASSETS_ICONS / filename
    if path.is_file():
        return QIcon(str(path))
    return QIcon()


def _normalize_problems(
    problems: Iterable[Union[Problem, dict]],
) -> List[Problem]:
    """Coerce *problems* (Problem | dict) into a clean ``List[Problem]``."""
    out: List[Problem] = []
    for item in problems or []:
        if isinstance(item, Problem):
            out.append(item)
        elif isinstance(item, dict):
            try:
                out.append(Problem.from_dict(item))
            except Exception:
                continue
        else:
            continue
    return out


def _group_of(severity: ProblemSeverity) -> str:
    """Return the severity-group *severity* belongs to (``""`` if unmapped)."""
    for name, members in SEVERITY_GROUPS.items():
        if severity in members:
            return name
    return ""


def _groups_of_severities(severities: Iterable[ProblemSeverity]) -> set:
    """Return every severity group covered by *severities*."""
    groups = set()
    for severity in severities or ():
        name = _group_of(ProblemSeverity.coerce(severity))
        if name:
            groups.add(name)
    return groups


def _hover_text(problem: Problem) -> str:
    """Build the editor hover text for *problem*."""
    head = problem.code or problem.severity.value.title()
    lines = [f"{head}", problem.message]
    source = problem.source or "unknown"
    if problem.code:
        lines.append(f"Source: {source}")
    return "\n".join(lines)
