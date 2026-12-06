"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Placeholder tool windows: Run and Debug and Extensions on the left, Databases, Devices and Tests
on the right, CodePush and Code Quality Insights in the bottom dock. Each opens from its bar
button in the right slot, stays empty, and closes again.
"""

import pytest

from harness import assert_alive, pump

from editor.utils.placeholders.placeholder_panels import (
    PlaceholderDockPanel,
    PlaceholderPanel,
)

pytestmark = [pytest.mark.gui, pytest.mark.e2e]

SIDE_PANELS = [
    ("run_debug", "_toggle_run_debug", "left", "Run and Debug"),
    ("extensions", "_toggle_extensions", "left", "Plugins and Extensions"),
    ("databases", "_toggle_databases", "right", "Databases"),
    ("devices", "_toggle_devices", "right", "Devices and Virtual Machines"),
    ("unit_tests", "_toggle_unit_tests", "right", "Unit Testing"),
]

DOCK_PAGES = [
    ("code_push_window", "_toggle_code_push", "CodePush"),
    ("quality_window", "_toggle_code_quality", "Code Quality Insights"),
]


def _sidebar_button(window, tooltip: str):
    """Return the sidebar or bottom-stripe button carrying *tooltip*.

    Args:
        window: The DreamStudio main window.
        tooltip: Button tooltip from the bar JSON.

    Returns:
        The button widget, or ``None``.
    """
    from PyQt6.QtWidgets import QAbstractButton

    for button in window.findChildren(QAbstractButton):
        if button.toolTip() == tooltip:
            return button
    return None


class TestPlaceholderSidePanels:
    """The five placeholder side panels open on their side and stay empty."""

    @pytest.mark.parametrize("panel_id, toggle, side, tooltip", SIDE_PANELS)
    def test_toggle_opens_panel_on_its_side(
        self, qapp, qa_window, panel_id, toggle, side, tooltip
    ):
        """The bar callback opens the panel in its side stack and closes it again."""
        window = qa_window
        hero = window.hero_window
        api = hero._vertical_menus_api
        manager = hero._left_utils_manager if side == "left" else hero._right_utils_manager

        getattr(window, toggle)()
        pump(qapp, 150)
        assert api.is_active(panel_id), f"{panel_id} did not open"
        widget = api._widgets[panel_id]
        assert isinstance(widget, PlaceholderPanel)
        assert panel_id in manager._panel_ids, f"{panel_id} is not on the {side} side"
        assert widget.title.text() == tooltip

        button = _sidebar_button(window, tooltip)
        assert button is not None, f"no bar button for {tooltip}"
        assert button.isChecked(), f"{tooltip} button does not track its panel"

        getattr(window, toggle)()
        pump(qapp, 150)
        assert not api.is_visible(panel_id), f"{panel_id} did not close"
        assert_alive(qapp, window)

    @pytest.mark.parametrize("panel_id, toggle, side, tooltip", SIDE_PANELS)
    def test_panel_body_is_empty(self, qapp, qa_window, panel_id, toggle, side, tooltip):
        """A placeholder carries no content widgets in its body."""
        widget = qa_window.hero_window._vertical_menus_api._widgets[panel_id]
        assert widget.body is not None
        assert widget.body.children() == []


class TestPlaceholderDockPages:
    """CodePush and Code Quality Insights are pages of the bottom dock."""

    @pytest.mark.parametrize("attr, toggle, title", DOCK_PAGES)
    def test_toggle_shows_and_hides_page(self, qapp, qa_window, attr, toggle, title):
        """The callback shows the dock on its page, and a second call hides it."""
        window = qa_window
        dock = window.hero_window._lower_widget
        page = getattr(dock, attr)
        assert isinstance(page, PlaceholderDockPanel)
        assert page.title.text() == title
        assert page.body.children() == []

        getattr(window, toggle)()
        pump(qapp, 200)
        assert dock.isVisible(), f"dock hidden after {toggle}"
        assert dock._stack.currentWidget() is page

        getattr(window, toggle)()
        pump(qapp, 200)
        assert not dock.isVisible(), f"dock still visible after second {toggle}"

    @pytest.mark.parametrize("attr, toggle, title", DOCK_PAGES)
    def test_close_button_hides_dock(self, qapp, qa_window, attr, toggle, title):
        """The page's close button hides the whole dock."""
        window = qa_window
        dock = window.hero_window._lower_widget
        getattr(window, toggle)()
        pump(qapp, 200)
        assert dock.isVisible()
        getattr(dock, attr).close_btn.click()
        pump(qapp, 150)
        assert not dock.isVisible(), "close button did not hide the dock"

    def test_dock_pages_follow_terminal_and_problems(self, qapp, qa_window):
        """The new pages are appended; terminal and Problems keep indexes 0 and 1."""
        dock = qa_window.hero_window._lower_widget
        assert dock._stack.widget(0) is dock.terminal_window
        assert dock._stack.widget(1) is dock.problems_window
        assert dock._stack.indexOf(dock.code_push_window) >= 2
        assert dock._stack.indexOf(dock.quality_window) >= 2
