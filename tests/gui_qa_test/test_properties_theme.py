"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Regression tests for the Properties window theme awareness: the panel used to
hard-code dark hex colours, so it stayed dark (and unreadable) after the IDE
switched to the Light theme.
"""

from __future__ import annotations

import pytest
from harness import pump

pytestmark = [pytest.mark.gui, pytest.mark.e2e]

LEGACY_COLORS = (
    "#F1F1F1",
    "#2D2D30",
    "#333337",
    "#3F3F46",
    "#1F1F1F",
    "#3E3E42",
    "#007ACC",
)


def _luminance(color: str) -> float:
    """Return the WCAG relative luminance of a ``#RRGGBB`` colour.

    Args:
        color: Hex colour string.

    Returns:
        The relative luminance between 0.0 and 1.0.
    """
    raw = color.lstrip("#")
    channels = [int(raw[index : index + 2], 16) / 255.0 for index in (0, 2, 4)]
    linear = [
        value / 12.92 if value <= 0.03928 else ((value + 0.055) / 1.055) ** 2.4
        for value in channels
    ]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def _contrast_ratio(first: str, second: str) -> float:
    """Return the contrast ratio between two ``#RRGGBB`` colours.

    Args:
        first: First hex colour.
        second: Second hex colour.

    Returns:
        The WCAG contrast ratio between the two colours.
    """
    high = max(_luminance(first), _luminance(second))
    low = min(_luminance(first), _luminance(second))
    return (high + 0.05) / (low + 0.05)


def _panel(window):
    """Return the Properties panel of the live window.

    Args:
        window: The DreamStudio main window.

    Returns:
        The ``PropertiesExplorer`` instance.
    """
    return window.hero_window._properties_explorer


def _sheets(panel) -> list[str]:
    """Return every stylesheet painted by the Properties window.

    Args:
        panel: The ``PropertiesExplorer`` instance.

    Returns:
        List of stylesheet strings.
    """
    sheets = [panel.config_grid.styleSheet(), panel.file_grid.styleSheet()]
    for combo in (
        panel.file_grid.combo_lang,
        panel.file_grid.combo_ext,
        panel.file_grid.combo_editable,
    ):
        sheets.append(combo.styleSheet())
    return sheets


class TestPropertiesThemeAwareness:
    """The Properties window must paint itself from the active IDE theme."""

    def test_panel_has_no_hard_coded_legacy_colours(self, qapp, qa_window):
        """The Properties window must not keep the old baked-in dark palette."""
        panel = _panel(qa_window)
        for sheet in _sheets(panel):
            for legacy in LEGACY_COLORS:
                assert (
                    legacy not in sheet.upper()
                ), f"Properties window still hard-codes {legacy}: {sheet}"

    def test_panel_follows_the_light_theme(self, qapp, qa_window):
        """Switching to the Light theme must recolour the Properties window."""
        window = qa_window
        panel = _panel(window)

        window._set_theme_by_name("light")
        pump(qapp, 150)

        assert panel.config_grid._theme.fg.lower() == window._qss_fg.lower()
        assert panel.config_grid._theme.bg.lower() == window._qss_bg.lower()
        assert panel.config_grid._theme.sel.lower() == window._qss_sel.lower()

        grid_sheet = panel.config_grid.styleSheet().lower()
        assert (
            window._qss_fg.lower() in grid_sheet
        ), f"grid text colour did not follow the theme: {grid_sheet}"
        assert (
            window._qss_sel.lower() in grid_sheet
        ), f"grid selection colour did not follow the theme: {grid_sheet}"

        combo_sheet = panel.file_grid.combo_lang.styleSheet().lower()
        assert (
            window._qss_fg.lower() in combo_sheet
        ), f"combo text colour did not follow the theme: {combo_sheet}"

    def test_panel_text_stays_readable_in_both_themes(self, qapp, qa_window):
        """The Properties text must contrast with the panel in both themes."""
        window = qa_window
        panel = _panel(window)

        for theme in ("dark", "light"):
            window._set_theme_by_name(theme)
            pump(qapp, 150)

            foreground = panel.config_grid._theme.fg
            background = panel.config_grid._theme.bg
            ratio = _contrast_ratio(foreground, background)
            assert ratio >= 4.5, (
                f"Properties text is unreadable in the {theme} theme "
                f"(contrast {ratio:.2f} between {foreground} and {background})"
            )

    def test_panel_returns_to_the_dark_theme(self, qapp, qa_window):
        """Switching back to the Dark theme must restore the dark palette."""
        window = qa_window
        panel = _panel(window)

        window._set_theme_by_name("light")
        pump(qapp, 120)
        window._set_theme_by_name("dark")
        pump(qapp, 120)

        assert panel.config_grid._theme.fg.lower() == window._qss_fg.lower()
        assert window._qss_fg.lower() in panel.config_grid.styleSheet().lower()

    def test_category_headers_do_not_force_white_text(self, qapp, qa_window):
        """Category headers must inherit the theme colour, not force white."""
        from PyQt6.QtCore import Qt

        window = qa_window
        panel = _panel(window)

        window._set_theme_by_name("light")
        pump(qapp, 120)

        for category in (
            panel.file_grid.cat_file,
            panel.file_grid.cat_config,
            panel.file_grid.cat_metrics,
        ):
            brush = category.foreground(0)
            assert (
                brush.style() == Qt.BrushStyle.NoBrush
            ), "category header still forces a hard-coded foreground colour"


class TestPropertiesGridSeparators:
    """The Project Metadata grid must not draw separator lines."""

    def test_metadata_options_have_no_separator_lines(self, qapp):
        """No horizontal rule is painted between the Project Metadata options."""
        from editor.utils.properties.properties_dialog import SolutionPropertiesGrid

        grid = SolutionPropertiesGrid()
        grid.setMinimumHeight(320)
        grid.resize(420, 320)
        grid.show()
        pump(qapp, 120)

        image = grid.grab().toImage()
        background = image.pixelColor(grid.width() - 5, grid.height() - 5)

        # Column 1 holds the values; its right edge is empty for every
        # metadata option, so a painted pixel there is a separator line.
        probe_x = grid.columnViewportPosition(1) + grid.columnWidth(1) - 3
        # The category header keeps its own background; start right below it
        # so only the option rows are inspected.
        first_row = grid.visualItemRect(grid.cat_meta).bottom() + 1

        separators = [
            y
            for y in range(first_row, grid.height())
            if image.pixelColor(probe_x, y) != background
        ]

        assert (
            not separators
        ), f"the Project Metadata grid still paints separator lines: {separators}"

        grid.close()
        grid.deleteLater()


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
