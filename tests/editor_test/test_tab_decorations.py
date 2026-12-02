"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Tests for editor tab decorations and lifecycle: file-type icons from the explorer's icon provider,
the left-to-right order lock / icon / title / close / dirty dot, untruncated titles, and closing
tabs whose file or folder was deleted.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

pytestmark = [pytest.mark.unit, pytest.mark.regression]


def _tabs(parent, workspace: Path):
    """Create a DreamTabbedEditor rooted at *workspace*.

    Args:
        parent: Stand-in main window from the ``tab_editor_parent`` fixture.
        workspace: Directory used as the current directory.

    Returns:
        The tab widget.
    """
    from editor.Ironica.tab_editor import DreamTabbedEditor

    parent.currentDirectory = str(workspace)
    tabs = DreamTabbedEditor(parent)
    tabs.resize(1600, 200)
    return tabs


def _write(path: Path, text: str = "x = 1\n", read_only: bool = False) -> Path:
    """Create a file, optionally without write permission.

    Args:
        path: File to create.
        text: Content.
        read_only: Remove write permission bits when True.

    Returns:
        The path.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    if read_only:
        path.chmod(0o444)
    return path


def _same_image(a, b) -> bool:
    """Compare two icons by their rendered 16x16 image.

    Args:
        a: First icon.
        b: Second icon.

    Returns:
        True when both render identically.
    """
    return a.pixmap(16, 16).toImage() == b.pixmap(16, 16).toImage()


class TestTabIcons:
    """Tabs show the explorer's file-type icon."""

    def test_icon_comes_from_icon_provider(self, qapp, tab_editor_parent, tmp_path: Path) -> None:
        """A Python tab shows the same icon the Solution Explorer uses for .py files."""
        from PyQt6.QtCore import QFileInfo

        from editor.utils.explorer.icons import DreamStudioIconProvider

        tabs = _tabs(tab_editor_parent, tmp_path)
        path = _write(tmp_path / "startup.py")
        tabs.open_file_by_path(str(path))

        expected = DreamStudioIconProvider().icon(QFileInfo(str(path)))
        assert _same_image(tabs.tabBar().tab_icon(0), expected)

    @pytest.mark.parametrize("name", ["data.json", "README.md", "main.cpp", "CMakeLists.txt"])
    def test_each_file_type_gets_its_icon(self, qapp, tab_editor_parent, tmp_path: Path, name) -> None:
        """Different file types resolve to their provider icons (including name-based ones)."""
        from PyQt6.QtCore import QFileInfo

        from editor.utils.explorer.icons import DreamStudioIconProvider

        tabs = _tabs(tab_editor_parent, tmp_path)
        tabs.open_file_by_path(str(_write(tmp_path / name)))

        expected = DreamStudioIconProvider().icon(QFileInfo(name))
        assert _same_image(tabs.tabBar().tab_icon(0), expected)

    def test_untitled_editor_gets_generic_file_icon(self, qapp, tab_editor_parent, tmp_path: Path) -> None:
        """An untitled code buffer shows the generic file icon."""
        tabs = _tabs(tab_editor_parent, tmp_path)
        tabs.add_new_editor()

        assert not tabs.tabBar().tab_icon(0).isNull()

    def test_non_file_tab_has_no_icon(self, qapp, tab_editor_parent, tmp_path: Path) -> None:
        """Tool tabs (welcome page, settings, ...) are not given a file icon."""
        from PyQt6.QtWidgets import QLabel

        tabs = _tabs(tab_editor_parent, tmp_path)
        tabs.addTab(QLabel("tool"), "Tool")

        assert tabs.tabBar().tab_icon(0).isNull()


class TestTabLayout:
    """Decorations are laid out lock / icon / title / close / dot, and titles are not truncated."""

    def test_close_button_sits_left_of_dirty_dot_slot(self, qapp, tab_editor_parent, tmp_path: Path) -> None:
        """The close button ends before the reserved dirty-dot slot at the right edge."""
        tabs = _tabs(tab_editor_parent, tmp_path)
        tabs.open_file_by_path(str(_write(tmp_path / "a.py")))
        bar = tabs.tabBar()
        rect = bar.tabRect(0)
        close = bar._close_button_rect(rect)

        dot_slot_left = rect.x() + rect.width() - bar.RIGHT_PADDING - bar.DOT_SLOT
        assert close.x() + close.width() <= dot_slot_left
        assert close.x() > rect.x() + bar.LEFT_PADDING + bar.ICON_SIZE

    def test_read_only_tab_reserves_lock_space(self, qapp, tab_editor_parent, tmp_path: Path) -> None:
        """A read-only tab is wider by exactly the lock and its spacing."""
        tabs = _tabs(tab_editor_parent, tmp_path)
        tabs.open_file_by_path(str(_write(tmp_path / "same.py")))
        tabs.open_file_by_path(str(_write(tmp_path / "sub" / "same.py", read_only=True)))
        bar = tabs.tabBar()
        qapp.processEvents()

        assert 1 in bar._readonly_indices and 0 not in bar._readonly_indices
        assert bar.tabSizeHint(1).width() - bar.tabSizeHint(0).width() == bar.LOCK_WIDTH + bar.ITEM_SPACING

    def test_dirty_state_does_not_change_tab_width(self, qapp, tab_editor_parent, tmp_path: Path) -> None:
        """The dirty-dot slot is always reserved, so tabs do not jump when a file becomes dirty."""
        tabs = _tabs(tab_editor_parent, tmp_path)
        tabs.open_file_by_path(str(_write(tmp_path / "a.py")))
        bar = tabs.tabBar()
        before = bar.tabSizeHint(0).width()

        bar.mark_dirty(0, True)

        assert bar.tabSizeHint(0).width() == before

    @pytest.mark.parametrize("name", ["startup.py", "main.cpp", "config.json", "README.md", "ui_build.py"])
    def test_title_fits_without_elision(self, qapp, tab_editor_parent, tmp_path: Path, name: str) -> None:
        """The width reserved for the title is at least the title's fractional pixel width."""
        from PyQt6.QtGui import QFontMetricsF

        tabs = _tabs(tab_editor_parent, tmp_path)
        tabs.open_file_by_path(str(_write(tmp_path / name)))
        bar = tabs.tabBar()
        decorations = (
            bar.LEFT_PADDING
            + bar.ICON_SIZE
            + bar.ITEM_SPACING
            + bar.CLOSE_GAP
            + bar.CLOSE_SIZE
            + bar.DOT_SLOT
            + bar.RIGHT_PADDING
        )

        title_room = bar.tabSizeHint(0).width() - decorations
        assert title_room >= QFontMetricsF(bar.font()).horizontalAdvance(name)


