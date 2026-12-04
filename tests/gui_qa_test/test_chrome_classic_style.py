"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Classic chrome live tests: every shipped theme declares the classic tool-window layout,
and a stylesheet without the declaration restores the modern one.
"""

import os

import pytest

from harness import assert_alive, click, pump, pump_until

pytestmark = [pytest.mark.gui, pytest.mark.e2e]


def _panels(window) -> list:
    """Return every registered side panel.

    Args:
        window: The DreamStudio main window.

    Returns:
        The ``PanelShell`` instances in registration order.
    """
    return list(window.hero_window._vertical_menus_api._widgets.values())


def _managers(window) -> list:
    """Return both side stacks.

    Args:
        window: The DreamStudio main window.

    Returns:
        The left and right ``UtilityTabManager`` instances.
    """
    hero = window.hero_window
    return [hero._left_utils_manager, hero._right_utils_manager]


def _margins(layout) -> tuple[int, int, int, int]:
    """Return the contents margins of *layout* as a comparable tuple.

    Args:
        layout: Any ``QLayout``.

    Returns:
        ``(left, top, right, bottom)``.
    """
    margins = layout.contentsMargins()
    return (margins.left(), margins.top(), margins.right(), margins.bottom())


class TestChromeStyleDeclaration:
    """The QSS marker decides the chrome style."""

    def test_extract_chrome_style_marker_returns_classic(self):
        """A stylesheet carrying the marker selects the classic chrome."""
        from editor.base.chrome_style import CHROME_CLASSIC, extract_chrome_style

        assert (
            extract_chrome_style("/* @chrome-style: classic */ QWidget {}")
            == CHROME_CLASSIC
        )

    def test_extract_chrome_style_missing_or_unknown_returns_modern(self):
        """No marker, or an unknown value, keeps the modern chrome."""
        from editor.base.chrome_style import CHROME_MODERN, extract_chrome_style

        assert extract_chrome_style("QWidget { color: red; }") == CHROME_MODERN
        assert extract_chrome_style("/* @chrome-style: retro */") == CHROME_MODERN
        assert extract_chrome_style("") == CHROME_MODERN

    def test_dark_theme_declares_classic_chrome(self):
        """The shipped dark theme opts into the classic chrome."""
        from editor.base.chrome_style import CHROME_CLASSIC, extract_chrome_style
        from editor.utils.resource_path import resource_path

        with open(resource_path("editor/qss/dark.qss"), encoding="utf-8") as fh:
            assert extract_chrome_style(fh.read()) == CHROME_CLASSIC


class TestClassicChromeLayout:
    """The dark theme lays the window out as classic tool windows."""

    def test_dark_window_uses_classic_chrome(self, qapp, qa_window):
        """The window built with the dark theme reports the classic chrome."""
        assert qa_window.chrome_style == "classic"

    def test_side_stripes_show_captions(self, qapp, qa_window):
        """Side stripes switch to captioned stripe buttons with the right rotation."""
        from editor.widgets.QStripeButton import STRIPE_LEFT, STRIPE_RIGHT

        for sidebar, mode in (
            (qa_window.left_sidebar, STRIPE_LEFT),
            (qa_window.right_sidebar, STRIPE_RIGHT),
        ):
            assert sidebar.width() == sidebar.CLASSIC_WIDTH
            visible = [
                btn
                for btn in sidebar.stripe_buttons
                if btn.parent() is sidebar and btn.isVisibleTo(sidebar)
            ]
            assert visible, "classic stripe has no buttons"
            for btn in visible:
                assert btn.stripe_mode == mode
                assert btn.label, f"stripe button '{btn.toolTip()}' has no caption"
                assert btn.height() >= btn.stripe_length()

    def test_bottom_tool_windows_move_to_bottom_stripe(self, qapp, qa_window):
        """The lower left-stripe buttons themselves move to the bottom stripe, in slot order."""
        stripe = qa_window.bottom_stripe
        left = qa_window.left_sidebar
        assert (
            stripe.isVisible()
        ), "bottom tool-window stripe hidden in the classic chrome"
        labels = [btn.label for btn in stripe.buttons()]
        assert labels == [
            "Terminal",
            "Problems",
            "Python Console",
            "Quality",
            "CodePush",
            "Settings",
            "Event Log",
        ]

        moved = [btn for btn in left.stripe_buttons if btn.classic_stripe == "bottom"]
        assert {btn.label for btn in moved} == {
            "Terminal",
            "Python Console",
            "Quality",
            "CodePush",
            "Settings",
        }
        for btn in moved:
            assert btn.parent() is stripe, f"'{btn.label}' was duplicated, not moved"
            assert btn.isVisibleTo(stripe)
            assert left.sidebar_layout.indexOf(btn) == -1

    def test_moved_terminal_button_tracks_dock(self, qapp, qa_window):
        """The moved Terminal button keeps its tooltip and mirrors the terminal dock."""
        from harness import find_button

        button = find_button(qa_window, "Toggle Terminal")
        assert button is not None and button.parent() is qa_window.bottom_stripe
        dock = qa_window.hero_window._lower_widget

        click(qapp, button)
        assert pump_until(qapp, lambda: dock.isVisible(), 2000)
        assert pump_until(qapp, button.isChecked, 2000)
        click(qapp, button)
        assert pump_until(qapp, lambda: not dock.isVisible(), 2000)
        assert pump_until(qapp, lambda: not button.isChecked(), 2000)

    def test_side_stacks_hide_panel_tabs(self, qapp, qa_window):
        """Tool windows are switched from the stripes, so the panel tab rows are hidden."""
        for manager in _managers(qa_window):
            assert not manager._tab_bar.isVisibleTo(manager)
            assert manager._tab_bar.count() > 0, "tabs must still drive the stack"

    def test_panels_use_tool_window_headers(self, qapp, qa_window):
        """Every panel shows a compact header with a hide button."""
        for panel in _panels(qa_window):
            assert panel.chrome_style == "classic"
            assert panel._header.height() == panel.CLASSIC_HEADER_HEIGHT
            assert panel.close_btn.toolTip() == "Hide"

    def test_editor_tabs_use_thick_underline(self, qapp, qa_window):
        """Editor tabs paint the classic full-width underline."""
        tabs = qa_window.tab_editors.tabBar()
        assert tabs._underline_width == tabs.CLASSIC_UNDERLINE_WIDTH

    def test_bottom_stripe_tracks_terminal_dock(self, qapp, qa_window):
        """The Terminal stripe button is checked exactly while the terminal page is open."""
        stripe = qa_window.bottom_stripe
        button = next(btn for btn in stripe.buttons() if btn.label == "Terminal")
        dock = qa_window.hero_window._lower_widget

        click(qapp, button)
        assert pump_until(qapp, lambda: dock.isVisible(), 2000)
        assert pump_until(
            qapp, button.isChecked, 2000
        ), "button not checked with the dock open"

        click(qapp, button)
        assert pump_until(qapp, lambda: not dock.isVisible(), 2000)
        assert pump_until(qapp, lambda: not button.isChecked(), 2000)
        assert_alive(qapp, qa_window)

    def test_right_stripe_tracks_open_panel(self, qapp, qa_window):
        """A right stripe button follows the visibility of its panel."""
        api = qa_window.hero_window._vertical_menus_api
        button = next(
            btn for btn in qa_window.right_sidebar.stripe_buttons if btn.label == "TODO"
        )
        was_visible = api.is_visible("todo_search")

        qa_window._toggle_todo_search()
        pump(qapp, 50)
        assert button.isChecked() == api.is_visible("todo_search")
        assert api.is_visible("todo_search") != was_visible

        qa_window._toggle_todo_search()
        pump(qapp, 50)
        assert button.isChecked() == api.is_visible("todo_search") == was_visible


class TestModernChromeRestore:
    """Switching to a theme without the marker restores the modern layout."""

    def test_unmarked_theme_restores_modern_chrome(self, qapp, qa_window):
        """Every classic change is undone by a stylesheet without the marker and re-applied by dark.

        Every shipped theme is classic, so the modern stylesheet is the light theme with its
        ``@chrome-style`` marker removed, as a user-provided stylesheet would be.
        """
        from editor.widgets.QStripeButton import STRIPE_ICON

        explorer = qa_window.hero_window._vertical_menus_api._widgets[
            "solution_explorer"
        ]
        classic_margins = _margins(explorer._frame_layout)

        modern_qss = _theme_qss("light").replace("@chrome-style: classic", "")
        qa_window._apply_theme_content(modern_qss)
        pump(qapp, 50)
        assert qa_window.chrome_style == "modern"
        assert not qa_window.bottom_stripe.isVisible()
        assert qa_window.left_sidebar.width() == qa_window.left_sidebar.MODERN_WIDTH
        left = qa_window.left_sidebar
        for btn in left.stripe_buttons:
            assert btn.stripe_mode == STRIPE_ICON
            assert btn.parent() is left
            assert btn.isVisibleTo(left)
        ordered = [
            left.sidebar_layout.itemAt(i).widget()
            for i in range(left.sidebar_layout.count())
            if left.sidebar_layout.itemAt(i).widget() is not None
        ]
        assert (
            ordered == left.stripe_buttons
        ), "buttons not returned to their declared order"
        for manager in _managers(qa_window):
            assert manager._tab_bar.isVisibleTo(manager)
        for panel in _panels(qa_window):
            assert panel.chrome_style == "modern"
            assert panel.close_btn.toolTip() == "Close Panel"
        assert _margins(explorer._frame_layout) == explorer._modern_layout[0]
        assert qa_window.tab_editors.tabBar()._underline_width == 0

        qa_window._set_theme_dark()
        pump(qapp, 50)
        assert qa_window.chrome_style == "classic"
        assert qa_window.bottom_stripe.isVisible()
        assert _margins(explorer._frame_layout) == classic_margins
        assert_alive(qapp, qa_window)


class TestDarkSyntaxPalette:
    """The dark syntax palette keeps every token category visible."""

    _DISTINCT_KEYS = (
        "KEYWORD_COLOR",
        "BUILTIN_COLOR",
        "DEFINITION_COLOR",
        "CLASS_COLOR",
        "STRING_COLOR",
        "NUMBER_COLOR",
        "COMMENT_COLOR",
        "DECORATOR_COLOR",
        "ADDITIONAL_COLOR",
        "VARIABLE_COLOR",
        "IMPORT_COLOR",
        "EXCEPTION_COLOR",
        "BRACKET_COLOR",
        "BRACKET2_COLOR",
        "BRACKET3_COLOR",
    )

    def test_token_categories_differ_from_editor_text(self):
        """No highlighted category may collapse into the plain editor text colour."""
        from editor.Ironica.retheme import editor_colors, theme_palette

        palette = theme_palette("dark")
        text = editor_colors("dark")["fg"].name().upper()
        for key in self._DISTINCT_KEYS:
            assert palette[key].upper() != text, f"{key} renders as plain text"

    def test_token_categories_are_distinct(self):
        """Each highlighted category has its own colour."""
        from editor.Ironica.retheme import theme_palette

        palette = theme_palette("dark")
        colours = [palette[key].upper() for key in self._DISTINCT_KEYS]
        assert len(set(colours)) == len(colours), "two token categories share a colour"


SHIPPED_THEMES = (
    "acrylic",
    "dark",
    "dark_hc",
    "davy",
    "light",
    "light_hc",
    "material_dark",
    "material_light",
    "monokai",
    "moses",
    "solarized_dark",
    "solarized_light",
)


def _theme_qss(name: str) -> str:
    """Return the stylesheet text of a shipped theme.

    Args:
        name: Theme name.

    Returns:
        The QSS source.
    """
    from editor.utils.resource_path import resource_path

    with open(resource_path(f"editor/qss/{name}.qss"), encoding="utf-8") as fh:
        return fh.read()


def _structure(qss: str) -> list[str]:
    """Return the stylesheet with comments dropped and every colour value masked.

    Args:
        qss: Stylesheet source.

    Returns:
        Non-empty lines of the colour-free stylesheet.
    """
    import re

    text = re.sub(r"/\*.*?\*/", "", qss, flags=re.S)
    text = re.sub(r"#[0-9A-Fa-f]{6}\b|rgba\([^)]*\)", "<colour>", text)
    return [line for line in text.splitlines() if line.strip()]


class TestAllThemesClassic:
    """Every shipped theme follows the classic standard set by the dark theme."""

    @pytest.mark.parametrize("name", SHIPPED_THEMES)
    def test_theme_declares_classic_chrome(self, name):
        """Each theme opts into the classic tool-window chrome."""
        from editor.base.chrome_style import CHROME_CLASSIC, extract_chrome_style

        assert extract_chrome_style(_theme_qss(name)) == CHROME_CLASSIC

    @pytest.mark.parametrize("name", SHIPPED_THEMES)
    def test_theme_shares_dark_structure(self, name):
        """Each theme has exactly the dark theme's rules; only colours differ."""
        assert _structure(_theme_qss(name)) == _structure(_theme_qss("dark"))

    @pytest.mark.parametrize("name", SHIPPED_THEMES)
    def test_theme_syntax_never_renders_as_plain_text(self, name):
        """No token category of any theme collapses into the editor text colour."""
        from editor.Ironica.retheme import editor_colors, theme_palette

        palette = theme_palette(name)
        text = editor_colors(name)["fg"].name().upper()
        for key in TestDarkSyntaxPalette._DISTINCT_KEYS:
            assert palette[key].upper() != text, f"{name}: {key} renders as plain text"

    @pytest.mark.parametrize("name", SHIPPED_THEMES)
    def test_theme_core_syntax_categories_are_distinct(self, name):
        """Keywords, strings, numbers, comments and definitions stay distinguishable."""
        from editor.Ironica.retheme import theme_palette

        palette = theme_palette(name)
        core = (
            "KEYWORD_COLOR",
            "STRING_COLOR",
            "NUMBER_COLOR",
            "COMMENT_COLOR",
            "DEFINITION_COLOR",
        )
        colours = [palette[key].upper() for key in core]
        assert len(set(colours)) == len(
            colours
        ), f"{name}: core categories share a colour"

    def test_removed_themes_are_gone(self):
        """The retired coffee and Tokyo Night themes left no stylesheet or palette behind."""
        from editor.utils.resource_path import resource_path

        for name in ("coffee_dark", "coffee_light", "tokyonight"):
            assert not os.path.exists(resource_path(f"editor/qss/{name}.qss"))
            assert not os.path.exists(
                resource_path(f"editor/Ironica/themes/{name}.json")
            )
