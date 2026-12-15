"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Keyboard shortcut live tests: shortcuts pressed on the real DreamStudio window reach their commands,
menus display the same keys, and Help > View Shortcuts opens the reference tab.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from harness import assert_alive, code_editor, key_sequence, pump, pump_until

pytestmark = [pytest.mark.gui, pytest.mark.e2e]


def _tabs(window):
    """Return the editor tab widget of the window.

    Args:
        window: The DreamStudio main window.

    Returns:
        The ``DreamTabbedEditor``.
    """
    return window.hero_window._text_editor_center.tabs


def _open_sample(qapp, window, workspace: Path):
    """Open ``main.py`` of the sample workspace and focus its editor.

    Args:
        qapp: Live QApplication.
        window: The DreamStudio main window.
        workspace: Sample workspace directory.

    Returns:
        The focused ``CodeEditor``.
    """
    _tabs(window).open_file_by_path(str(workspace / "main.py"))
    pump(qapp, 150)
    editor = code_editor(window.hero_window._text_editor_center.current_editor())
    window.activateWindow()
    editor.setFocus()
    pump(qapp, 50)
    return editor


def _menu_action(window, menu_title: str, text: str):
    """Return the title-bar action labelled *text* inside *menu_title*.

    Args:
        window: The DreamStudio main window.
        menu_title: Top-level menu title.
        text: Action label.

    Returns:
        The matching ``QAction``, or ``None``.
    """
    for action in window.title_bar.menubar.actions():
        menu = action.menu()
        if menu is None or menu.title() != menu_title:
            continue
        for item in menu.actions():
            if item.text() == text:
                return item
    return None


def _shortcuts_views(window) -> list:
    """Return every open keyboard-shortcuts tab.

    Args:
        window: The DreamStudio main window.

    Returns:
        The ``ShortcutsView`` widgets among the editor tabs.
    """
    from editor.utils.shortcuts.shortcuts_view import ShortcutsView

    tabs = _tabs(window)
    return [tabs.widget(i) for i in range(tabs.count()) if isinstance(tabs.widget(i), ShortcutsView)]


class TestViewShortcutsTab:
    """Help > View Shortcuts lists the whole catalogue in an editor tab."""

    def test_help_menu_item_opens_one_reference_tab(self, qapp, qa_window) -> None:
        """Triggering the menu twice opens a single tab and focuses it."""
        window = qa_window
        action = _menu_action(window, "Help", "View Shortcuts")
        assert action is not None, "Help > View Shortcuts is missing"
        assert action.isEnabled()
        action.trigger()
        pump(qapp, 100)
        action.trigger()
        pump(qapp, 100)
        views = _shortcuts_views(window)
        assert len(views) == 1
        assert _tabs(window).currentWidget() is views[0]
        assert _tabs(window).tabText(_tabs(window).currentIndex()) == "Keyboard Shortcuts"
        assert_alive(qapp, window)

    def test_chord_opens_reference_tab(self, qapp, qa_window) -> None:
        """Ctrl+K Ctrl+S opens the reference tab from the main window."""
        window = qa_window
        window.activateWindow()
        key_sequence(qapp, window, "Ctrl+K, Ctrl+S")
        pump(qapp, 100)
        assert len(_shortcuts_views(window)) == 1

    def test_reference_tab_follows_theme_font(self, qapp, qa_window) -> None:
        """The table uses the themed tree styling and the IDE font family."""
        window = qa_window
        window.show_shortcuts()
        pump(qapp, 100)
        view = _shortcuts_views(window)[0]
        assert view.tree.font().family() == window.font().family()
        assert view.tree.palette().color(view.tree.palette().ColorRole.Text).isValid()
        assert not view.grab().isNull()


class TestMenusShowCatalogueKeys:
    """Menus display exactly the keys that the dispatcher binds."""

    def test_title_bar_actions_show_keys(self, qapp, qa_window) -> None:
        """File > New File shows Ctrl+N without registering a duplicate live binding."""
        from PyQt6.QtCore import Qt
        from PyQt6.QtGui import QKeySequence

        window = qa_window
        action = _menu_action(window, "File", "New File")
        assert action.shortcut() == QKeySequence("Ctrl+N")
        assert action.shortcutContext() == Qt.ShortcutContext.WidgetShortcut

    def test_editor_context_menu_shows_catalogue_keys(self, qapp, qa_window, sample_tree) -> None:
        """The right-click menu shows the dispatcher's keys, not stale hard-coded ones."""
        from PyQt6.QtGui import QKeySequence

        from editor.Ironica.right_click import RightClickMenu

        editor = _open_sample(qapp, qa_window, sample_tree)
        menu = RightClickMenu(editor)
        assert menu._actions["go_to_implementation"].shortcut() == QKeySequence("Ctrl+F12")
        assert menu._actions["find_and_replace"].shortcut() == QKeySequence("Ctrl+H")
        assert menu._actions["go_to_usage"].shortcut() == QKeySequence("Ctrl+Alt+U")
        menu.deleteLater()


