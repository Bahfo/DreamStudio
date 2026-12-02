"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Live end-to-end test: deleting a file or folder from the Solution Explorer closes its open tabs.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from harness import pump

pytestmark = [pytest.mark.gui, pytest.mark.e2e]


@pytest.fixture
def confirm_deletes(monkeypatch):
    """Accept the explorer's delete confirmation dialog without user interaction."""
    from editor.widgets.QExitDialog import ConfirmDialog

    monkeypatch.setattr(ConfirmDialog, "exec", lambda self: ConfirmDialog.DialogCode.Accepted)


class TestExplorerDeleteClosesTabs:
    """Real window, real explorer delete action, real tab editor."""

    def test_deleting_open_file_closes_its_tab(
        self, qapp, qa_window, sample_tree: Path, confirm_deletes, monkeypatch
    ) -> None:
        """The tab of a file deleted through the explorer is closed; other tabs stay."""
        tabs = qa_window.hero_window._text_editor_center.tabs
        explorer = qa_window.hero_window._solution_explorer
        victim = sample_tree / "notes.txt"
        keeper = sample_tree / "main.py"
        tabs.open_file_by_path(str(keeper))
        tabs.open_file_by_path(str(victim))
        pump(qapp, 50)
        assert tabs.count() == 2

        monkeypatch.setattr(explorer, "_selected_path", lambda: str(victim))
        explorer._menu_delete()
        pump(qapp, 100)

        assert not victim.exists()
        assert tabs.count() == 1
        assert tabs.tab_file_path(0) == str(keeper)

    def test_deleting_folder_closes_tabs_inside_it(
        self, qapp, qa_window, sample_tree: Path, confirm_deletes, monkeypatch
    ) -> None:
        """The toolbar delete of a folder closes every tab of a file inside that folder."""
        tabs = qa_window.hero_window._text_editor_center.tabs
        explorer = qa_window.hero_window._solution_explorer
        folder = sample_tree / "to_remove"
        (folder / "inner").mkdir(parents=True)
        first = folder / "a.py"
        second = folder / "inner" / "b.py"
        first.write_text("a = 1\n")
        second.write_text("b = 2\n")
        tabs.open_file_by_path(str(first))
        tabs.open_file_by_path(str(second))
        pump(qapp, 50)
        before = tabs.count()

        monkeypatch.setattr(explorer, "_selected_path", lambda: str(folder))
        explorer._toolbar_delete_item()
        pump(qapp, 100)

        assert not folder.exists()
        assert tabs.count() == before - 2
