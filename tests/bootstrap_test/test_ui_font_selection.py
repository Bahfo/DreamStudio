"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Regression tests for the IDE-wide UI font chosen in Settings: any installed family (typed in any case, or
given as a fontconfig alias such as ``Arial``) must really be rendered, and missing families must be
reported instead of silently falling back to the bundled default face.
"""

from __future__ import annotations

import pytest

pytestmark = [pytest.mark.unit, pytest.mark.regression]

_MISSING_FAMILY = "DreamStudio Missing Family 7f3a"

_ALIAS_CANDIDATES = ("Arial", "Helvetica", "Times New Roman", "Courier New", "Verdana", "Tahoma")

_QSS = "QMainWindow, QWidget {\n    background-color: #3C3F41;\n    font-size: 12px;\n}\n"


@pytest.fixture
def fonts(qapp):
    """Return the font registry with the bundled fonts registered."""
    from assets.fonts.font_strapper import Fonts

    Fonts.init()
    return Fonts


def _find_alias(fonts) -> tuple[str, str] | None:
    """Return a ``(alias, installed family)`` pair fontconfig resolves on this machine.

    Args:
        fonts: The font registry.

    Returns:
        The first alias that maps to a real installed family, or ``None`` when the machine has none.
    """
    from PyQt6.QtGui import QFont, QFontInfo

    catch_all = QFontInfo(QFont("DreamStudio Unmatchable Family 0d9c41")).family()
    for alias in _ALIAS_CANDIDATES:
        if fonts.is_installed(alias) or QFont.substitutes(alias):
            continue
        resolved = QFontInfo(QFont(alias)).family()
        if resolved and resolved != catch_all:
            return alias, resolved
    return None


def _rendered_family(qss: str) -> str:
    """Return the family a child label really renders with under *qss*.

    Args:
        qss: Main-window stylesheet.

    Returns:
        The family Qt matched for the label.
    """
    from PyQt6.QtGui import QFontInfo
    from PyQt6.QtWidgets import QLabel, QMainWindow

    window = QMainWindow()
    label = QLabel("Sample")
    window.setCentralWidget(label)
    window.setStyleSheet(qss)
    window.ensurePolished()
    label.ensurePolished()
    family = QFontInfo(label.font()).family()
    window.deleteLater()
    return family


class TestMatchInstalledFamily:
    """``Fonts.match_installed_family`` maps user input onto installed families only."""

    def test_installed_family_matches_case_insensitively(self, fonts) -> None:
        """A family typed in the wrong case resolves to its real spelling."""
        assert fonts.match_installed_family("segoe ui") == "Segoe UI"
        assert fonts.match_installed_family("  'JETBRAINS MONO' ") == "JetBrains Mono"

    def test_missing_family_is_rejected(self, fonts) -> None:
        """A family that is not installed yields ``None`` instead of the catch-all face."""
        assert fonts.match_installed_family(_MISSING_FAMILY) is None

    def test_empty_input_is_rejected(self, fonts) -> None:
        """Blank input never resolves to a family."""
        assert fonts.match_installed_family("") is None
        assert fonts.match_installed_family(None) is None

    def test_generic_family_resolves_to_installed_face(self, fonts) -> None:
        """Generic CSS names resolve to the installed family the platform picks for them."""
        resolved = fonts.match_installed_family("sans-serif")

        assert resolved
        assert resolved != "sans-serif"

    def test_fontconfig_alias_resolves_to_real_family(self, fonts) -> None:
        """Aliases such as ``Arial`` resolve to the installed metric-compatible family."""
        pair = _find_alias(fonts)
        if pair is None:
            pytest.skip("No fontconfig alias for common families exists on this machine")
        alias, installed = pair

        assert fonts.match_installed_family(alias) == installed


class TestStylesheetInjection:
    """The injected global ``font-family`` must render the chosen family, not the fallback chain."""

    def test_installed_family_is_rendered(self, fonts) -> None:
        """An installed family typed in lower case is what the widgets render."""
        from editor.api.editor_api import EditorAPI

        qss = EditorAPI._inject_font_family(_QSS, "jetbrains mono")

        assert '"JetBrains Mono"' in qss
        assert _rendered_family(qss) == "JetBrains Mono"

    def test_alias_is_rendered_instead_of_bundled_fallback(self, fonts) -> None:
        """A fontconfig alias renders its real family instead of the bundled ``Segoe UI`` fallback."""
        from editor.api.editor_api import EditorAPI

        pair = _find_alias(fonts)
        if pair is None:
            pytest.skip("No fontconfig alias for common families exists on this machine")
        alias, installed = pair

        assert _rendered_family(EditorAPI._inject_font_family(_QSS, alias)) == installed

    def test_startup_window_injection_resolves_family(self, fonts) -> None:
        """The start window stylesheet uses the same resolution."""
        from editor.utils.solution.theme import with_font_family

        qss = with_font_family("QWidget {\n    color: #fff;\n}\n", "segoe ui")

        assert 'font-family: "Segoe UI"' in qss


class _FakeConfigRegistry:
    """Minimal registry exposing only a bootstrap ``config`` dictionary.

    Attributes:
        config: The configuration dictionary served under ``"config"``.
    """

    def __init__(self, family: str) -> None:
        self.config = {"editor": {"font_family": family}}

    def has(self, key: str) -> bool:
        """Return whether *key* is registered."""
        return key == "config"

    def get(self, key: str):
        """Return the service registered under *key*."""
        return self.config


class _FakeWindow:
    """Stand-in for ``EditorAPI`` that records the applied stylesheet.

    Attributes:
        _registry: Fake service registry.
        stylesheet: Last stylesheet applied.
    """

    def __init__(self, family: str) -> None:
        from editor.api.editor_api import EditorAPI

        self._inject_font_family = EditorAPI._inject_font_family
        self._registry = _FakeConfigRegistry(family)
        self._current_theme_name = None
        self.stylesheet = _QSS

    def _get_resource_manager(self):
        """Return no resource manager so the current stylesheet is re-used."""
        return None

    def styleSheet(self) -> str:
        """Return the current stylesheet."""
        return self.stylesheet

    def setStyleSheet(self, qss: str) -> None:
        """Record *qss* as the current stylesheet."""
        self.stylesheet = qss


class _RecordingNotifications:
    """Notification manager stub that records warnings.

    Attributes:
        warnings: Recorded ``(title, message)`` pairs.
    """

    def __init__(self) -> None:
        self.warnings: list[tuple[str, str]] = []

    def add_warning(self, title: str, message: str, source: str = "") -> None:
        """Record a warning."""
        self.warnings.append((title, message))


@pytest.fixture
def notifications(monkeypatch) -> _RecordingNotifications:
    """Replace the global notification manager with a recording stub."""
    import editor.utils.notifications.notification_manager as module

    stub = _RecordingNotifications()
    monkeypatch.setattr(module, "get_notification_manager", lambda: stub)
    return stub


class TestSetGlobalFont:
    """``EditorAPI.set_global_font`` applies installed families and reports missing ones."""

    def test_installed_family_is_applied_and_stored_canonically(self, fonts, notifications) -> None:
        """The canonical family name is stored and injected."""
        from editor.api.editor_api import EditorAPI

        window = _FakeWindow("Segoe UI")

        applied = EditorAPI.set_global_font(window, "jetbrains mono")

        assert applied == "JetBrains Mono"
        assert window._registry.config["editor"]["font_family"] == "JetBrains Mono"
        assert '"JetBrains Mono"' in window.stylesheet
        assert notifications.warnings == []

    def test_missing_family_is_reported_and_not_stored(self, fonts, notifications) -> None:
        """A missing family keeps the current font and warns the user."""
        from editor.api.editor_api import EditorAPI

        window = _FakeWindow("Segoe UI")

        applied = EditorAPI.set_global_font(window, _MISSING_FAMILY)

        assert applied is None
        assert window._registry.config["editor"]["font_family"] == "Segoe UI"
        assert window.stylesheet == _QSS
        assert len(notifications.warnings) == 1
        assert _MISSING_FAMILY in notifications.warnings[0][1]


class _PanelWindow:
    """Fake main window for ``SettingsPanel`` that records font requests.

    Attributes:
        requested: Families passed to ``set_global_font``.
        result: Value ``set_global_font`` returns.
        _registry: Fake service registry receiving persisted values.
    """

    def __init__(self, result: str | None) -> None:
        self.requested: list[str] = []
        self.result = result
        self._current_theme_name = "dark"
        self._registry = _FakeConfigRegistry("Segoe UI")

    def _set_theme_by_name(self, name: str) -> None:
        """Record the requested theme."""
        self._current_theme_name = name

    def _get_configured_font_family(self) -> str:
        """Return the configured family."""
        return self._registry.config["editor"]["font_family"]

    def set_global_font(self, family: str) -> str | None:
        """Record *family* and return the configured result."""
        self.requested.append(family)
        return self.result


class TestSettingsPanelApply:
    """The Settings panel applies the family the user typed and persists what was really applied."""

    def _panel(self, window):
        from editor.utils.tools.settings_dialog import SettingsPanel

        panel = SettingsPanel()
        panel.set_window(window)
        return panel

    def test_typed_family_is_requested_and_canonical_name_persisted(self, fonts) -> None:
        """Typed text reaches ``set_global_font`` and its resolved result is persisted."""
        window = _PanelWindow(result="JetBrains Mono")
        panel = self._panel(window)

        panel.font_combo.setEditText("jetbrains mono")
        panel._apply()

        assert window.requested == ["jetbrains mono"]
        assert window._registry.config["editor"]["font_family"] == "JetBrains Mono"

    def test_missing_family_is_not_persisted(self, fonts) -> None:
        """A family the window rejects never reaches the configuration."""
        window = _PanelWindow(result=None)
        panel = self._panel(window)

        panel.font_combo.setEditText(_MISSING_FAMILY)
        panel._apply()

        assert window.requested == [_MISSING_FAMILY]
        assert window._registry.config["editor"]["font_family"] == "Segoe UI"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
