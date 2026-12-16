"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Theme-declared chrome styles. A QSS theme may declare ``@chrome-style: classic``
in a comment to switch the IDE chrome to the classic theme of tool-window architecture,
or ``@chrome-style: islands`` for the modern layout drawn as rounded islands on a window frame.
"""

import re
from typing import Iterable

from PyQt6.QtWidgets import QWidget

CHROME_MODERN = "modern"
CHROME_CLASSIC = "classic"
CHROME_ISLANDS = "islands"
CHROME_STYLES = (CHROME_MODERN, CHROME_CLASSIC, CHROME_ISLANDS)

_CHROME_STYLE_PATTERN = re.compile(r"@chrome-style\s*:\s*([A-Za-z_-]+)")


def extract_chrome_style(qss: str) -> str:
    """Return the chrome style a stylesheet declares.

    Args:
        qss: Theme stylesheet text.

    Returns:
        The declared style when it is one of ``CHROME_STYLES``, otherwise ``CHROME_MODERN``.
    """
    match = _CHROME_STYLE_PATTERN.search(qss or "")
    if match is None:
        return CHROME_MODERN
    style = match.group(1).strip().lower()
    return style if style in CHROME_STYLES else CHROME_MODERN


def chrome_targets(window: QWidget) -> Iterable[QWidget]:
    """Yield every chrome widget of *window* that reacts to a chrome style.

    Args:
        window: The DreamStudio main window.

    Returns:
        Iterable of widgets exposing ``set_chrome_style``.
    """
    for name in (
        "title_bar",
        "left_sidebar",
        "right_sidebar",
        "bottom_stripe",
        "hero_window",
    ):
        widget = getattr(window, name, None)
        if widget is not None and hasattr(widget, "set_chrome_style"):
            yield widget


def apply_chrome_style(window: QWidget, style: str) -> None:
    """Switch the chrome of *window* to *style*.

    Args:
        window: The DreamStudio main window.
        style: One of ``CHROME_STYLES``; unknown values fall back to ``CHROME_MODERN``.
    """
    if style not in CHROME_STYLES:
        style = CHROME_MODERN
    for widget in chrome_targets(window):
        try:
            widget.set_chrome_style(style)
        except RuntimeError:
            continue
