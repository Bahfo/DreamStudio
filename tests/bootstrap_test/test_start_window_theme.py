"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Tests for the solution start window theme: it follows the IDE's dark/light theme, its stylesheets
mirror the IDE palette, a theme toggle carries over to the IDE, and its title bar matches the
IDE title-bar architecture.
"""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
QSS_DIR = ROOT / "editor" / "qss"

_SELECTOR_LINE = re.compile(r"^([^\s/*].*?)\s*[,{]\s*$", re.MULTILINE)
_CANVAS_RULE = re.compile(
    r"QMainWindow#SolutionStartWindow,[^{]*\{[^}]*?background-color\s*:\s*(#[0-9A-Fa-f]{6})",
    re.DOTALL,
)
_IDE_CANVAS_RULE = re.compile(
    r"QMainWindow\s*,\s*QWidget\s*\{[^}]*?background-color\s*:\s*(#[0-9A-Fa-f]{6})",
    re.DOTALL,
)


def _read(name: str) -> str:
    """Return the text of ``editor/qss/<name>``."""
    return (QSS_DIR / name).read_text(encoding="utf-8")


class _FakeConfigService:
    """Minimal ``ConfigurationService`` stand-in recording ``set`` calls."""

    def __init__(self, data: dict) -> None:
        self.data = data
        self.saved: list[tuple[str, object]] = []

    def get(self, key: str, default=None):
        return self.data.get(key, default)

    def set(self, key: str, value) -> None:
        self.data[key] = value
        self.saved.append((key, value))


class _FakeResources:
    """Minimal ``ResourceManager`` stand-in serving the real theme files."""

    def load_theme(self, name: str) -> str:
        return _read(f"{name}.qss")


class _FakeRegistry:
    """Minimal ``ServiceRegistry`` stand-in."""

    def __init__(self, services: dict) -> None:
        self._services = dict(services)

    def has(self, name: str) -> bool:
        return name in self._services

    def get(self, name: str):
        return self._services[name]

    def register(self, name: str, service) -> None:
        self._services[name] = service


def _registry_for(theme: str, font_family: str = "") -> _FakeRegistry:
    """Build a registry shaped like the one bootstrap phase 5 leaves behind."""
    data = {"editor": {"theme": theme}}
    if font_family:
        data["editor"]["font_family"] = font_family
    return _FakeRegistry(
        {
            "config": data,
            "config_service": _FakeConfigService(data),
            "resource_manager": _FakeResources(),
            "theme_content": _read(f"{theme}.qss"),
        }
    )


class TestThemeModeResolution:
    """Tests for classifying and resolving the IDE theme mode."""

    @pytest.mark.parametrize(
        "theme,expected",
        [
            ("dark", "dark"),
            ("light", "light"),
            ("dark_hc", "dark"),
            ("light_hc", "light"),
            ("solarized_light", "light"),
            ("material_dark", "dark"),
        ],
    )
    def test_theme_mode_from_qss_ide_theme_matches_canvas(self, theme, expected):
        """Every shipped IDE theme is classified by its canvas lightness."""
        from editor.utils.solution.theme import theme_mode_from_qss

        assert theme_mode_from_qss(_read(f"{theme}.qss")) == expected

    def test_theme_mode_from_qss_without_canvas_returns_empty(self):
        """A stylesheet with no global canvas rule is not classified."""
        from editor.utils.solution.theme import theme_mode_from_qss

        assert theme_mode_from_qss("QLabel { color: red; }") == ""
        assert theme_mode_from_qss("") == ""

    @pytest.mark.parametrize("theme", ["dark", "light"])
    def test_resolve_ide_theme_mode_uses_boot_theme(self, theme):
        """The start window adopts the theme the IDE is booting with."""
        from editor.utils.solution.theme import resolve_ide_theme_mode

        assert resolve_ide_theme_mode(_registry_for(theme)) == theme

    def test_resolve_ide_theme_mode_falls_back_to_config_name(self):
        """Without theme content the configured theme name decides the mode."""
        from editor.utils.solution.theme import resolve_ide_theme_mode

        registry = _FakeRegistry({"config": {"editor": {"theme": "solarized_light"}}})

        assert resolve_ide_theme_mode(registry) == "light"

    def test_resolve_ide_theme_mode_without_registry_returns_dark(self):
        """With nothing known the start window defaults to dark."""
        from editor.utils.solution.theme import resolve_ide_theme_mode

        assert resolve_ide_theme_mode(None) == "dark"


class TestPersistIdeThemeMode:
    """Tests for carrying the start-window theme choice over to the IDE."""

    def test_persist_switches_config_and_theme_content(self):
        """Switching to light stores ``editor.theme`` and refreshes ``theme_content``."""
        from editor.utils.solution.theme import persist_ide_theme_mode

        registry = _registry_for("dark")

        assert persist_ide_theme_mode(registry, "light") is True
        assert registry.get("config")["editor"]["theme"] == "light"
        assert registry.get("config_service").saved[-1][1]["theme"] == "light"
        assert registry.get("theme_content") == _read("light.qss")

    def test_persist_keeps_matching_custom_theme(self):
        """A configured theme already in the requested mode is not overwritten."""
        from editor.utils.solution.theme import persist_ide_theme_mode

        registry = _registry_for("solarized_light")

        assert persist_ide_theme_mode(registry, "light") is True
        assert registry.get("config")["editor"]["theme"] == "solarized_light"
        assert registry.get("config_service").saved == []
        assert registry.get("theme_content") == _read("solarized_light.qss")

    def test_persist_without_registry_returns_false(self):
        """Nothing can be persisted without a registry."""
        from editor.utils.solution.theme import persist_ide_theme_mode

        assert persist_ide_theme_mode(None, "light") is False


class TestStartWindowStylesheets:
    """Tests for the start-window QSS files mirroring the IDE palette."""

    @pytest.mark.parametrize("mode", ["dark", "light"])
    def test_startup_canvas_matches_ide_canvas(self, mode):
        """The start window canvas is the IDE canvas colour of the same mode."""
        start = _CANVAS_RULE.search(_read(f"startup_{mode}.qss"))
        ide = _IDE_CANVAS_RULE.search(_read(f"{mode}.qss"))

        assert start is not None and ide is not None
        assert start.group(1).upper() == ide.group(1).upper()

    @pytest.mark.parametrize("mode", ["dark", "light"])
    def test_startup_qss_drops_foreign_palette(self, mode):
        """The previous indigo/VS-Code palette is gone from the start window."""
        content = _read(f"startup_{mode}.qss").upper()

        for foreign in ("#4F46E5", "#5B5BD6", "BACKGROUND: #1E1E1E", "#004C86", "#7E2727"):
            assert foreign not in content

    @pytest.mark.parametrize(
        "mode,close_hover",
        [("dark", "#E81123"), ("light", "#E81123")],
    )
    def test_startup_close_button_matches_ide_title_bar(self, mode, close_hover):
        """The close control uses the IDE title bar's close hover colour."""
        content = _read(f"startup_{mode}.qss")

        assert re.search(
            r"QPushButton#SolutionCloseBtn:hover\s*\{[^}]*" + close_hover,
            content,
        )

    def test_dark_and_light_define_the_same_selectors(self):
        """Both modes style exactly the same widgets."""
        dark = set(_SELECTOR_LINE.findall(_read("startup_dark.qss")))
        light = set(_SELECTOR_LINE.findall(_read("startup_light.qss")))

        assert dark
        assert dark == light

    def test_load_startup_qss_injects_font_family(self):
        """The configured IDE font family reaches every start-window widget."""
        from editor.utils.solution.theme import load_startup_qss

        content = load_startup_qss("light", "Segoe UI")

        assert re.search(
            r'^QWidget\s*\{\s*\n\s*font-family: "Segoe UI"', content, re.MULTILINE
        )

    def test_load_startup_qss_without_font_family_is_unchanged(self):
        """No font family leaves the stylesheet untouched."""
        from editor.utils.solution.theme import load_startup_qss

        assert load_startup_qss("dark") == _read("startup_dark.qss")


