"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Tests that every way of opening a ``.kv`` file lands in the UI Composer, and that the composer tab behaves
like a regular code editor tab (title, dedup, dirty marker, save, close prompt, EditorAPI).
"""

from unittest.mock import patch

import pytest

KV_SOURCE = "BoxLayout:\n    Label:\n        text: 'hello'\n"


def _dialog_factory(result):
    """Build a drop-in UnsavedChangesDialog that returns *result*."""

    class FakeDialog:
        RESULT_SAVE = "save"
        RESULT_DISCARD = "discard"
        RESULT_CANCEL = "cancel"

        def __init__(self, *args, **kwargs):
            self.result = result

        def exec(self):
            return result

    return FakeDialog


@pytest.fixture
def kv_file(temp_workspace):
    """A small ``.kv`` file in the workspace."""
    path = temp_workspace / "main.kv"
    path.write_text(KV_SOURCE, encoding="utf-8")
    return path


@pytest.fixture
def tabs(qapp, tab_editor_parent):
    """A fresh tab editor."""
    from editor.Ironica.tab_editor import DreamTabbedEditor

    widget = DreamTabbedEditor(tab_editor_parent)
    yield widget
    for index in range(widget.count() - 1, -1, -1):
        widget.close_editor(index)


class TestComposerRouting:
    """``.kv`` files always open in the composer."""

    def test_open_file_by_path_uses_composer(self, tabs, kv_file):
        """The explorer/quick-open path creates a UIComposer titled 'UI Preview of'."""
        from android.compose_screen.ui_composer import UIComposer
        from editor.Ironica.code_editor import CodeEditor

        tabs.open_file_by_path(str(kv_file))

        page = tabs.currentWidget()
        assert isinstance(page, UIComposer)
        assert tabs.tabText(0) == "UI Preview of main.kv"
        assert isinstance(tabs.get_editor_for_path(str(kv_file)), CodeEditor)
        assert tabs.get_editor_for_path(str(kv_file)) is page.editor
        assert page.editor.text() == KV_SOURCE

    def test_add_new_editor_with_path_uses_composer(self, tabs, kv_file):
        """Direct ``add_new_editor`` calls (any caller) are routed too, even with a plain title."""
        from android.compose_screen.ui_composer import UIComposer

        tabs.add_new_editor(file_name="main.kv", file_path=str(kv_file))

        assert isinstance(tabs.currentWidget(), UIComposer)
        assert tabs.tabText(0) == "UI Preview of main.kv"

    def test_open_file_at_line_uses_composer(self, tabs, kv_file):
        """Search/TODO results open the composer and place the caret."""
        from android.compose_screen.ui_composer import UIComposer

        tabs.open_file_at_line(str(kv_file), 2)

        assert isinstance(tabs.currentWidget(), UIComposer)
        assert tabs.get_editor_for_path(str(kv_file)).getCursorPosition()[0] == 2

    def test_open_file_dialog_uses_composer(self, tabs, kv_file):
        """The Open File dialog route opens the composer and offers a Kivy filter."""
        from android.compose_screen.ui_composer import UIComposer

        with patch(
            "editor.Ironica.tab_editor.QFileDialog.getOpenFileName",
            return_value=(str(kv_file), "All Files (*)"),
        ) as dialog:
            tabs.open_file()

        assert isinstance(tabs.currentWidget(), UIComposer)
        assert "*.kv" in dialog.call_args[0][3]

    def test_container_open_file_uses_composer(self, qapp, kv_file, temp_workspace):
        """The toolbar adapter (``EditorContainer.methods.open_file``) opens the composer."""
        from PyQt6.QtWidgets import QWidget

        from android.compose_screen.ui_composer import UIComposer
        from editor.Ironica.ui_build import EditorContainer

        host = QWidget()
        container = EditorContainer(host)
        try:
            container.methods.open_file(str(kv_file))
            assert isinstance(container.tabs.currentWidget(), UIComposer)
            api = container.current_editor()
            assert api is not None
            assert api.editor.text() == KV_SOURCE
        finally:
            container.tabs.close_editor(0)
            host.deleteLater()

    def test_uppercase_extension_is_routed(self, tabs, temp_workspace):
        """Extension matching is case-insensitive."""
        from android.compose_screen.ui_composer import UIComposer

        path = temp_workspace / "Screen.KV"
        path.write_text(KV_SOURCE, encoding="utf-8")
        tabs.open_file_by_path(str(path))

        assert isinstance(tabs.currentWidget(), UIComposer)
        assert tabs.tabText(0) == "UI Preview of Screen.KV"

    def test_other_files_keep_the_code_editor(self, tabs, temp_workspace):
        """Non-``.kv`` files are not affected."""
        from editor.Ironica.utils.minimap import MiniMapHostWidget

        path = temp_workspace / "main.py"
        path.write_text("print('x')\n", encoding="utf-8")
        tabs.open_file_by_path(str(path))

        assert type(tabs.currentWidget()) is MiniMapHostWidget
        assert tabs.tabText(0) == "main.py"

    def test_reopening_activates_existing_composer(self, tabs, kv_file, temp_workspace):
        """The same file never gets a second tab."""
        other = temp_workspace / "other.py"
        other.write_text("x = 1\n", encoding="utf-8")
        tabs.open_file_by_path(str(kv_file))
        tabs.open_file_by_path(str(other))
        tabs.open_file_by_path(str(kv_file))

        assert tabs.count() == 2
        assert tabs.currentIndex() == 0

    def test_save_as_to_kv_reopens_in_composer(self, tabs, temp_workspace):
        """Saving a buffer under a ``.kv`` name re-opens it in the composer."""
        from android.compose_screen.ui_composer import UIComposer

        tabs.add_new_editor(content=KV_SOURCE)
        target = temp_workspace / "saved.kv"
        with patch(
            "PyQt6.QtWidgets.QFileDialog.getSaveFileName", return_value=(str(target), "All Files (*)")
        ):
            tabs.save_current_file_as()

        assert target.read_text(encoding="utf-8") == KV_SOURCE
        assert isinstance(tabs.currentWidget(), UIComposer)
        assert tabs.tabText(tabs.currentIndex()) == "UI Preview of saved.kv"

    def test_tab_title_helper(self):
        """``tab_title_for`` only prefixes ``.kv`` files."""
        from editor.Ironica.tab_editor import DreamTabbedEditor

        assert DreamTabbedEditor.tab_title_for("/a/b/app.kv") == "UI Preview of app.kv"
        assert DreamTabbedEditor.tab_title_for("/a/b/app.py") == "app.py"


class TestComposerEditorBehaviour:
    """The composer tab keeps every code-editor contract."""

    def test_tab_file_path_and_icon_path(self, tabs, kv_file):
        """The tab reports the file it shows."""
        tabs.open_file_by_path(str(kv_file))

        assert tabs.tab_file_path(0) == str(kv_file)

    def test_edit_marks_tab_dirty_and_save_clears(self, tabs, kv_file):
        """Editing shows the dirty marker; saving writes the file and clears it."""
        tabs.open_file_by_path(str(kv_file))
        editor = tabs.get_editor_for_path(str(kv_file))

        editor.insertAt("# note\n", 0, 0)
        assert 0 in tabs.tabBar()._dirty_indices

        tabs.save_current_file()
        assert kv_file.read_text(encoding="utf-8").startswith("# note\n")
        assert 0 not in tabs.tabBar()._dirty_indices

    def test_close_dirty_cancel_keeps_tab(self, tabs, kv_file):
        """Cancelling the unsaved-changes prompt keeps the composer open."""
        tabs.open_file_by_path(str(kv_file))
        tabs.get_editor_for_path(str(kv_file)).insertAt("x", 0, 0)

        with patch("editor.widgets.QExitDialog.UnsavedChangesDialog", _dialog_factory("cancel")):
            tabs._on_close_requested(0)

        assert tabs.count() == 1

    def test_close_dirty_save_writes_and_closes(self, tabs, kv_file):
        """Choosing Save on close persists the buffer."""
        tabs.open_file_by_path(str(kv_file))
        tabs.get_editor_for_path(str(kv_file)).insertAt("#: x\n", 0, 0)

        with patch("editor.widgets.QExitDialog.UnsavedChangesDialog", _dialog_factory("save")):
            tabs._on_close_requested(0)

        assert tabs.count() == 0
        assert tabs.opened_files == {}
        assert kv_file.read_text(encoding="utf-8").startswith("#: x\n")

    def test_close_disposes_composer(self, tabs, kv_file):
        """Closing stops the composer's pending preview work."""
        tabs.open_file_by_path(str(kv_file))
        composer = tabs.currentWidget()
        tabs.get_editor_for_path(str(kv_file)).insertAt("x", 0, 0)
        assert composer._refresh_timer.isActive()

        tabs.close_editor(0)

        assert composer._disposed is True
        assert not composer._refresh_timer.isActive()

    def test_read_only_file_marks_tab(self, tabs, kv_file):
        """A file without write bits opens read-only with the lock marker."""
        import os
        import stat

        os.chmod(kv_file, stat.S_IRUSR)
        try:
            tabs.open_file_by_path(str(kv_file))
            assert tabs.currentWidget().isReadOnly() is True
            assert 0 in tabs.tabBar()._readonly_indices
        finally:
            os.chmod(kv_file, stat.S_IRUSR | stat.S_IWUSR)

    def test_minimap_toggle_reaches_composer(self, tabs, kv_file):
        """The tab editor's minimap toggle hides the composer's minimap."""
        tabs.open_file_by_path(str(kv_file))
        composer = tabs.currentWidget()

        tabs._toggle_minimap()

        assert composer.host._minimap_visible is False

    def test_close_tabs_for_deleted_path(self, tabs, kv_file):
        """Deleting the file in the explorer closes its composer."""
        tabs.open_file_by_path(str(kv_file))

        assert tabs.close_tabs_for_path(str(kv_file)) == 1
        assert tabs.count() == 0
