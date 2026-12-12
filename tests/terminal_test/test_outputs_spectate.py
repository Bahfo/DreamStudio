"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Regression tests for the Outputs view action strip: spectating in a separate window (and routing every
"show outputs" request to it), copying logs, pausing/resuming, and the font size counter.
"""

from __future__ import annotations

import pytest

from editor.terminal.Emulator.terminal_ui import TAB_OUTPUT, TAB_PROMPTX, TAB_SYSTEM_SHELL, TerminalPanel
from editor.terminal.OutputsWidget.output_widget import (
    DEFAULT_FONT_PX,
    MAX_FONT_PX,
    MIN_FONT_PX,
    OutputWidget,
)
from editor.terminal.OutputsWidget.outputs_window import OutputsWindow

pytestmark = [pytest.mark.unit, pytest.mark.regression]


@pytest.fixture
def output(qapp):
    """Return a standalone ``OutputWidget``."""
    widget = OutputWidget()
    yield widget
    widget.deleteLater()
    qapp.processEvents()


@pytest.fixture
def panel(qapp):
    """Return a shown ``TerminalPanel`` and clean up its sessions and window afterwards."""
    widget = TerminalPanel()
    widget.show()
    qapp.processEvents()
    yield widget
    widget.dock_outputs()
    widget.cleanup()
    widget.deleteLater()
    qapp.processEvents()


class TestFontSizeCounter:
    """The font size control is an up/down counter that resizes the text live."""

    def test_counter_starts_at_default_and_applies_it(self, output) -> None:
        """The counter shows the default size and the text uses it."""
        assert output.font_size_spin.value() == DEFAULT_FONT_PX
        assert f"font-size: {DEFAULT_FONT_PX}px" in output._text.styleSheet()

    def test_stepping_changes_size_immediately(self, output) -> None:
        """Each step up or down resizes the output text."""
        output.font_size_spin.stepUp()
        output.font_size_spin.stepUp()
        assert output.font_size() == DEFAULT_FONT_PX + 2
        assert f"font-size: {DEFAULT_FONT_PX + 2}px" in output._text.styleSheet()

        output.font_size_spin.stepDown()
        assert f"font-size: {DEFAULT_FONT_PX + 1}px" in output._text.styleSheet()

    def test_size_overrides_theme_rule(self, qapp, output) -> None:
        """The chosen size wins over the theme's ``#terminalOutputText`` font-size."""
        host = OutputWidget()
        host.setStyleSheet("QPlainTextEdit#terminalOutputText { font-size: 12px; }")
        host.set_font_size(20)
        host._text.ensurePolished()

        assert host._text.font().pixelSize() == 20
        host.deleteLater()

    def test_size_is_clamped(self, output) -> None:
        """Out-of-range sizes are clamped to the supported range."""
        output.set_font_size(1000)
        assert output.font_size() == MAX_FONT_PX
        output.set_font_size(0)
        assert output.font_size() == MIN_FONT_PX


class TestCopyLogs:
    """The copy button puts the selected route's output on the clipboard."""

    def test_copy_puts_visible_output_on_clipboard(self, qapp, output) -> None:
        """The full text of the active route is copied."""
        output.append_text("first line\nsecond line\n")

        output.copy_log.click()

        assert qapp.clipboard().text() == "first line\nsecond line\n"

    def test_copy_includes_output_held_while_paused(self, qapp, output) -> None:
        """Output that arrived during a pause is part of the copied log."""
        output.append_text("before\n")
        output.pause()
        output.append_text("during\n")

        output.copy_logs()

        assert qapp.clipboard().text() == "before\nduring\n"


class TestPauseResume:
    """Pausing freezes the view without losing output; resuming catches up."""

    def test_initial_button_states(self, output) -> None:
        """Only Pause is available until the view is paused."""
        assert output.pause_output.isEnabled()
        assert not output.resume_output.isEnabled()

    def test_paused_view_does_not_change(self, output) -> None:
        """New output is held back while paused."""
        output.append_text("visible\n")
        output.pause_output.click()
        output.append_text("held\n")

        assert output.is_paused()
        assert output._text.toPlainText() == "visible\n"
        assert not output.pause_output.isEnabled()
        assert output.resume_output.isEnabled()

    def test_resume_appends_held_output(self, output) -> None:
        """Resuming shows everything that arrived while paused, in order."""
        output.append_text("a\n")
        output.pause()
        output.append_text("b\n", level="error")
        output.append_text("c\n")

        output.resume_output.click()

        assert not output.is_paused()
        assert output._text.toPlainText() == "a\nb\nc\n"
        assert output.pause_output.isEnabled()
        assert not output.resume_output.isEnabled()

    def test_clear_while_paused_drops_held_output(self, output) -> None:
        """Clearing during a pause discards the held output too."""
        output.pause()
        output.append_text("stale\n")
        output.clear()
        output.resume()

        assert output._text.toPlainText() == ""


