"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Live editor context menu actions: Comment/Uncomment Current Line work without a selection and
use the file's comment markers, and Go to Usage / Find Usages are enabled and do their job.
"""

from pathlib import Path

import pytest

from harness import assert_alive, code_editor, pump

pytestmark = [pytest.mark.gui, pytest.mark.e2e]


def _open(qapp, window, workspace: Path, name: str, source: str):
    """Write *source* to *name* in the workspace, open it, and return its CodeEditor.

    Args:
        qapp: Live QApplication instance.
        window: The DreamStudio main window.
        workspace: Workspace directory.
        name: File name to create.
        source: File contents.

    Returns:
        The focused CodeEditor.
    """
    path = Path(workspace) / name
    path.write_text(source, encoding="utf-8")
    tabs = window.hero_window._text_editor_center.tabs
    tabs.open_file_by_path(str(path))
    pump(qapp, 400)
    editor = code_editor(tabs.currentWidget())
    editor.setFocus()
    return editor


def _menu_for(editor):
    """Build the context menu for *editor* with its action states refreshed.

    Args:
        editor: The CodeEditor.

    Returns:
        The RightClickMenu.
    """
    from editor.Ironica.right_click import RightClickMenu

    menu = RightClickMenu(editor)
    menu.aboutToShow.emit()
    return menu


class TestContextMenuComments:
    """Comment actions act on the cursor line in the file's own syntax."""

    def test_comment_actions_enabled_without_selection(
        self, qapp, qa_window, sample_tree
    ):
        """Comment/Uncomment Current Line need no selection."""
        editor = _open(qapp, qa_window, sample_tree, "menu_probe.cpp", "int x;\n")
        editor.setCursorPosition(0, 1)
        menu = _menu_for(editor)
        try:
            assert not editor.hasSelectedText()
            assert menu._actions["comment"].isEnabled()
            assert menu._actions["uncomment"].isEnabled()
        finally:
            menu.deleteLater()

    def test_comment_actions_disabled_when_read_only(
        self, qapp, qa_window, sample_tree
    ):
        """A read-only buffer cannot be commented."""
        editor = _open(qapp, qa_window, sample_tree, "menu_locked.cpp", "int x;\n")
        editor.setReadOnly(True)
        menu = _menu_for(editor)
        try:
            assert not menu._actions["comment"].isEnabled()
            assert not menu._actions["uncomment"].isEnabled()
        finally:
            menu.deleteLater()
            editor.setReadOnly(False)

    def test_cpp_line_is_commented_with_slashes(self, qapp, qa_window, sample_tree):
        """A C++ line gets ``//`` and uncommenting restores it."""
        editor = _open(qapp, qa_window, sample_tree, "menu_comment.cpp", "int x;\n")
        editor.setCursorPosition(0, 2)
        menu = _menu_for(editor)
        try:
            menu._actions["comment"].trigger()
            pump(qapp, 20)
            assert editor.text(0).rstrip("\n") == "// int x;"
            menu._actions["uncomment"].trigger()
            pump(qapp, 20)
            assert editor.text(0).rstrip("\n") == "int x;"
        finally:
            menu.deleteLater()
        assert_alive(qapp, qa_window)


class TestContextMenuUsages:
    """Go to Usage and Find Usages are live actions."""

    def test_go_to_usage_selects_the_next_usage(self, qapp, qa_window, sample_tree):
        """Go to Usage moves to the next whole-word occurrence."""
        editor = _open(
            qapp, qa_window, sample_tree, "menu_usage.py", "total = 0\nprint(total)\n"
        )
        editor.setCursorPosition(0, 1)
        menu = _menu_for(editor)
        try:
            assert menu._actions["go_to_usage"].isEnabled()
            menu._actions["go_to_usage"].trigger()
            pump(qapp, 20)
            assert editor.getSelection() == (1, 6, 1, 11)
        finally:
            menu.deleteLater()

    def test_find_usages_disabled_without_reference_support(
        self, qapp, qa_window, sample_tree, monkeypatch
    ):
        """A provider that declares no references leaves Find Usages disabled, like the menu bar."""
        editor = _open(
            qapp, qa_window, sample_tree, "menu_refs.py", "total = 0\nprint(total)\n"
        )
        monkeypatch.setattr(editor.current_provider, "supports_references", lambda: False)
        menu = _menu_for(editor)
        try:
            assert not menu._actions["find_usages"].isEnabled()
            assert not menu._actions["find_references"].isEnabled()
        finally:
            menu.deleteLater()

    def test_python_find_usages_is_enabled(self, qapp, qa_window, sample_tree):
        """Python declares references (Jedi), so Find Usages is available."""
        editor = _open(
            qapp, qa_window, sample_tree, "menu_refs_py.py", "total = 0\nprint(total)\n"
        )
        menu = _menu_for(editor)
        try:
            assert editor.current_provider.supports_references() is True
            assert menu._actions["find_usages"].isEnabled()
        finally:
            menu.deleteLater()

    def test_find_usages_runs_the_references_handler(self, qapp, qa_window, sample_tree):
        """A provider with references (C++) enables Find Usages, which asks for references."""
        editor = _open(
            qapp, qa_window, sample_tree, "menu_refs.cpp", "int total = 0;\nint y = total;\n"
        )
        calls = []
        editor.execute_find_references = lambda *args: calls.append(args)
        menu = _menu_for(editor)
        try:
            assert editor.current_provider.supports_references() is True
            assert menu._actions["find_usages"].isEnabled()
            menu._actions["find_usages"].trigger()
            pump(qapp, 20)
            assert calls == [()]
        finally:
            menu.deleteLater()
            del editor.execute_find_references


class TestContextMenuNavigationGating:
    """Navigation items follow the provider's declared capabilities, like the menu bar."""

    @pytest.mark.parametrize("name", ["menu_caps.py", "menu_caps.cpp"])
    def test_items_match_provider_capabilities(self, qapp, qa_window, sample_tree, name):
        """Declaration, implementation and references are enabled only when supported."""
        editor = _open(qapp, qa_window, sample_tree, name, "int x = 0;\n")
        provider = editor.current_provider
        menu = _menu_for(editor)
        try:
            assert menu._actions["go_to_definition"].isEnabled()
            expected = {
                "go_to_declaration": provider.supports_declaration(),
                "go_to_implementation": provider.supports_implementation(),
                "find_references": provider.supports_references(),
            }
            actual = {key: menu._actions[key].isEnabled() for key in expected}
            assert actual == expected
        finally:
            menu.deleteLater()
