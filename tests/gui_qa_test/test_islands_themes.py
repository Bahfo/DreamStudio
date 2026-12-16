"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Islands themes tests: the islands_dark and islands_light stylesheets and palettes, the rounded
island corner pieces, their registration in every theme picker, and the live window switching
between the islands chrome and the classic one.
"""

import json
import re

import pytest
from PyQt6.QtCore import QPoint
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import QVBoxLayout, QWidget

from harness import assert_alive, pump

pytestmark = [pytest.mark.gui]

ISLANDS_THEMES = ("islands_dark", "islands_light")

# Mirrors TestDarkSyntaxPalette._DISTINCT_KEYS: every highlighted category needs its own colour.
DISTINCT_KEYS = (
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

FRAME_SELECTORS = (
    r"DreamStudioTitleBar,\s*QWidget#DreamStudioTitleBar",
    r"VerticalSidebar,\s*QFrame#VerticalSidebar",
    r"OptionsMenu,\s*QFrame#OptionsMenu",
    r"QFrame#StatusBar",
    r"WorkspaceContainer,\s*QSplitter#WorkspaceSplitter",
)

ISLAND_SELECTORS = (
    r"QMainWindow,\s*QWidget",
    r"UtilityTabManager",
    r"QStackedWidget#UtilityStack,\s*QWidget#CodeEditor",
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


def _theme_json(name: str) -> dict:
    """Return the syntax palette document of a shipped theme.

    Args:
        name: Theme name.

    Returns:
        The parsed JSON document.
    """
    from editor.utils.resource_path import resource_path

    with open(resource_path(f"editor/Ironica/themes/{name}.json"), encoding="utf-8") as fh:
        return json.load(fh)


def _structure(qss: str) -> list[str]:
    """Return the stylesheet with comments dropped and every colour value masked.

    Args:
        qss: Stylesheet source.

    Returns:
        Non-empty lines of the colour-free stylesheet.
    """
    text = re.sub(r"/\*.*?\*/", "", qss, flags=re.S)
    text = re.sub(r"#[0-9A-Fa-f]{6}\b|rgba\([^)]*\)", "<colour>", text)
    return [line for line in text.splitlines() if line.strip()]


def _rule_colour(qss: str, selector_re: str, prop: str = "background-color") -> str:
    """Return a colour property of the first rule matching *selector_re*, upper-cased.

    Args:
        qss: Stylesheet source.
        selector_re: Regular expression for the selector right before ``{``.
        prop: Property to read.

    Returns:
        The colour value, or ``""`` when absent.
    """
    from editor.utils.theme import extract_rule_value

    return extract_rule_value(qss, selector_re, prop).upper()


def _contrast(first: str, second: str) -> float:
    """Return the WCAG contrast ratio of two hex colours.

    Args:
        first: Hex colour.
        second: Hex colour.

    Returns:
        The contrast ratio (1.0 to 21.0).
    """

    def luminance(hex_colour: str) -> float:
        colour = QColor(hex_colour)
        channels = []
        for value in (colour.red(), colour.green(), colour.blue()):
            srgb = value / 255.0
            channels.append(srgb / 12.92 if srgb <= 0.03928 else ((srgb + 0.055) / 1.055) ** 2.4)
        return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]

    a, b = luminance(first), luminance(second)
    return (max(a, b) + 0.05) / (min(a, b) + 0.05)


class TestIslandsStylesheets:
    """Both islands stylesheets declare the islands chrome and keep the shared structure."""

    @pytest.mark.parametrize("name", ISLANDS_THEMES)
    def test_theme_declares_islands_chrome(self, name):
        """Each islands theme opts into the islands chrome."""
        from editor.base.chrome_style import CHROME_ISLANDS, extract_chrome_style

        assert extract_chrome_style(_theme_qss(name)) == CHROME_ISLANDS

    @pytest.mark.parametrize("name", ISLANDS_THEMES)
    def test_theme_extends_dark_structure_with_islands_block(self, name):
        """The stylesheet is dark.qss rule for rule, followed only by the islands rules."""
        dark = _structure(_theme_qss("dark"))
        islands = _structure(_theme_qss(name))
        assert islands[: len(dark)] == dark
        tail = "\n".join(islands[len(dark) :])
        selectors = {re.sub(r"\s+", "", raw) for raw in re.findall(r"([^{}]+?)\s*\{", tail)}
        allowed = {
            "WorkspaceContainer,QSplitter#WorkspaceSplitter",
            "QSplitter#WorkspaceSplitter::handle",
            "QSplitter#WorkspaceSplitter::handle:horizontal",
            "QSplitter#WorkspaceSplitter::handle:vertical",
            "IslandCorner",
        }
        assert selectors and selectors <= allowed, f"unexpected islands rules: {selectors - allowed}"

    @pytest.mark.parametrize("name", ISLANDS_THEMES)
    def test_frame_surfaces_share_one_colour(self, name):
        """Title bar, options bar, side stripes, status bar and workspace gaps paint the frame."""
        qss = _theme_qss(name)
        frame = _rule_colour(qss, r"IslandCorner", "qproperty-frame_color")
        assert QColor(frame).isValid()
        for selector in FRAME_SELECTORS:
            assert _rule_colour(qss, selector) == frame, selector

    @pytest.mark.parametrize("name", ISLANDS_THEMES)
    def test_islands_stand_out_from_the_frame(self, name):
        """Panels and the editor use one island colour with at least 1.2:1 contrast to the frame."""
        qss = _theme_qss(name)
        frame = _rule_colour(qss, r"IslandCorner", "qproperty-frame_color")
        island = _rule_colour(qss, ISLAND_SELECTORS[0])
        for selector in ISLAND_SELECTORS:
            assert _rule_colour(qss, selector) == island, selector
        assert _contrast(frame, island) >= 1.2

    @pytest.mark.parametrize("name", ISLANDS_THEMES)
    def test_theme_tokens_resolve(self, name):
        """The window token selectors and a positive corner radius are present."""
        from editor.utils.theme import extract_rule_value

        qss = _theme_qss(name)
        assert _rule_colour(qss, r"QMainWindow,\s*QWidget", "color")
        assert _rule_colour(qss, r"UtilityTabBar::tab:selected")
        assert int(extract_rule_value(qss, r"IslandCorner", "qproperty-radius")) > 0

    def test_dark_and_light_modes(self):
        """islands_dark resolves to a dark window and islands_light to a light one."""
        modes = {}
        for name in ISLANDS_THEMES:
            background = _rule_colour(_theme_qss(name), r"QMainWindow,\s*QWidget")
            modes[name] = "dark" if QColor(background).lightness() < 128 else "light"
        assert modes == {"islands_dark": "dark", "islands_light": "light"}


class TestIslandsPalettes:
    """Both islands syntax palettes keep every token category visible and distinct."""

    @pytest.mark.parametrize("name", ISLANDS_THEMES)
    def test_palette_names_the_theme(self, name):
        """The palette document is named after its theme."""
        document = _theme_json(name)
        assert document["theme"] == name
        assert document["name"] == name.replace("_", " ").title()

    @pytest.mark.parametrize("name", ISLANDS_THEMES)
    def test_palette_covers_every_dark_key(self, name):
        """Every key of the reference dark palette has a valid colour."""
        from editor.Ironica.retheme import theme_palette

        palette = theme_palette(name)
        missing = set(theme_palette("dark")) - set(palette)
        assert not missing, f"{name}: missing {sorted(missing)}"

    @pytest.mark.parametrize("name", ISLANDS_THEMES)
    def test_token_categories_differ_from_editor_text(self, name):
        """No highlighted category collapses into the plain editor text colour."""
        from editor.Ironica.retheme import editor_colors, theme_palette

        palette = theme_palette(name)
        text = editor_colors(name)["fg"].name().upper()
        for key in DISTINCT_KEYS:
            assert palette[key].upper() != text, f"{name}: {key} renders as plain text"

    @pytest.mark.parametrize("name", ISLANDS_THEMES)
    def test_token_categories_are_distinct(self, name):
        """Each highlighted category has its own colour."""
        from editor.Ironica.retheme import theme_palette

        palette = theme_palette(name)
        colours = [palette[key].upper() for key in DISTINCT_KEYS]
        assert len(set(colours)) == len(colours), f"{name}: two token categories share a colour"

    @pytest.mark.parametrize("name", ISLANDS_THEMES)
    def test_core_tokens_are_readable_on_the_editor(self, name):
        """Keywords, strings, numbers, definitions and comments reach 3:1 on the editor."""
        from editor.Ironica.retheme import editor_colors, theme_palette

        palette = theme_palette(name)
        background = editor_colors(name)["bg"].name()
        for key in ("KEYWORD_COLOR", "STRING_COLOR", "NUMBER_COLOR", "DEFINITION_COLOR", "COMMENT_COLOR"):
            assert _contrast(palette[key], background) >= 3.0, f"{name}: {key} too faint"


class TestIslandsRegistration:
    """Both themes are reachable from every theme picker."""

    @pytest.mark.parametrize("name", ISLANDS_THEMES)
    def test_view_menu_lists_theme(self, name):
        """View › Themes offers the theme."""
        from editor.utils.resource_path import resource_path

        with open(resource_path("editor/base/json/menus.json"), encoding="utf-8") as fh:
            assert f'"_set_theme_{name}"' in fh.read()

    @pytest.mark.parametrize("name", ISLANDS_THEMES)
    def test_command_palette_lists_theme(self, name):
        """The command palette offers the theme."""
        from editor.utils.resource_path import resource_path

        path = resource_path("editor/utils/tools/json/commands_list.json")
        with open(path, encoding="utf-8") as fh:
            assert f'"_set_theme_{name}"' in fh.read()

    @pytest.mark.parametrize("name", ISLANDS_THEMES)
    def test_settings_panel_lists_theme(self, name):
        """The settings panel theme list offers the theme."""
        from editor.utils.tools.settings_dialog import THEMES

        assert name in dict(THEMES)

    @pytest.mark.parametrize("name", ISLANDS_THEMES)
    def test_editor_api_exposes_setter(self, name):
        """The menu and palette action exists on the window API."""
        from editor.api.editor_api import EditorAPI

        assert callable(getattr(EditorAPI, f"_set_theme_{name}", None))


class TestIslandCorners:
    """The corner pieces round an island and follow it."""

    def _host(self, qapp):
        """Return a shown host widget with one filling child and its decorator.

        Args:
            qapp: Live QApplication instance.

        Returns:
            ``(host, decorator)``.
        """
        from editor.base.islands import IslandDecorator

        host = QWidget()
        host.setStyleSheet("QWidget { background-color: #FFFFFF; }")
        layout = QVBoxLayout(host)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(QWidget(host))
        host.resize(200, 120)
        decorator = IslandDecorator(host)
        decorator.add_island(host)
        host.show()
        pump(qapp, 30)
        return host, decorator

    def test_pieces_hidden_until_enabled(self, qapp):
        """A decorated island shows no corner pieces while the decorator is off."""
        host, decorator = self._host(qapp)
        pieces = decorator.pieces(host)
        assert len(pieces) == 4
        assert not any(piece.isVisible() for piece in pieces)
        decorator.set_enabled(True)
        assert all(piece.isVisible() for piece in pieces)
        decorator.set_enabled(False)
        assert not any(piece.isVisible() for piece in pieces)
        host.close()

    def test_pieces_sit_on_the_corners_and_follow_resizes(self, qapp):
        """Each piece covers its corner, also after the island is resized."""
        host, decorator = self._host(qapp)
        decorator.set_enabled(True)
        host.resize(260, 180)
        pump(qapp, 30)
        corners = {piece.corner: piece.geometry() for piece in decorator.pieces(host)}
        radius = decorator.pieces(host)[0].radius
        assert corners["top_left"].topLeft() == QPoint(0, 0)
        assert corners["top_right"].topLeft() == QPoint(260 - radius, 0)
        assert corners["bottom_left"].topLeft() == QPoint(0, 180 - radius)
        assert corners["bottom_right"].topLeft() == QPoint(260 - radius, 180 - radius)
        host.close()

    def test_pieces_stay_above_children_added_later(self, qapp):
        """A child added after decoration does not cover the corners."""
        host, decorator = self._host(qapp)
        decorator.set_enabled(True)
        late = QWidget(host)
        late.setGeometry(host.rect())
        late.show()
        pump(qapp, 30)
        stacking = [child for child in host.children() if isinstance(child, QWidget)]
        for piece in decorator.pieces(host):
            assert stacking.index(piece) > stacking.index(late)
        host.close()

    def test_corner_paints_frame_outside_the_arc_only(self, qapp):
        """The outer corner pixel takes the frame colour while the island interior is untouched."""
        host, decorator = self._host(qapp)
        decorator.set_enabled(True)
        for piece in decorator.pieces(host):
            piece.frame_color = QColor("#123456")
        pump(qapp, 30)
        image = host.grab().toImage()
        assert image.pixelColor(0, 0).name().upper() == "#123456"
        assert image.pixelColor(host.width() - 1, host.height() - 1).name().upper() == "#123456"
        assert image.pixelColor(host.width() // 2, host.height() // 2).name().upper() == "#FFFFFF"
        host.close()


class TestIslandsLiveWindow:
    """The live window switches into the islands chrome and back to the classic one."""

    def test_islands_dark_applies_islands_chrome(self, qapp, qa_window):
        """Islands Dark rounds every visible island and opens frame gaps between them."""
        hero = qa_window.hero_window
        qa_window._set_theme_islands_dark()
        pump(qapp, 80)

        assert qa_window.chrome_style == "islands"
        assert not qa_window.bottom_stripe.isVisible()
        assert qa_window.left_sidebar.width() == qa_window.left_sidebar.MODERN_WIDTH
        assert qa_window.title_bar._flat_fill
        assert hero._top_horizontal_splitter.handleWidth() == 6
        assert hero._main_vertical_splitter.handleWidth() == 6
        margins = hero._base_layout.contentsMargins()
        assert (margins.left(), margins.top(), margins.right(), margins.bottom()) == (hero.ISLAND_MARGINS)
        frame = QColor(_rule_colour(_theme_qss("islands_dark"), r"IslandCorner", "qproperty-frame_color"))
        for island in hero._islands.islands():
            for piece in hero._islands.pieces(island):
                assert piece.isVisibleTo(island)
                assert piece.frame_color == frame
        assert_alive(qapp, qa_window)

    def test_switching_back_to_classic_removes_islands(self, qapp, qa_window):
        """Returning to Dark hides every corner piece and closes the gaps."""
        hero = qa_window.hero_window
        qa_window._set_theme_islands_light()
        pump(qapp, 50)
        assert qa_window.chrome_style == "islands"
        assert qa_window.current_theme == "light"

        qa_window._set_theme_dark()
        pump(qapp, 80)
        assert qa_window.chrome_style == "classic"
        assert qa_window.bottom_stripe.isVisible()
        assert hero._top_horizontal_splitter.handleWidth() == 1
        margins = hero._base_layout.contentsMargins()
        assert (margins.left(), margins.top(), margins.right(), margins.bottom()) == (0, 0, 0, 0)
        for island in hero._islands.islands():
            assert not any(piece.isVisibleTo(island) for piece in hero._islands.pieces(island))
        assert_alive(qapp, qa_window)


class TestWidgetsFollowTheme:
    """Buttons and panels that used to keep fixed colours now take them from the active theme."""

    def test_panel_added_after_theme_receives_it(self, qapp):
        """A side panel added to a stack after a theme change still gets that theme."""
        from editor.utils.utils_tabmanager import UtilityTabManager

        class _Panel(QWidget):
            def __init__(self):
                super().__init__()
                self.received = None

            def set_theme(self, bg, fg, sel):
                self.received = (bg, fg, sel)

        manager = UtilityTabManager()
        manager.set_theme("#1E1F22", "#CED0D6", "#214283")
        panel = _Panel()
        manager.add_panel("late", "Late", panel)
        assert panel.received == ("#1E1F22", "#CED0D6", "#214283")
        manager.deleteLater()

    def test_source_control_buttons_use_theme_rules(self, qapp, qa_window):
        """The init and commit buttons carry the object names every theme styles."""
        git = qa_window.hero_window._source_control
        assert git._init_btn.objectName() == "GitInitButton"
        assert git._init_title.objectName() == "GitInitTitle"
        assert git._init_desc.objectName() == "GitInitDesc"
        assert git.commit_btn.objectName() == "GitCommitButton"
        assert git.commit_btn.styleSheet() == ""

    @pytest.mark.parametrize("name", ISLANDS_THEMES)
    def test_free_trial_text_follows_title_bar(self, qapp, qa_window, name):
        """The free-trial pill is drawn in the title bar's button text colour."""
        qa_window._set_theme_by_name(name)
        pump(qapp, 50)
        button = qa_window.title_bar.free_trial_btn
        expected = QColor(_rule_colour(_theme_qss(name), r"DreamStudioTitleBar\s+QPushButton", "color"))
        actual = button.palette().color(button.foregroundRole())
        assert actual.name().upper() == expected.name().upper()
        assert "white" not in button.styleSheet()

    @pytest.mark.parametrize("name", ISLANDS_THEMES)
    def test_breadcrumb_text_follows_theme(self, qapp, qa_window, name, tmp_path):
        """Breadcrumb path buttons are drawn in the theme's button text colour."""
        from PyQt6.QtWidgets import QPushButton

        from editor.Ironica.supportive.file_browser import FileBrowser

        qa_window._set_theme_by_name(name)
        pump(qapp, 50)
        source = tmp_path / "crumb.py"
        source.write_text("", encoding="utf-8")
        crumb = FileBrowser(qa_window.hero_window, opened_file=str(source))
        crumb.show()
        pump(qapp, 50)
        expected = _rule_colour(_theme_qss(name), r"QPushButton,\s*QToolButton", "color")
        buttons = crumb.findChildren(QPushButton)
        assert buttons, "the breadcrumb built no path buttons"
        for button in buttons:
            actual = button.palette().color(button.foregroundRole()).name().upper()
            assert actual == expected, button.text()
        crumb.deleteLater()

    @pytest.mark.parametrize("name", ISLANDS_THEMES)
    def test_ether_send_button_uses_theme_accent(self, qapp, qa_window, name):
        """The Ether AI send button uses the theme's primary button colour."""
        qa_window._set_theme_by_name(name)
        pump(qapp, 50)
        qa_window.hero_window._vertical_menus_api.activate_panel("ether_ai")
        pump(qapp, 100)
        composer = qa_window.hero_window._ether_ai._ether_screen.composer
        accent = _rule_colour(_theme_qss(name), r"QPushButton#GitCommitButton")
        assert accent and accent.lower() in composer.styleSheet().lower()
        send_rules = composer.styleSheet().split("QPushButton#EtherSendButton", 1)[1]
        assert "palette(" not in send_rules