@pytest.fixture
def start_window_factory(qapp, monkeypatch):
    """Build start windows without touching the user's recent-solution history."""
    from editor.utils.solution import startup_window

    monkeypatch.setattr(startup_window, "list_recent", lambda *args, **kwargs: [])
    windows = []

    def _build(registry):
        window = startup_window.SolutionStartWindow(registry=registry)
        windows.append(window)
        return window

    yield _build

    for window in windows:
        window._choice_made = True
        window.close()
        window.deleteLater()
    qapp.processEvents()


class TestSolutionStartWindowTheme:
    """Tests for the start window following the IDE theme and title-bar architecture."""

    @pytest.mark.parametrize("mode", ["dark", "light"])
    def test_window_opens_in_ide_theme_mode(self, start_window_factory, mode):
        """The window shows the IDE's mode and the matching stylesheet."""
        window = start_window_factory(_registry_for(mode))

        assert window._theme_mode == mode
        assert window.styleSheet().startswith(_read(f"startup_{mode}.qss")[:40])
        expected_toggle = "Light Theme" if mode == "dark" else "Dark Theme"
        assert window._theme_toggle.text() == expected_toggle

    def test_window_applies_configured_font_family(self, start_window_factory):
        """The IDE font family is applied to the start window."""
        window = start_window_factory(_registry_for("dark", font_family="Inter"))

        assert 'font-family: "Inter"' in window.styleSheet()

    def test_toggle_theme_carries_over_to_ide(self, start_window_factory):
        """Toggling on the start window switches the theme the IDE boots with."""
        registry = _registry_for("dark")
        window = start_window_factory(registry)

        window.toggle_theme()

        assert window._theme_mode == "light"
        assert window.styleSheet() == _read("startup_light.qss")
        assert registry.get("config")["editor"]["theme"] == "light"
        assert registry.get("theme_content") == _read("light.qss")

        window.toggle_theme()

        assert window._theme_mode == "dark"
        assert registry.get("config")["editor"]["theme"] == "dark"
        assert registry.get("theme_content") == _read("dark.qss")

    def test_title_bar_matches_ide_title_bar_geometry(self, start_window_factory):
        """The title bar has the IDE's height, app icon button and control sizes."""
        from PyQt6.QtWidgets import QFrame

        window = start_window_factory(_registry_for("dark"))
        bar = window.findChild(QFrame, "SolutionTopBar")

        assert bar is not None
        assert bar.minimumHeight() == bar.maximumHeight() == 34
        assert window._icon_btn.text().strip() == "DreamStudio"
        assert not window._icon_btn.icon().isNull()
        for button in (window._minimize_btn, window._close_btn):
            assert button.minimumSize() == button.maximumSize()
            assert (button.maximumWidth(), button.maximumHeight()) == (40, 30)
        assert window._close_btn.objectName() == "SolutionCloseBtn"
        assert window._minimize_btn.objectName() == "SolutionMinBtn"

    def test_title_bar_drag_moves_window(self, start_window_factory, monkeypatch):
        """Dragging the title bar moves the frameless window (manual-move platforms)."""
        from PyQt6.QtCore import QPoint, Qt
        from PyQt6.QtTest import QTest

        from editor.utils.solution import startup_window

        monkeypatch.setattr(startup_window, "prefers_system_move", lambda: False)
        window = start_window_factory(_registry_for("dark"))
        window.move(100, 100)
        window.show()
        bar = window._back_btn.parentWidget()
        start = QPoint(400, 17)

        QTest.mousePress(bar, Qt.MouseButton.LeftButton, pos=start)
        QTest.mouseMove(bar, start + QPoint(30, 20))
        QTest.mouseRelease(bar, Qt.MouseButton.LeftButton, pos=start + QPoint(30, 20))

        assert bar._drag_offset is None
        assert window.pos() != QPoint(100, 100)
