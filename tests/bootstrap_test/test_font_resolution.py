"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Regression tests for cross-desktop font handling: the bundled fonts must be found and registered, and
every monospace surface must resolve to an installed fixed-width family even when the requested one is
missing (on Fedora KDE fontconfig otherwise substitutes a proportional face and code glyphs overlap).
"""

from __future__ import annotations

from pathlib import Path

import pytest

pytestmark = [pytest.mark.unit, pytest.mark.regression]

_MISSING_FAMILY = "DreamStudio Missing Family 7f3a"


def _is_monospace(family: str) -> bool:
    """Return whether *family* renders every glyph with the same advance.

    Args:
        family: Installed family to measure.

    Returns:
        True when narrow and wide glyphs share one advance.
    """
    from PyQt6.QtGui import QFont, QFontMetricsF

    metrics = QFontMetricsF(QFont(family, 12))
    return metrics.horizontalAdvance("i" * 10) == pytest.approx(metrics.horizontalAdvance("W" * 10))


class TestBundledFontDiscovery:
    """The bundled fonts must be located and registered."""

    def test_fonts_dir_points_at_bundled_fonts(self, project_root: Path) -> None:
        """FONTS_DIR resolves to the directory that actually holds the bundled font files."""
        from assets.fonts.font_strapper import FONTS_DIR

        assert FONTS_DIR == project_root / "assets" / "fonts"
        assert any(FONTS_DIR.rglob("*.ttf"))

    def test_init_registers_bundled_families(self, qapp) -> None:
        """init() registers the families the editor, terminal and UI depend on."""
        from assets.fonts.font_strapper import Fonts

        Fonts.init()

        for family in ("Cascadia Code", "JetBrains Mono", "Segoe UI", "Inter"):
            assert family in Fonts.available_families()
            assert Fonts.is_installed(family)

    def test_init_is_idempotent(self, qapp) -> None:
        """Calling init() repeatedly neither duplicates families nor re-adds font files."""
        from PyQt6.QtGui import QFontDatabase

        from assets.fonts.font_strapper import Fonts

        Fonts.init()
        families_before = Fonts.available_families()
        db_before = len(QFontDatabase.families())

        Fonts.init()

        assert Fonts.available_families() == families_before
        assert len(QFontDatabase.families()) == db_before

    def test_every_bundled_family_has_an_upright_face(self, qapp) -> None:
        """No family may end up registered with only its italic face (all text would be italic)."""
        from PyQt6.QtGui import QFontDatabase

        from assets.fonts.font_strapper import Fonts

        Fonts.init()

        for family in Fonts.available_families():
            styles = QFontDatabase.styles(family)
            assert any(not QFontDatabase.italic(family, style) for style in styles), family

    def test_ensure_font_registers_regular_before_italic(self, qapp, monkeypatch) -> None:
        """On-demand loading registers every face of a family, upright faces first."""
        from assets.fonts import font_strapper

        loaded: list[str] = []
        monkeypatch.setattr(font_strapper.Fonts, "_registered_families", [])
        monkeypatch.setattr(font_strapper.Fonts, "_loaded_paths", set())
        monkeypatch.setattr(font_strapper, "load_font", lambda path: loaded.append(path.name) or "Inter")

        assert font_strapper.Fonts.ensure_font("Inter") == "Inter"
        assert loaded and "Italic" not in loaded[0]
        assert any("Italic" in name for name in loaded)


class TestFamilyResolution:
    """Missing families must resolve to installed, correctly classed families."""

    def test_installed_family_is_kept(self, qapp) -> None:
        """An installed family resolves to itself, preserving the original behaviour."""
        from assets.fonts.font_strapper import Fonts

        Fonts.init()

        assert Fonts.resolve_family("JetBrains Mono", monospace=True) == "JetBrains Mono"

    def test_missing_monospace_family_resolves_to_fixed_width(self, qapp) -> None:
        """A missing monospace request never resolves to a proportional face."""
        from assets.fonts.font_strapper import Fonts

        family = Fonts.resolve_family(_MISSING_FAMILY, monospace=True)

        assert Fonts.is_installed(family)
        assert _is_monospace(family)

    def test_comma_separated_list_is_honoured(self, qapp) -> None:
        """A CSS-style family list resolves to its first installed entry."""
        from assets.fonts.font_strapper import Fonts

        Fonts.init()

        assert Fonts.resolve_family(f"{_MISSING_FAMILY}, JetBrains Mono", monospace=True) == (
            "JetBrains Mono"
        )

    def test_missing_ui_family_resolves_to_installed_family(self, qapp) -> None:
        """A missing UI family resolves to an installed family."""
        from assets.fonts.font_strapper import Fonts

        assert Fonts.is_installed(Fonts.resolve_family(_MISSING_FAMILY, monospace=False))

    def test_monospace_factory_is_fixed_pitch(self, qapp) -> None:
        """Fonts.monospace() always yields a fixed-width QFont."""
        from PyQt6.QtGui import QFontInfo

        from assets.fonts.font_strapper import Fonts

        font = Fonts.monospace(_MISSING_FAMILY, 11)

        assert font.fixedPitch()
        assert font.pointSize() == 11
        assert _is_monospace(QFontInfo(font).family())


class TestMonospaceSurfaces:
    """Editor, terminal and PromptX must render with a fixed-width family."""

    def test_code_editor_font_is_monospace(self, qapp) -> None:
        """The default code editor font is an installed monospace family."""
        from PyQt6.QtGui import QFontInfo

        from editor.Ironica.code_editor import CodeEditor

        editor = CodeEditor(None)

        assert _is_monospace(QFontInfo(editor.font()).family())

    def test_code_editor_missing_font_name_falls_back_to_monospace(self, qapp) -> None:
        """Selecting an uninstalled editor font keeps the editor fixed-width."""
        from PyQt6.QtGui import QFontInfo

        from editor.Ironica.code_editor import CodeEditor

        editor = CodeEditor(None)
        editor.set_editor_font(_MISSING_FAMILY)

        family = QFontInfo(editor.font()).family()
        assert family != _MISSING_FAMILY
        assert _is_monospace(family)

    def test_terminal_display_font_is_monospace(self, qapp) -> None:
        """The terminal cell grid is built from a fixed-width family."""
        from PyQt6.QtGui import QFontInfo

        from editor.terminal.Emulator.terminal_display import TerminalDisplay

        display = TerminalDisplay()

        assert _is_monospace(QFontInfo(display._font).family())

    def test_promptx_font_is_monospace(self, qapp) -> None:
        """The PromptX console view uses a fixed-width family."""
        from PyQt6.QtGui import QFontInfo

        from editor.terminal.Emulator.terminal_ui import TerminalEdit

        view = TerminalEdit(object())

        assert _is_monospace(QFontInfo(view.font()).family())


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