class TestCloseTabsForDeletedPath:
    """Tabs of deleted files close automatically."""

    def test_deleted_file_tab_is_closed(self, qapp, tab_editor_parent, tmp_path: Path) -> None:
        """Deleting an open file closes only its tab."""
        tabs = _tabs(tab_editor_parent, tmp_path)
        keep = _write(tmp_path / "keep.py")
        gone = _write(tmp_path / "gone.py")
        tabs.open_file_by_path(str(keep))
        tabs.open_file_by_path(str(gone))
        gone.unlink()

        assert tabs.close_tabs_for_path(str(gone)) == 1
        assert tabs.count() == 1
        assert tabs.tab_file_path(0) == str(keep)
        assert tabs.resolve_key(str(gone)) not in tabs.opened_files

    def test_deleted_folder_closes_every_tab_inside(self, qapp, tab_editor_parent, tmp_path: Path) -> None:
        """Deleting a folder closes tabs of all files below it, but not of sibling folders."""
        tabs = _tabs(tab_editor_parent, tmp_path)
        inside = [_write(tmp_path / "pkg" / "a.py"), _write(tmp_path / "pkg" / "deep" / "b.py")]
        sibling = _write(tmp_path / "pkg2" / "c.py")
        for path in (*inside, sibling):
            tabs.open_file_by_path(str(path))

        assert tabs.close_tabs_for_path(str(tmp_path / "pkg")) == 2
        assert [tabs.tab_file_path(i) for i in range(tabs.count())] == [str(sibling)]

    def test_dirty_tab_closes_without_prompt(
        self, qapp, tab_editor_parent, tmp_path: Path, monkeypatch
    ) -> None:
        """The deletion was already confirmed, so no unsaved-changes dialog blocks the close."""
        from editor.widgets import QExitDialog

        def _fail(*_args, **_kwargs):
            raise AssertionError("no dialog expected")

        monkeypatch.setattr(QExitDialog.UnsavedChangesDialog, "exec", _fail)
        tabs = _tabs(tab_editor_parent, tmp_path)
        path = _write(tmp_path / "dirty.py")
        tabs.open_file_by_path(str(path))
        tabs.get_editor_for_path(str(path)).insertAt("edit ", 0, 0)

        assert tabs.close_tabs_for_path(str(path)) == 1
        assert tabs.count() == 0

    def test_unrelated_and_untitled_tabs_stay_open(self, qapp, tab_editor_parent, tmp_path: Path) -> None:
        """Untitled buffers and files with a shared name prefix are not closed."""
        tabs = _tabs(tab_editor_parent, tmp_path)
        tabs.add_new_editor()
        lookalike = _write(tmp_path / "pkg_extra" / "a.py")
        tabs.open_file_by_path(str(lookalike))

        assert tabs.close_tabs_for_path(str(tmp_path / "pkg")) == 0
        assert tabs.count() == 2


class TestExplorerAnnouncesDeletion:
    """The Solution Explorer reports deletions only when they really happened."""

    def test_successful_delete_emits_item_deleted(self, qapp, tmp_path: Path, monkeypatch) -> None:
        """A confirmed delete emits ``item_deleted`` with the absolute path."""
        from editor.utils.explorer import explorer as explorer_module

        target = _write(tmp_path / "gone.py")

        def _delete(_parent, path):
            os.remove(path)
            return True

        monkeypatch.setattr(explorer_module.ExplorerAPI, "delete_item", staticmethod(_delete))
        explorer = explorer_module.SolutionExplorer()
        seen: list[str] = []
        explorer.item_deleted.connect(seen.append)

        assert explorer._delete_path(str(target)) is True
        assert seen == [os.path.abspath(str(target))]
        explorer.deleteLater()

    def test_cancelled_delete_emits_nothing(self, qapp, tmp_path: Path, monkeypatch) -> None:
        """A cancelled or failed delete keeps the tabs open (no signal)."""
        from editor.utils.explorer import explorer as explorer_module

        target = _write(tmp_path / "kept.py")
        monkeypatch.setattr(
            explorer_module.ExplorerAPI, "delete_item", staticmethod(lambda _parent, _path: False)
        )
        explorer = explorer_module.SolutionExplorer()
        seen: list[str] = []
        explorer.item_deleted.connect(seen.append)

        assert explorer._delete_path(str(target)) is False
        assert seen == []
        assert target.exists()
        explorer.deleteLater()
