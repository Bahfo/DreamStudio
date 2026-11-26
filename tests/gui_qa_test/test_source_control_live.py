"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Live source-control refresh tests: the Version Control panel must show file
lifecycle changes (create, delete, rename, save) without the user pressing
the refresh button.
"""

from __future__ import annotations

import unittest.mock
from pathlib import Path

import pytest
from harness import assert_alive, code_editor, modal_guard, pump, pump_until, type_text
from PyQt6.QtCore import Qt, QThread
from PyQt6.QtWidgets import QDialog

from editor.utils.explorer.api import ExplorerAPI
from editor.utils.git_control.status_service import get_status_service
from editor.widgets.QExitDialog import ConfirmDialog

pytestmark = [pytest.mark.gui, pytest.mark.e2e]

RELOAD_TIMEOUT_MS = 10000


def _panel(window):
    """Return the source-control panel of the window.

    Args:
        window: The DreamStudio main window.

    Returns:
        The GitVersionControl panel instance.
    """
    return window.hero_window._source_control


def _groups(panel) -> dict:
    """Return the panel tree grouped by category.

    Args:
        panel: The GitVersionControl panel instance.

    Returns:
        Mapping of category label to the list of file labels below it.
    """
    groups: dict = {}
    for index in range(panel.tree.topLevelItemCount()):
        parent = panel.tree.topLevelItem(index)
        names = [parent.child(child).text(0) for child in range(parent.childCount())]
        groups[parent.text(0)] = names
    return groups


def _all_names(panel) -> list[str]:
    """Return every file label listed in the panel tree.

    Args:
        panel: The GitVersionControl panel instance.

    Returns:
        Flat list of the file labels.
    """
    names: list[str] = []
    for files in _groups(panel).values():
        names.extend(files)
    return names


def _category_with(panel, prefix: str) -> list[str]:
    """Return the files listed under the first category starting with *prefix*.

    Args:
        panel: The GitVersionControl panel instance.
        prefix: Category label prefix such as ``"Added"``.

    Returns:
        The file labels of that category, empty when it is absent.
    """
    for label, files in _groups(panel).items():
        if label.startswith(prefix):
            return files
    return []


def _find_item(panel, needle: str):
    """Return the tree item whose label contains *needle*.

    Args:
        panel: The GitVersionControl panel instance.
        needle: Substring searched in the item label.

    Returns:
        The matching item, or None when it is not listed.
    """
    for index in range(panel.tree.topLevelItemCount()):
        parent = panel.tree.topLevelItem(index)
        for child in range(parent.childCount()):
            item = parent.child(child)
            if needle in item.text(0):
                return item
    return None


class TestSourceControlLiveRefresh:
    """File lifecycle events reach the panel without a manual refresh."""

    def test_created_file_appears_without_manual_refresh(self, qapp, git_window):
        """A newly created file is listed as added on its own."""
        window = git_window
        panel = _panel(window)
        root = Path(window.currentDirectory)

        assert not any(
            "qa_created.py" in name for name in _all_names(panel)
        ), "the new file was listed before it existed"

        with modal_guard(text="qa_created.py"):
            created = ExplorerAPI.new_file(window, str(root))
        assert created is not None, "the file was not created"

        pump_until(
            qapp,
            lambda: any("qa_created.py" in name for name in _all_names(panel)),
            RELOAD_TIMEOUT_MS,
        )
        assert any(
            "qa_created.py" in name for name in _all_names(panel)
        ), f"the created file never reached the panel: {_groups(panel)}"
        assert_alive(qapp, window)

    def test_deleted_file_appears_without_manual_refresh(self, qapp, git_window):
        """A deleted file is listed as deleted on its own."""
        window = git_window
        panel = _panel(window)
        tracked = Path(window.currentDirectory) / "main.py"

        with unittest.mock.patch.object(
            ConfirmDialog, "exec", return_value=QDialog.DialogCode.Accepted
        ):
            deleted = ExplorerAPI.delete_item(window, str(tracked))
        assert deleted, "the file was not deleted"

        pump_until(
            qapp,
            lambda: any("main.py" in name for name in _category_with(panel, "Deleted")),
            RELOAD_TIMEOUT_MS,
        )
        assert any(
            "main.py" in name for name in _category_with(panel, "Deleted")
        ), f"the deleted file never reached the panel: {_groups(panel)}"
        assert_alive(qapp, window)

    def test_renamed_file_appears_without_manual_refresh(self, qapp, git_window):
        """A renamed file is listed under its new name on its own."""
        window = git_window
        panel = _panel(window)
        tracked = Path(window.currentDirectory) / "main.py"

        with modal_guard(text="qa_renamed.py"):
            renamed = ExplorerAPI.rename_item(window, str(tracked))
        assert renamed is not None, "the file was not renamed"

        pump_until(
            qapp,
            lambda: any("qa_renamed.py" in name for name in _all_names(panel)),
            RELOAD_TIMEOUT_MS,
        )
        assert any(
            "qa_renamed.py" in name for name in _all_names(panel)
        ), f"the renamed file never reached the panel: {_groups(panel)}"
        assert_alive(qapp, window)

    def test_saved_editor_reaches_the_panel_without_manual_refresh(
        self, qapp, git_window
    ):
        """Saving an open editor lists the file as changed on its own."""
        window = git_window
        panel = _panel(window)
        tabs = window.hero_window._text_editor_center.tabs
        tabs.open_file_by_path(str(Path(window.currentDirectory) / "main.py"))
        pump(qapp, 400)

        editor = code_editor(window.hero_window._text_editor_center.current_editor())
        editor.setCursorPosition(0, 0)
        type_text(qapp, editor, "# qa saved\n")
        assert editor.save() is True, "the editor could not save the file"

        pump_until(
            qapp,
            lambda: any("main.py" in name for name in _category_with(panel, "Changes")),
            RELOAD_TIMEOUT_MS,
        )
        assert any(
            "main.py" in name for name in _category_with(panel, "Changes")
        ), f"the saved file never reached the panel: {_groups(panel)}"
        assert_alive(qapp, window)

    def test_panel_keeps_unchecked_files_unchecked_after_reload(self, qapp, git_window):
        """An automatic reload keeps the user's staging selection."""
        window = git_window
        panel = _panel(window)
        tracked = Path(window.currentDirectory) / "main.py"
        tracked.write_text(tracked.read_text() + "\n# qa selection\n", encoding="utf-8")
        panel._refresh()
        pump(qapp, 800)

        item = _find_item(panel, "main.py")
        assert item is not None, f"the edited file is not listed: {_groups(panel)}"
        before = item.text(1)
        item.setCheckState(0, Qt.CheckState.Unchecked)

        tracked.write_text(
            tracked.read_text() + "\n# qa selection again\n", encoding="utf-8"
        )
        get_status_service().request_scan("test:selection")

        def _reloaded() -> bool:
            current = _find_item(panel, "main.py")
            return current is not None and current.text(1) != before

        pump_until(qapp, _reloaded, RELOAD_TIMEOUT_MS)
        pump(qapp, 400)

        assert _reloaded(), "the panel never reloaded after the status update"
        current = _find_item(panel, "main.py")
        assert current is not None, f"the edited file disappeared: {_groups(panel)}"
        assert (
            current.checkState(0) == Qt.CheckState.Unchecked
        ), "the staging selection was lost by the automatic reload"
        assert_alive(qapp, window)

    def test_reload_payload_is_delivered_in_the_gui_thread(self, qapp, git_window):
        """The changed-file payload is handled in the GUI thread.

        The scan runs on a worker thread, so the payload must travel back
        through a queued signal. Handling it on the worker thread would
        touch widgets outside the GUI thread.
        """
        window = git_window
        panel = _panel(window)
        gui_thread = QThread.currentThread()
        seen: list = []
        original = panel._render_changed_files

        def _probe(files, error="") -> None:
            seen.append(QThread.currentThread())
            original(files, error)

        panel._render_changed_files = _probe

        get_status_service().request_scan("test:thread-affinity")
        pump_until(qapp, lambda: bool(seen), RELOAD_TIMEOUT_MS)

        assert seen, "the payload never reached the panel"
        assert (
            seen[0] == gui_thread
        ), "the changed-file tree was rebuilt outside the GUI thread"
        assert_alive(qapp, window)

    def test_a_reload_requested_during_a_running_reload_is_kept(self, qapp, git_window):
        """A status update arriving mid-reload schedules another reload."""
        window = git_window
        panel = _panel(window)

        pump_until(
            qapp,
            lambda: not panel._status_reload_running,
            RELOAD_TIMEOUT_MS,
        )

        panel._status_reload_running = True
        panel._status_reload_pending = False
        get_status_service().request_scan("test:pending")
        pump_until(
            qapp,
            lambda: panel._status_reload_pending,
            RELOAD_TIMEOUT_MS,
        )
        assert panel._status_reload_pending, "the pending reload was dropped"

        panel._status_reload_running = False
        panel._on_status_reload_finished()

        assert not panel._status_reload_pending, "the pending reload was dropped"
        assert panel._status_reload_running, "the pending reload never started"
        assert_alive(qapp, window)


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
