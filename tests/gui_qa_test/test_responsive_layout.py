"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Live tests for screen-proportional layout: side panels open at a width derived from the screen, and
opening the bottom dock or any side panel never pushes the IDE past the screen on any screen size.
"""

from __future__ import annotations

import pytest
from harness import pump

pytestmark = [pytest.mark.gui, pytest.mark.regression]

_SCREENS = [(800, 600), (911, 512), (1024, 600), (1280, 680), (1366, 730), (1920, 1040), (2560, 1400)]
_CHROME_WIDTH = 90
_CHROME_HEIGHT = 100


class TestLayoutMetrics:
    """Pure metric derivation."""

    def test_wide_screens_keep_the_designed_panel_width(self, qapp) -> None:
        """1920 px and wider screens keep the original 380 px side panels."""
        from PyQt6.QtCore import QRect

        from editor.base.window_frame import layout_metrics_for

        assert layout_metrics_for(QRect(0, 0, 1920, 1040)).side_default == 380
        assert layout_metrics_for(QRect(0, 0, 2560, 1400)).side_default == 380

    def test_panel_width_shrinks_with_the_screen(self, qapp) -> None:
        """Smaller screens get proportionally narrower (never wider) panels."""
        from PyQt6.QtCore import QRect

        from editor.base.window_frame import layout_metrics_for

        widths = [layout_metrics_for(QRect(0, 0, w, h)).side_default for w, h in _SCREENS]
        assert widths == sorted(widths)
        assert layout_metrics_for(QRect(0, 0, 1366, 730)).side_default < 380

    @pytest.mark.parametrize(("width", "height"), _SCREENS)
    def test_minimums_always_fit_the_screen(self, qapp, width: int, height: int) -> None:
        """Minimum panel/editor widths and dock/editor heights fit inside every supported screen."""
        from PyQt6.QtCore import QRect

        from editor.base.window_frame import layout_metrics_for

        metrics = layout_metrics_for(QRect(0, 0, width, height))

        assert 2 * metrics.side_min + metrics.center_min + _CHROME_WIDTH <= width
        assert metrics.top_min + metrics.dock_min + _CHROME_HEIGHT <= height


class TestDockDoesNotOverflow:
    """Opening bottom-dock widgets keeps the layout within the screen."""

    @pytest.mark.parametrize("toggle", ["_toggle_terminal", "_toggle_problems", "_show_problem_checks"])
    def test_opening_dock_keeps_layout_within_screen(self, qapp, qa_window, toggle: str) -> None:
        """The layout's minimum size never exceeds the screen after a dock widget opens."""
        qa_window.showMaximized()
        pump(qapp, 100)
        available = qa_window.screen().availableGeometry()

        getattr(qa_window, toggle)()
        pump(qapp, 150)

        minimum = qa_window.layout().totalMinimumSize()
        assert minimum.height() <= available.height()
        assert minimum.width() <= available.width()
        assert qa_window.hero_window._lower_widget.isVisible()
        status = qa_window.status_bar
        assert status.mapTo(qa_window, status.rect().bottomLeft()).y() < qa_window.height()

    def test_dock_opens_with_proportional_height(self, qapp, qa_window) -> None:
        """The dock opens at its proportional share, bounded by the screen-derived minimums."""
        hero = qa_window.hero_window
        qa_window._toggle_terminal()
        pump(qapp, 150)

        top, dock = hero._main_vertical_splitter.sizes()
        metrics = hero.layout_metrics
        total = top + dock
        assert dock >= metrics.dock_min
        assert top >= metrics.top_min or total < metrics.top_min + metrics.dock_min
        assert abs(dock - total * metrics.dock_ratio) <= max(metrics.dock_min, total * 0.1)


class TestSidePanels:
    """Side panels follow the screen size."""

    def test_startup_panels_use_screen_width(self, qapp, qa_window) -> None:
        """The initial side panels get the screen-derived width, leaving the editor its minimum."""
        hero = qa_window.hero_window
        splitter = hero._top_horizontal_splitter
        hero._apply_initial_layout()
        pump(qapp, 50)

        left, center, right = splitter.sizes()
        expected = hero._side_width_for(sum(splitter.sizes()), 2)
        assert left == expected
        assert right == expected
        assert center >= hero.layout_metrics.center_min

    def test_window_resize_changes_only_the_editor_width(self, qapp, qa_window) -> None:
        """Stretch factors are applied: resizing the window keeps the side panel widths."""
        hero = qa_window.hero_window
        splitter = hero._top_horizontal_splitter
        qa_window.showNormal()
        qa_window.resize(1500, 800)
        pump(qapp, 100)
        hero._apply_initial_layout()
        pump(qapp, 50)
        before = splitter.sizes()

        qa_window.resize(1700, 800)
        pump(qapp, 100)
        after = splitter.sizes()

        assert after[0] == before[0]
        assert after[2] == before[2]
        assert after[1] > before[1]

    def test_wide_panel_minimum_is_capped_on_small_screens(self, qapp, qa_window) -> None:
        """A panel designed wider than the screen allows (Ether AI) is capped, and restored later."""
        from PyQt6.QtCore import QRect

        hero = qa_window.hero_window
        ether = hero._ether_ai
        try:
            hero.apply_screen_metrics(QRect(0, 0, 1024, 600))
            small = hero.layout_metrics.side_default
            assert ether.minimumWidth() <= small

            hero.apply_screen_metrics(QRect(0, 0, 2560, 1400))
            assert ether.minimumWidth() == min(ether._design_min_width, hero.layout_metrics.side_default)
        finally:
            hero.apply_screen_metrics(qa_window.screen().availableGeometry())

    def test_opening_a_panel_never_squeezes_the_editor(self, qapp, qa_window) -> None:
        """Activating a side panel keeps the editor at or above its minimum width."""
        hero = qa_window.hero_window
        qa_window._toggle_ether_ai()
        pump(qapp, 150)

        assert hero._top_horizontal_splitter.sizes()[1] >= hero.layout_metrics.center_min

    def test_splitter_settings_are_applied(self, qapp, qa_window) -> None:
        """Side stacks are non-collapsible and the editor is the only stretching column."""
        splitter = qa_window.hero_window._top_horizontal_splitter

        assert splitter.isCollapsible(0) is False
        assert splitter.isCollapsible(2) is False


class TestStatusBarFit:
    """The status bar may not dictate the window's width."""

    def test_status_bar_does_not_set_window_minimum(self, qapp, qa_window) -> None:
        """The status bar's own minimum width is negligible."""
        from PyQt6.QtWidgets import QSizePolicy

        status = qa_window.status_bar
        assert status.minimumWidth() <= 1
        assert status.sizePolicy().horizontalPolicy() == QSizePolicy.Policy.Ignored

    def test_boot_progress_slot_only_shown_while_reporting(self, qapp, qa_window) -> None:
        """The 100 px boot-progress slot is hidden when idle and shown during a boot step."""
        status = qa_window.status_bar
        assert status.bootstrap_progress_container.isHidden()

        status.set_bootstrap_status("step", "Working")
        assert not status.bootstrap_progress_container.isHidden()

        status.set_bootstrap_finished(True)
        assert status.bootstrap_progress_container.isHidden()
