"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Problems panel package: the ``ProblemsWidget`` and the constants, helpers and workers it is built from.

Modules:
    constants: severity groups, colors, icons, filter titles and timings.
    classify: pure helpers (severity colors and counts, language and icon classification).
    workers: worker threads (workspace index, batch analysis, live parse, provider scan).
    filters: severity, language and name filters and the header filter buttons.
    tree_view: file groups, problem rows, file-type icons and the summary label.
    scanning: workspace indexing, lazy batch analysis, watching and provider passes.
    live: live diagnostics of the active tab.
    painting: squiggles and hover labels painted into open editors.
    widget: the ``ProblemsWidget`` panel itself (header, layout, public basics).
"""

from editor.debugger.problems.classify import (
    _count_severities,
    _group_of,
    _groups_of_severities,
    _hover_text,
    _load_icon,
    _normalize_problems,
    _python_suffixes,
    _supported_suffixes,
    icon_asset_for,
    language_of,
    language_title,
    severity_color,
)
from editor.debugger.problems.constants import (
    ALL_LANGUAGES,
    CATEGORY_ICONS,
    CATEGORY_SEVERITIES,
    DIAGNOSTICS_OWNER,
    DIAGNOSTICS_OWNER_ATTR,
    LANGUAGE_FILTER_BUTTONS,
    LIVE_SEMANTIC_SOURCE,
    OTHER_LANGUAGE,
    SEVERITY_COLORS,
    SEVERITY_FILTER_ALL,
    SEVERITY_FILTER_BUTTONS,
    SEVERITY_GROUPS,
    SEVERITY_ICONS,
)
from editor.debugger.problems.widget import ProblemsWidget
from editor.debugger.problems.workers import (
    _BatchThread,
    _IndexThread,
    _LiveParseThread,
    _WorkspaceProviderThread,
)

__all__ = [
    "ALL_LANGUAGES",
    "CATEGORY_ICONS",
    "CATEGORY_SEVERITIES",
    "DIAGNOSTICS_OWNER",
    "DIAGNOSTICS_OWNER_ATTR",
    "LANGUAGE_FILTER_BUTTONS",
    "LIVE_SEMANTIC_SOURCE",
    "OTHER_LANGUAGE",
    "ProblemsWidget",
    "SEVERITY_COLORS",
    "SEVERITY_FILTER_ALL",
    "SEVERITY_FILTER_BUTTONS",
    "SEVERITY_GROUPS",
    "SEVERITY_ICONS",
    "icon_asset_for",
    "language_of",
    "language_title",
    "severity_color",
]
