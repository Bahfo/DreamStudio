"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Window commands that exist only as keyboard shortcuts (tab cycling, closing the active tab, terminal
focus, guarded quit) plus the Help > View Shortcuts entry point.
"""

from editor import *

logger = logging.getLogger(__name__)


class ShortcutsAPI:
    """Mixin with the main-window commands dispatched by the keyboard shortcut subsystem."""

    def show_shortcuts(self) -> None:
        """Open, or focus, the keyboard shortcuts reference tab."""
        from editor.utils.shortcuts.shortcuts_view import ShortcutsView

        tabs = self.hero_window._text_editor_center.tabs
        for index in range(tabs.count()):
            try:
                widget = tabs.widget(index)
            except RuntimeError:
                continue
            if isinstance(widget, ShortcutsView):
                tabs.setCurrentIndex(index)
                widget.focus_filter()
                return

        tabs.add_new_tab(ShortcutsView, "Keyboard Shortcuts")
        view = tabs.currentWidget()
        if isinstance(view, ShortcutsView):
            view.focus_filter()
        self._defer_menu_sync()

    def close_active_editor(self) -> None:
        """Close the active editor tab, asking first when it has unsaved changes."""
        tabs = self.hero_window._text_editor_center.tabs
        index = tabs.currentIndex()
        if index < 0:
            return
        tabs.tabCloseRequested.emit(index)
        self._defer_menu_sync()

    def next_editor_tab(self) -> None:
        """Activate the editor tab to the right of the current one, wrapping around."""
        self._cycle_editor_tab(1)

    def previous_editor_tab(self) -> None:
        """Activate the editor tab to the left of the current one, wrapping around."""
        self._cycle_editor_tab(-1)

    def _cycle_editor_tab(self, step: int) -> None:
        """Move the active editor tab by *step* positions and focus its content.

        Args:
            step: ``1`` for the next tab, ``-1`` for the previous one.
        """
        tabs = self.hero_window._text_editor_center.tabs
        count = tabs.count()
        if count < 2:
            return
        tabs.setCurrentIndex((tabs.currentIndex() + step) % count)
        widget = tabs.currentWidget()
        editor = self._unwrap_editor(widget) if widget is not None else None
        target = editor or widget
        if target is not None:
            target.setFocus(Qt.FocusReason.ShortcutFocusReason)

    def _terminal_workspace(self):
        """Return the integrated terminal's session workspace, or ``None``.

        Returns:
            The ``TerminalWorkspace`` of the bottom dock.
        """
        terminal = getattr(getattr(self.hero_window, "_lower_widget", None), "terminal_window", None)
        return getattr(terminal, "system_shell_tab", None)

    def _reveal_terminal_dock(self) -> None:
        """Show the bottom dock on the integrated terminal tab without toggling it off."""
        from editor.terminal.Emulator.terminal_ui import TAB_SYSTEM_SHELL

        container = self.hero_window._lower_widget
        terminal = container.terminal_window
        container._stack.setCurrentWidget(terminal)
        if not container.isVisible():
            container.setVisible(True)
            self.hero_window._main_vertical_splitter.setSizes(self.hero_window.lower_dock_sizes())
        terminal.switch_tab(TAB_SYSTEM_SHELL)

    def toggle_integrated_terminal(self) -> None:
        """Focus the integrated terminal, or hide it when it already has focus.

        The first use starts a shell session so the shortcut always lands in a usable terminal.
        """
        workspace = self._terminal_workspace()
        if workspace is None:
            self._toggle_terminal()
            return

        container = self.hero_window._lower_widget
        showing_terminal = (
            container.isVisible() and container._stack.currentWidget() is container.terminal_window
        )
        if showing_terminal and workspace.active_display_has_focus():
            container.setVisible(False)
            self.hero_window._main_vertical_splitter.setSizes([1, 0])
            self._focus_active_editor()
            return

        self._reveal_terminal_dock()
        if not workspace.has_sessions():
            workspace.new_session()
        else:
            workspace.focus_active_session()

    def new_terminal_session(self) -> None:
        """Open a new integrated terminal session and focus it."""
        workspace = self._terminal_workspace()
        if workspace is None:
            return
        self._reveal_terminal_dock()
        workspace.new_session()

    def _focus_active_editor(self) -> None:
        """Return keyboard focus to the active editor tab, if any."""
        tabs = self.hero_window._text_editor_center.tabs
        widget = tabs.currentWidget()
        if widget is None:
            return
        target = self._unwrap_editor(widget) or widget
        target.setFocus(Qt.FocusReason.ShortcutFocusReason)

    def request_quit(self) -> None:
        """Quit DreamStudio after offering to save every modified editor."""
        tabs = self.hero_window._text_editor_center.tabs
        dirty_files = self._collect_dirty_files(tabs)
        if dirty_files:
            from editor.widgets.QExitDialog import UnsavedChangesDialog

            dialog = UnsavedChangesDialog(parent=self, dirty_files=dirty_files)
            dialog.exec()
            if dialog.result == UnsavedChangesDialog.RESULT_CANCEL:
                return
            if dialog.result == UnsavedChangesDialog.RESULT_SAVE:
                tabs.save_all_files()
                if self._collect_dirty_files(tabs):
                    self._notify_menu_error(
                        "Quit DreamStudio", "Some files could not be saved; quit was cancelled."
                    )
                    return
        self.set_exit()