class TestSpectateWindow:
    """The spectate button moves the Outputs view into its own window and back."""

    def test_spectate_moves_view_into_window(self, qapp, panel) -> None:
        """The view leaves the dock and is hosted by a visible top-level window."""
        panel.output_tab.append_text("kept\n")

        panel.output_tab.watch_btn.click()
        qapp.processEvents()

        window = panel._outputs_window
        assert panel.outputs_detached
        assert isinstance(window, OutputsWindow)
        assert window.isWindow() and window.isVisible()
        assert panel.output_tab.window() is window
        assert panel.stack.indexOf(panel.output_tab) == -1
        assert panel.stack.count() == 3
        assert panel.output_tab._text.toPlainText().endswith("kept\n")
        assert panel.output_tab.watch_btn.isChecked()

    def test_detaching_from_output_tab_leaves_previous_tab_selected(self, qapp, panel) -> None:
        """When the OUTPUT tab was showing, the dock falls back to the last other tab."""
        panel.switch_tab(TAB_PROMPTX)
        panel.switch_tab(TAB_OUTPUT)

        panel.detach_outputs()

        assert panel.tab_bar.currentIndex() == TAB_PROMPTX
        assert panel.stack.currentIndex() == TAB_PROMPTX

    def test_clicking_output_tab_raises_window_instead(self, qapp, panel) -> None:
        """Selecting OUTPUT in the terminal while detached presents the window, not the dock tab."""
        panel.detach_outputs()
        panel._outputs_window.hide()

        panel.tab_bar.setCurrentIndex(TAB_OUTPUT)
        qapp.processEvents()

        assert panel._outputs_window.isVisible()
        assert panel.tab_bar.currentIndex() == TAB_SYSTEM_SHELL
        assert panel.stack.currentIndex() == TAB_SYSTEM_SHELL

    def test_switch_tab_api_raises_window_instead(self, qapp, panel) -> None:
        """Programmatic requests for the OUTPUT tab are routed to the window."""
        panel.detach_outputs()
        panel._outputs_window.hide()

        panel.switch_tab(TAB_OUTPUT)

        assert panel._outputs_window.isVisible()
        assert panel.tab_bar.currentIndex() == TAB_SYSTEM_SHELL

    def test_show_outputs_selects_source_in_window(self, qapp, panel) -> None:
        """``show_outputs`` presents the window on the requested route."""
        panel.detach_outputs()

        panel.show_outputs("Debug")

        assert panel.output_tab.chooseOutputSource.currentText() == "Debug"

    def test_unchecking_spectate_docks_view_back(self, qapp, panel) -> None:
        """Clicking the spectate button again returns the view to the OUTPUT tab."""
        panel.output_tab.watch_btn.click()
        panel.output_tab.watch_btn.click()
        qapp.processEvents()

        assert not panel.outputs_detached
        assert panel.stack.widget(TAB_OUTPUT) is panel.output_tab
        assert not panel._outputs_window.isVisible()
        assert not panel.output_tab.watch_btn.isChecked()

    def test_closing_window_docks_view_back(self, qapp, panel) -> None:
        """Closing the separate window returns the view to the dock with its content."""
        panel.output_tab.append_text("survives\n")
        panel.detach_outputs()

        panel._outputs_window.close()
        qapp.processEvents()

        assert not panel.outputs_detached
        assert panel.stack.widget(TAB_OUTPUT) is panel.output_tab
        assert panel.output_tab._text.toPlainText().endswith("survives\n")

        panel.switch_tab(TAB_OUTPUT)
        assert panel.stack.currentWidget() is panel.output_tab

    def test_can_detach_again_after_docking(self, qapp, panel) -> None:
        """The window can be reopened after being closed."""
        panel.detach_outputs()
        panel._outputs_window.close()
        panel.detach_outputs()

        assert panel.outputs_detached
        assert panel._outputs_window.isVisible()


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
