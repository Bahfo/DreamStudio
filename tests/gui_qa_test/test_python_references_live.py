"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Live Python Find References: the menu command searches the workspace through Jedi without
blocking the GUI thread and offers every usage in the navigation picker; a name with no usages
is reported by a notification that names it.
"""

import time
from pathlib import Path

import pytest
from PyQt6.QtCore import Qt

from harness import assert_alive, code_editor, pump

pytestmark = [pytest.mark.gui, pytest.mark.e2e]


def _open(qapp, window, workspace: Path, name: str, source: str):
    """Write *source* to *name*, open it, and return its CodeEditor.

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


def _wait(qapp, predicate, timeout: float = 15.0) -> bool:
    """Process events until *predicate* holds.

    Args:
        qapp: Live QApplication instance.
        predicate: Condition to wait for.
        timeout: Seconds to wait (Jedi may be cold).

    Returns:
        Whether the condition became true.
    """
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        pump(qapp, 30)
        if predicate():
            return True
    return predicate()


class TestPythonReferencesLive:
    """Find References for Python in the live IDE."""

    def test_usages_across_files_open_the_picker(self, qapp, qa_window, sample_tree):
        """``add`` from helpers.py is found in helpers.py and in a caller module."""
        window = qa_window
        _open(
            qapp,
            window,
            sample_tree,
            "uses_add.py",
            "from helpers import add\n\ntotal = add(1, 2)\n",
        )
        editor = _open(
            qapp, window, sample_tree, "helpers.py", (Path(sample_tree) / "helpers.py").read_text()
        )
        line = next(i for i in range(editor.lines()) if editor.text(i).startswith("def add"))
        editor.setCursorPosition(line, 5)

        window.set_find_usages()

        def picker_files():
            popup = getattr(editor, "_navigation_popup", None)
            if popup is None or not popup.isVisible():
                return set()
            model = popup.model
            return {
                Path(model.item(row).data(Qt.ItemDataRole.UserRole).file_path).name
                for row in range(model.rowCount())
            }

        assert _wait(qapp, lambda: {"helpers.py", "uses_add.py"} <= picker_files()), (
            f"picker did not list both files: {picker_files()}"
        )
        editor._navigation_popup.hide()
        assert_alive(qapp, window)

    def test_name_without_usages_is_reported(self, qapp, qa_window, sample_tree):
        """A keyword has no references; the notice names what was under the cursor."""
        from editor.utils.notifications.notification_manager import (
            get_notification_manager,
        )

        window = qa_window
        editor = _open(qapp, window, sample_tree, "lonely.py", "import os\n")
        editor.setCursorPosition(0, 1)
        manager = get_notification_manager()
        earlier = list(manager.get_all_notifications())  # NOTE: held so no id is reused
        seen = {id(note) for note in earlier}

        window.set_find_usages()

        def reported() -> bool:
            notes = [n for n in manager.get_all_notifications() if id(n) not in seen]
            return any(
                n.title == "Find References"
                and n.message == "No references found for 'import'."
                for n in notes
            )

        assert _wait(qapp, reported), "no notice for a symbol without references"
        assert_alive(qapp, window)

    def test_unused_function_is_reported(self, qapp, qa_window, sample_tree):
        """A function that is never called gets a notice instead of a silent no-op."""
        from editor.utils.notifications.notification_manager import (
            get_notification_manager,
        )

        window = qa_window
        editor = _open(
            qapp,
            window,
            sample_tree,
            "unused_probe.py",
            "def never_called_probe():\n    pass\n",
        )
        editor.setCursorPosition(0, 6)
        manager = get_notification_manager()
        earlier = list(manager.get_all_notifications())  # NOTE: held so no id is reused
        seen = {id(note) for note in earlier}

        window.set_find_usages()

        def reported() -> bool:
            notes = [n for n in manager.get_all_notifications() if id(n) not in seen]
            return any(
                n.title == "Find References"
                and n.message
                == "No usages found for 'never_called_probe' other than its definition."
                for n in notes
            )

        assert _wait(qapp, reported), "no notice for a function without usages"
        assert_alive(qapp, window)
