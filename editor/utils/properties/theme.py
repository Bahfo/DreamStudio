"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Theme-aware colour resolution for the Properties window widgets.
"""

from editor import *


class PropertiesTheme:
    """Resolve the colours the Properties window needs from the active theme.

    The Properties window used to hard-code dark hex values, which left it
    unreadable as soon as the IDE switched to a light theme. The IDE already
    hands every panel the active background / foreground / selection colours
    through ``UtilityTabManager.set_theme``; this helper turns those three
    tokens into the additional shades the window requires.

    Attributes:
        bg: Panel background colour.
        fg: Panel foreground (text) colour.
        sel: Selection background colour.
    """

    DEFAULT_BG = "#2B2D30"
    DEFAULT_FG = "#D1D3D9"
    DEFAULT_SEL = "#233558"

    def __init__(self, bg: str = "", fg: str = "", sel: str = "") -> None:
        """Bind the theme tokens used to paint the Properties window.

        Args:
            bg: Theme background colour.
            fg: Theme foreground colour.
            sel: Theme selection colour.
        """
        self.bg = self._normalize(bg, self.DEFAULT_BG)
        self.fg = self._normalize(fg, self.DEFAULT_FG)
        self.sel = self._normalize(sel, self.DEFAULT_SEL)

    @staticmethod
    def _normalize(value: object, fallback: str) -> str:
        """Return *value* as a hex colour, falling back when it is invalid.

        Args:
            value: Candidate colour string.
            fallback: Colour used when *value* cannot be parsed.

        Returns:
            A normalised ``#RRGGBB`` colour string.
        """
        color = QColor(value) if isinstance(value, str) else QColor()
        return color.name() if color.isValid() else fallback

    @property
    def is_dark(self) -> bool:
        """Return ``True`` when the active theme is a dark theme."""
        return QColor(self.bg).lightness() < 128

    @property
    def tokens(self) -> tuple[str, str, str]:
        """Return the raw ``(bg, fg, sel)`` tokens of the active theme."""
        return (self.bg, self.fg, self.sel)

    @staticmethod
    def _blend(first: str, second: str, percent: int) -> str:
        """Blend *first* into *second* keeping *percent* of *first*.

        Args:
            first: Colour taken from the mix.
            second: Colour the first colour is blended into.
            percent: Percentage of *first* kept in the result.

        Returns:
            The blended colour as a hex string.
        """
        source = QColor(first)
        target = QColor(second)
        if not source.isValid() or not target.isValid():
            return first
        weight = max(0, min(100, percent))
        return QColor(
            (source.red() * weight + target.red() * (100 - weight)) // 100,
            (source.green() * weight + target.green() * (100 - weight)) // 100,
            (source.blue() * weight + target.blue() * (100 - weight)) // 100,
        ).name()

    @property
    def surface(self) -> str:
        """Return the background colour used by inline editors and combos."""
        if self.is_dark:
            return self._blend("#FFFFFF", self.bg, 12)
        return self._blend("#FFFFFF", self.bg, 72)

    @property
    def border(self) -> str:
        """Return the border colour used by inline editors and combos."""
        if self.is_dark:
            return self._blend("#FFFFFF", self.bg, 24)
        return self._blend("#000000", self.bg, 16)

    @property
    def hover(self) -> str:
        """Return the hover tint used by tree rows."""
        if self.is_dark:
            return self._blend("#FFFFFF", self.bg, 10)
        return self._blend("#000000", self.bg, 6)

    @property
    def muted(self) -> str:
        """Return the secondary text colour blended toward the background."""
        return self._blend(self.fg, self.bg, 64)
