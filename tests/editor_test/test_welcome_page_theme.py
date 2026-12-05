"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Tests for the in-editor Welcome tab (``IDEStartPage``): colours come from the active IDE theme
in dark, light and custom themes, it re-themes through ``apply_theme``, its quick actions reach
the real menu actions, release notes load independently of the working directory, and the
Welcome menu entry never opens a duplicate tab.
"""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
QSS_DIR = ROOT / "editor" / "qss"

_HEX = re.compile(r"#[0-9A-Fa-f]{6}\b")


def _theme(name: str) -> str:
    """Return the text of the IDE theme ``editor/qss/<name>.qss``."""
    return (QSS_DIR / f"{name}.qss").read_text(encoding="utf-8")


@pytest.fixture
def themed_host(qapp):
    """Build a stand-in main window carrying an IDE theme like ``EditorAPI`` does."""
    from PyQt6.QtWidgets import QMainWindow

    from editor.utils.theme import extract_rule_value

    hosts = []

    def _build(theme: str):
        qss = _theme(theme)
        host = QMainWindow()
        host.setStyleSheet(qss)
        host._qss_bg = extract_rule_value(
            qss, r"QMainWindow\s*,\s*QWidget", "background-color"
        )
        host._qss_fg = extract_rule_value(qss, r"QMainWindow\s*,\s*QWidget", "color")
        host._qss_sel = ""
        host.calls = []
        host.set_new_project = lambda: host.calls.append("set_new_project")
        host.set_open_recent_project = lambda: host.calls.append("set_open_recent_project")
        hosts.append(host)
        return host

    yield _build

    for host in hosts:
        host.close()
        host.deleteLater()
    qapp.processEvents()


def _page_in(host):
    """Create an ``IDEStartPage`` inside *host*."""
    from editor.base.user.whats_new import IDEStartPage

    page = IDEStartPage(host)
    host.setCentralWidget(page)
    page.refresh_theme()
    return page


class TestExtractRuleValue:
    """Tests for the shared QSS rule reader."""

    def test_color_does_not_match_background_color(self):
        """``color`` is read from the ``color`` property, not ``background-color``."""
        from editor.utils.theme import extract_rule_value

        qss = "QDialog QPushButton {\n    background-color: #111111;\n    color: #222222;\n}"

        assert extract_rule_value(qss, r"QDialog\s+QPushButton", "color") == "#222222"
        assert (
            extract_rule_value(qss, r"QDialog\s+QPushButton", "background-color")
            == "#111111"
        )

    def test_selector_with_pseudo_state_is_distinct(self):
        """A plain selector does not match its ``:default`` variant."""
        from editor.utils.theme import extract_rule_value

        qss = (
            "QDialog QPushButton:default {\n    background-color: #AAAAAA;\n}\n"
            "QDialog QPushButton {\n    background-color: #BBBBBB;\n}"
        )

        assert (
            extract_rule_value(qss, r"QDialog\s+QPushButton", "background-color")
            == "#BBBBBB"
        )

    def test_missing_rule_returns_empty(self):
        """Absent selectors yield an empty string."""
        from editor.utils.theme import extract_rule_value

        assert extract_rule_value("QLabel { color: red; }", r"QFrame", "color") == ""


class TestWelcomePageTheme:
    """Tests for the Welcome tab following the IDE theme."""

    @pytest.mark.parametrize("theme", ["dark", "light", "monokai", "solarized_light"])
    def test_tokens_come_from_ide_theme(self, themed_host, theme):
        """Buttons, accent and separators use the theme's own rules."""
        from editor.utils.theme import extract_rule_value

        qss = _theme(theme)
        page = _page_in(themed_host(theme))
        tokens = page._tokens

        assert tokens["primary_bg"] == extract_rule_value(
            qss, r"QDialog\s+QPushButton:default", "background-color"
        )
        assert tokens["secondary_bg"] == extract_rule_value(
            qss, r"QDialog\s+QPushButton", "background-color"
        )
        assert tokens["accent"] == extract_rule_value(
            qss, r"QSplitter::handle:pressed", "background-color"
        )
        assert tokens["separator"] == extract_rule_value(
            qss, r"QSplitter::handle", "background-color"
        )

    @pytest.mark.parametrize("theme", ["dark", "light"])
    def test_page_canvas_is_ide_canvas(self, themed_host, theme):
        """The page background is the IDE canvas colour."""
        host = themed_host(theme)
        page = _page_in(host)

        assert page._tokens["bg"].lower() == host._qss_bg.lower()
        assert f"background-color: {page._tokens['bg']}" in page.styleSheet()

    def test_page_has_no_hard_coded_dark_palette(self, themed_host):
        """In the light theme no colour of the old hard-coded dark styling remains."""
        page = _page_in(themed_host("light"))
        colours = {value.upper() for value in _HEX.findall(page.styleSheet())}

        for old in ("#252526", "#353535", "#264F78", "#CCCCCC"):
            assert old not in colours

    def test_apply_theme_switches_dark_to_light(self, themed_host):
        """Re-theming through ``apply_theme`` swaps every colour role."""
        host = themed_host("dark")
        page = _page_in(host)
        dark_tokens = dict(page._tokens)

        light_qss = _theme("light")
        host.setStyleSheet(light_qss)
        page.apply_theme("#F2F2F2", "#1E1E1E", "")

        assert page._tokens["bg"] == "#f2f2f2"
        assert page._tokens["primary_bg"] != dark_tokens["primary_bg"]
        assert page._tokens["secondary_bg"] != dark_tokens["secondary_bg"]
        assert dark_tokens["primary_bg"] not in page.styleSheet()

    def test_release_note_links_use_theme_accent(self, themed_host):
        """Links in the release notes are drawn in the theme accent colour."""
        page = _page_in(themed_host("dark"))
        css = page.whats_new_browser.document().defaultStyleSheet()

        assert f"a {{ color: {page._tokens['accent']}; }}" in css


