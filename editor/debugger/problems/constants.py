"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Constants of the Problems panel: severity groups, colors, icons, filter buttons and timings.
"""

from editor import *

from editor.analysis.types import ProblemSeverity
from editor.utils.resource_path import resource_path

SEVERITY_COLORS = {
    ProblemSeverity.ERROR: "#F14C4C",
    ProblemSeverity.WARNING: "#FCC700",
    ProblemSeverity.CHECK: "#C586C0",
    ProblemSeverity.TYPO: "#3794FF",
    ProblemSeverity.INFO: "#4EC9B0",
}

_GROUP_TITLES = {
    "errors": "Problems",
    "warnings": "Warnings",
    "checks": "Checks",
    "typos": "Typos & Hints",
}

SEVERITY_GROUPS: Dict[str, frozenset] = {
    "errors": frozenset({ProblemSeverity.ERROR}),
    "warnings": frozenset({ProblemSeverity.WARNING}),
    "checks": frozenset({ProblemSeverity.CHECK}),
    "typos": frozenset({ProblemSeverity.TYPO, ProblemSeverity.INFO}),
}

ALL_LANGUAGES = ""
OTHER_LANGUAGE = "__other__"
_OTHER_LANGUAGE_TITLE = "Other"
_HINT_SEPARATOR = " · "

#: Value of the header severity button that shows every group.
SEVERITY_FILTER_ALL = "all"

#: Header severity buttons, in display order: ``(group, icon asset, tooltip)``.
SEVERITY_FILTER_BUTTONS: tuple = (
    ("errors", "problem.png", "Show Only Problems"),
    ("warnings", "warning.png", "Show Only Warnings"),
    ("checks", "bug.png", "Show Only Checks"),
    ("typos", "spell_check.png", "Show Only Typos & Hints"),
    (SEVERITY_FILTER_ALL, "squares.png", "Show All Diagnostics"),
)

#: Side-panel language buttons: ``(attribute, language id, icon asset path, title)``.
LANGUAGE_FILTER_BUTTONS: tuple = (
    ("python_filter", "python", "assets/types/python.png", "Python"),
    ("cpp_filter", "cpp", "assets/types/cplusplus.png", "C++"),
)

_FILTER_ICON_SIZE = 16
_HEADER_HEIGHT = 32
#: Side-panel buttons are fixed squares; 1px border + 2px padding per side leave 16px for the icon.
_SIDE_BUTTON_SIZE = 22
_SIDE_ICON_SIZE = 16

_EMPTY_DETAIL = "Build or open a workspace to see diagnostics grouped by file."

_NAME_FILTER_DEBOUNCE_MS = 150
_SCAN_DEBOUNCE_MS = 250
_LIVE_DEBOUNCE_MS = 250

#: Store source used for the slow, type-aware live pass (kept apart from the fast pass).
LIVE_SEMANTIC_SOURCE = "semantic"

#: Attribute set on editors whose squiggles this panel paints; other painters
#: (e.g. a plugin's own diagnostics manager) must leave such editors alone.
DIAGNOSTICS_OWNER_ATTR = "_diagnostics_owner"
DIAGNOSTICS_OWNER = "problems"

_LAZY_BATCH_SIZE = 24
_LAZY_BATCH_GAP_MS = 40
_LAZY_WATCH_INTERVAL_MS = 4000

_ASSETS_ICONS = Path(resource_path("assets/menus"))

#: Icon asset painted for every diagnostic severity.
SEVERITY_ICONS: Dict[ProblemSeverity, str] = {
    ProblemSeverity.ERROR: "problem.png",
    ProblemSeverity.WARNING: "warning.png",
    ProblemSeverity.CHECK: "bug.png",
    ProblemSeverity.TYPO: "spell_check.png",
    ProblemSeverity.INFO: "info.png",
}

#: Icon asset painted for every presentation category.
CATEGORY_ICONS: Dict[str, str] = {
    "syntax": "problem.png",
    "check": "bug.png",
    "name": "problem.png",
    "type": "problem.png",
    "unused": "info.png",
    "style": "warning.png",
    "marker": "warning.png",
}

#: Severity family every category icon belongs to. A category icon is only
#: painted when the diagnostic carries that very severity, so an error never
#: shows up with the spelling or the information icon.
CATEGORY_SEVERITIES: Dict[str, ProblemSeverity] = {
    "syntax": ProblemSeverity.ERROR,
    "check": ProblemSeverity.CHECK,
    "name": ProblemSeverity.ERROR,
    "type": ProblemSeverity.ERROR,
    "unused": ProblemSeverity.INFO,
    "style": ProblemSeverity.WARNING,
    "marker": ProblemSeverity.WARNING,
}