class TestWindowShortcuts:
    """Global shortcuts pressed on the window run their commands."""

    def test_ctrl_n_opens_and_ctrl_w_closes_a_tab(self, qapp, qa_window) -> None:
        """Ctrl+N opens an untitled editor and Ctrl+W closes the clean tab again."""
        window = qa_window
        tabs = _tabs(window)
        before = tabs.count()
        window.activateWindow()
        key_sequence(qapp, window, "Ctrl+N")
        pump(qapp, 100)
        assert tabs.count() == before + 1
        key_sequence(qapp, window, "Ctrl+W")
        pump(qapp, 100)
        assert tabs.count() == before

    def test_ctrl_tab_cycles_editor_tabs(self, qapp, qa_window) -> None:
        """Ctrl+Tab and Ctrl+Shift+Tab move between tabs and wrap around."""
        window = qa_window
        tabs = _tabs(window)
        window.set_new_file()
        window.set_new_file()
        pump(qapp, 100)
        tabs.setCurrentIndex(tabs.count() - 1)
        last = tabs.currentIndex()
        key_sequence(qapp, window, "Ctrl+Tab")
        assert tabs.currentIndex() == 0
        key_sequence(qapp, window, "Ctrl+Shift+Tab")
        assert tabs.currentIndex() == last

    def test_ctrl_b_toggles_left_sidebar(self, qapp, qa_window) -> None:
        """Ctrl+B hides and shows the left sidebar."""
        window = qa_window
        visible = window.left_sidebar.isVisible()
        key_sequence(qapp, window, "Ctrl+B")
        assert window.left_sidebar.isVisible() is not visible
        key_sequence(qapp, window, "Ctrl+B")
        assert window.left_sidebar.isVisible() is visible

    def test_ctrl_shift_m_toggles_problems(self, qapp, qa_window) -> None:
        """Ctrl+Shift+M opens the Problems panel in the bottom dock."""
        window = qa_window
        container = window.hero_window._lower_widget
        key_sequence(qapp, window, "Ctrl+Shift+M")
        pump(qapp, 100)
        assert container.isVisible()
        assert container._stack.currentWidget() is container.problems_window

    def test_ctrl_backtick_focuses_a_new_terminal_session(self, qapp, qa_window) -> None:
        """Ctrl+` opens the dock, starts a shell session and focuses it; again hides it."""
        window = qa_window
        container = window.hero_window._lower_widget
        workspace = container.terminal_window.system_shell_tab
        try:
            window.activateWindow()
            key_sequence(qapp, window, "Ctrl+`")
            pump(qapp, 200)
            assert container.isVisible()
            assert workspace.has_sessions()
            assert pump_until(qapp, workspace.active_display_has_focus, 2000)
            window.toggle_integrated_terminal()
            pump(qapp, 100)
            assert not container.isVisible()
        finally:
            for session_id in list(workspace._sessions):
                workspace.kill_session(session_id)
            pump(qapp, 100)

    def test_f5_without_runnable_file_does_nothing(self, qapp, qa_window) -> None:
        """F5 never starts a debug session without a saved Python file."""
        window = qa_window
        key_sequence(qapp, window, "F5")
        pump(qapp, 100)
        assert getattr(window, "_active_debug_session", None) is None
        assert_alive(qapp, window)

    def test_request_quit_cancel_keeps_running(self, qapp, qa_window, sample_tree, monkeypatch):
        """Quit asks about unsaved files and cancelling keeps the IDE open."""
        from editor.widgets.QExitDialog import UnsavedChangesDialog

        window = qa_window
        editor = _open_sample(qapp, window, sample_tree)
        editor.insert("# dirty\n")
        asked: list[list[str]] = []

        def _fake_exec(dialog) -> int:
            asked.append(list(getattr(dialog, "dirty_files", []) or ["?"]))
            dialog.result = UnsavedChangesDialog.RESULT_CANCEL
            return 0

        quits: list[bool] = []
        monkeypatch.setattr(UnsavedChangesDialog, "exec", _fake_exec)
        monkeypatch.setattr(type(window), "set_exit", lambda self: quits.append(True))
        window.request_quit()
        assert asked, "no unsaved-changes prompt was shown"
        assert quits == []
        editor.undo()
        editor.setModified(False)


class TestEditorShortcutsInWindow:
    """Editor shortcuts act on the focused editor inside the IDE."""

    def test_ctrl_slash_comments_focused_editor(self, qapp, qa_window, sample_tree) -> None:
        """Ctrl+/ comments the cursor line of the focused editor."""
        editor = _open_sample(qapp, qa_window, sample_tree)
        editor.setCursorPosition(0, 0)
        before = editor.text(0)
        key_sequence(qapp, editor, "Ctrl+/")
        assert editor.text(0) != before
        assert editor.text(0).lstrip().startswith("#")
        key_sequence(qapp, editor, "Ctrl+/")
        assert editor.text(0) == before

    def test_editor_keys_do_not_fire_outside_the_editor(self, qapp, qa_window, sample_tree) -> None:
        """Alt+Down only moves lines while the editor has focus."""
        window = qa_window
        editor = _open_sample(qapp, window, sample_tree)
        before = editor.text()
        window.title_bar._ide_search.setFocus()
        pump(qapp, 50)
        key_sequence(qapp, window.title_bar._ide_search, "Alt+Down")
        assert editor.text() == before


class TestExplorerShortcuts:
    """Solution Explorer keys act on the selected tree item."""

    def test_return_opens_selected_file(self, qapp, qa_window, sample_tree) -> None:
        """Enter on a selected file opens it in the editor."""
        window = qa_window
        window.hero_window._vertical_menus_api.activate_panel("solution_explorer")
        pump(qapp, 200)
        explorer = window.hero_window._solution_explorer
        target = str(sample_tree / "main.py")
        source = explorer.base_model.index(target)
        assert pump_until(qapp, lambda: explorer.proxy_model.mapFromSource(source).isValid(), 2000)
        explorer.tree_view.setCurrentIndex(explorer.proxy_model.mapFromSource(source))
        explorer.tree_view.setFocus()
        pump(qapp, 50)
        key_sequence(qapp, explorer.tree_view, "Return")
        pump(qapp, 150)
        path = _tabs(window).tab_file_path(_tabs(window).currentIndex())
        assert path and Path(path).resolve() == Path(target).resolve()