class TestWelcomePageBehaviour:
    """Tests for the Welcome tab actions and content."""

    def test_new_project_button_opens_create_flow(self, themed_host):
        """New Project routes to the main window's ``set_new_project``."""
        host = themed_host("dark")
        page = _page_in(host)

        page.new_project_button.click()

        assert host.calls == ["set_new_project"]

    def test_open_recent_button_opens_recent_flow(self, themed_host):
        """Open Recent Project routes to ``set_open_recent_project``."""
        host = themed_host("dark")
        page = _page_in(host)

        page.open_recent_button.click()

        assert host.calls == ["set_open_recent_project"]

    def test_release_notes_load_outside_repo_cwd(self, themed_host, tmp_path, monkeypatch):
        """The release notes are found even when the working directory is elsewhere."""
        monkeypatch.chdir(tmp_path)
        page = _page_in(themed_host("dark"))

        assert page.whats_new_file.is_file()
        assert "What's New" in page.whats_new_browser.toPlainText()

    def test_missing_release_notes_show_placeholder(self, themed_host, monkeypatch):
        """A missing notes file shows the placeholder text instead of failing."""
        from editor.base.user import whats_new

        monkeypatch.setattr(whats_new, "_WHATS_NEW_FILE", "assets/__missing__.md")
        page = _page_in(themed_host("light"))

        assert page.whats_new_browser.toPlainText().strip() == whats_new._NO_NOTES_TEXT


class TestWelcomeMenuAction:
    """Tests for ``EditorAPI._toggle_welcome_screen``."""

    def test_toggle_focuses_existing_welcome_tab(self, qapp):
        """Invoking Welcome twice keeps a single tab and focuses it."""
        from types import SimpleNamespace

        from PyQt6.QtWidgets import QLabel, QTabWidget

        from editor.api.editor_api import EditorAPI

        class _Tabs(QTabWidget):
            def add_new_tab(self, widget, title):
                index = self.addTab(widget(self), title)
                self.setCurrentIndex(index)

        tabs = _Tabs()
        tabs.addTab(QLabel("other"), "other.py")
        owner = SimpleNamespace(
            hero_window=SimpleNamespace(_text_editor_center=SimpleNamespace(_tabs=tabs))
        )

        EditorAPI._toggle_welcome_screen(owner)
        tabs.setCurrentIndex(0)
        EditorAPI._toggle_welcome_screen(owner)

        titles = [tabs.tabText(i) for i in range(tabs.count())]
        assert titles.count("Welcome") == 1
        assert tabs.tabText(tabs.currentIndex()) == "Welcome"

        tabs.deleteLater()
