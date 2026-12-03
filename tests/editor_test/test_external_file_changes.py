"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Tests that open editors follow changes another program makes to their files on disk.
"""

from __future__ import annotations

import os
import time
from pathlib import Path

import pytest
from PyQt6.QtWidgets import QDialog


def _pump(qapp, until, timeout: float = 3.0) -> bool:
    """Process events until *until()* is true or *timeout* seconds pass."""
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        qapp.processEvents()
        if until():
            return True
        time.sleep(0.01)
    qapp.processEvents()
    return until()


def _write_externally(path: Path, text: str) -> None:
    """Write *text* the way another editor would, with a distinct modification time."""
    path.write_text(text, encoding="utf-8")
    stamp = time.time() + 2
    os.utime(path, (stamp, stamp))


@pytest.fixture
def open_editor(qapp, tmp_path):
    """Return a factory that opens a file in a real ``CodeEditor``."""
    from editor.Ironica.code_editor import CodeEditor

    editors = []

    def make(text: str = "alpha\nbeta\n", name: str = "doc.txt"):
        path = tmp_path / name
        path.write_text(text, encoding="utf-8")
        editor = CodeEditor()
        editor.load_from_file(str(path))
        editors.append(editor)
        qapp.processEvents()
        return editor, path

    yield make
    for editor in editors:
        editor.deleteLater()
    qapp.processEvents()


class TestCleanBufferReloads:
    """Buffers without unsaved edits follow the file on disk."""

    def test_external_write_reloads_the_buffer(self, qapp, open_editor):
        """Saving the file from another program updates the open editor."""
        editor, path = open_editor()

        _write_externally(path, "alpha\nchanged elsewhere\n")

        assert _pump(qapp, lambda: editor.text() == "alpha\nchanged elsewhere\n")
        assert editor.is_dirty() is False

    def test_rename_based_save_reloads_and_keeps_watching(self, qapp, open_editor):
        """Atomic write-temp-then-rename saves are followed, including later ones."""
        editor, path = open_editor()

        for revision in ("first rename\n", "second rename\n"):
            temp = path.with_suffix(".tmp")
            temp.write_text(revision, encoding="utf-8")
            os.replace(temp, path)
            assert _pump(qapp, lambda r=revision: editor.text() == r)

    def test_reload_keeps_the_cursor_line(self, qapp, open_editor):
        """The caret stays where it was when the file still has that line."""
        editor, path = open_editor("one\ntwo\nthree\n")
        editor.setCursorPosition(2, 2)

        _write_externally(path, "one\ntwo\nTHREE!\n")

        assert _pump(qapp, lambda: "THREE!" in editor.text())
        assert editor.getCursorPosition() == (2, 2)

    def test_reload_is_one_undo_step(self, qapp, open_editor):
        """Undo after an external reload restores the previous text."""
        editor, path = open_editor("before\n")

        _write_externally(path, "after\n")
        assert _pump(qapp, lambda: editor.text() == "after\n")
        editor.undo()

        assert editor.text() == "before\n"


class TestOwnSavesAreIgnored:
    """The editor's own writes never trigger a reload."""

    def test_saving_does_not_reload(self, qapp, open_editor, monkeypatch):
        """A save by this editor is recognised by its disk signature."""
        editor, _path = open_editor()
        reloads = []
        monkeypatch.setattr(editor, "reload_from_disk", lambda: reloads.append(1))
        editor.insert("edit ")
        assert editor.save()

        _pump(qapp, lambda: False, timeout=0.8)

        assert reloads == []


class TestUnsavedEditsAreProtected:
    """A buffer with unsaved edits is only replaced after the user agrees."""

    @staticmethod
    def _answer(monkeypatch, code) -> list:
        """Make the reload prompt return *code* and record that it was shown."""
        from editor.widgets import QExitDialog

        shown = []

        def fake_exec(dialog):
            shown.append(dialog)
            return code

        monkeypatch.setattr(QExitDialog.ConfirmDialog, "exec", fake_exec)
        return shown

    def test_keep_mine_leaves_the_buffer_untouched(self, qapp, open_editor, monkeypatch):
        """Declining the prompt keeps local edits and does not ask again."""
        editor, path = open_editor()
        shown = self._answer(monkeypatch, QDialog.DialogCode.Rejected)
        editor.insert("local ")

        _write_externally(path, "remote\n")
        assert _pump(qapp, lambda: len(shown) == 1)
        editor.handle_external_change()

        assert "local " in editor.text()
        assert "remote" not in editor.text()
        assert editor.is_dirty() is True
        assert len(shown) == 1

    def test_reload_replaces_local_edits(self, qapp, open_editor, monkeypatch):
        """Accepting the prompt loads the disk version and clears the dirty flag."""
        editor, path = open_editor()
        self._answer(monkeypatch, QDialog.DialogCode.Accepted)
        editor.insert("local ")

        _write_externally(path, "remote\n")

        assert _pump(qapp, lambda: editor.text() == "remote\n")
        assert editor.is_dirty() is False


class TestDeletedFiles:
    """Deleting a file from disk marks its tab instead of closing it."""

    def test_deleted_file_is_flagged_and_buffer_kept(self, qapp, open_editor):
        """The editor reports deletion once the file stays missing."""
        editor, path = open_editor("keep me\n")

        path.unlink()

        assert _pump(qapp, editor.is_file_deleted, timeout=5.0)
        assert editor.text() == "keep me\n"

    def test_recreated_file_clears_the_flag(self, qapp, open_editor):
        """A file restored by another program is shown normally again."""
        editor, path = open_editor("first\n")
        path.unlink()
        assert _pump(qapp, editor.is_file_deleted, timeout=5.0)

        path.write_text("restored\n", encoding="utf-8")

        assert _pump(qapp, lambda: not editor.is_file_deleted(), timeout=5.0)
        assert _pump(qapp, lambda: editor.text() == "restored\n")

    def test_saving_a_deleted_file_recreates_it(self, qapp, open_editor):
        """Saving writes the buffer back and removes the deleted mark."""
        editor, path = open_editor("data\n")
        path.unlink()
        assert _pump(qapp, editor.is_file_deleted, timeout=5.0)

        assert editor.save()

        assert editor.is_file_deleted() is False
        assert path.read_text(encoding="utf-8") == "data\n"


class TestDeletedTabPainting:
    """The tab of a deleted file is painted struck out in the deleted colour."""

    @staticmethod
    def _tabs(qapp, editor):
        """Host *editor* in a tab widget using the IDE tab bar."""
        from PyQt6.QtWidgets import QTabWidget

        from editor.widgets.QDreamTabEditor import DreamStudioIDETabBar

        tabs = QTabWidget()
        bar = DreamStudioIDETabBar(tabs)
        tabs.setTabBar(bar)
        tabs.addTab(editor, "doc.txt")
        tabs.resize(400, 200)
        tabs.show()
        qapp.processEvents()
        return tabs, bar

    @staticmethod
    def _deleted_pixels(bar) -> int:
        """Count clearly red tab-bar pixels (antialiased title and strike-out line)."""
        from PyQt6.QtGui import QColor

        image = bar.grab().toImage()
        count = 0
        for x in range(image.width()):
            for y in range(image.height()):
                color = QColor(image.pixel(x, y))
                if color.red() > color.green() + 60 and color.red() > color.blue() + 60:
                    count += 1
        return count

    def test_tab_reports_and_paints_deletion(self, qapp, open_editor):
        """The tab bar sees the flag and paints the struck-out title in red."""
        editor, path = open_editor()
        tabs, bar = self._tabs(qapp, editor)
        assert bar.is_tab_file_deleted(0) is False
        baseline = self._deleted_pixels(bar)

        path.unlink()
        assert _pump(qapp, editor.is_file_deleted, timeout=5.0)

        assert bar.is_tab_file_deleted(0) is True
        assert self._deleted_pixels(bar) > baseline + 20
        tabs.hide()

    def test_restored_tab_paints_normally(self, qapp, open_editor):
        """Once the file exists again the red strike-out disappears."""
        editor, path = open_editor()
        tabs, bar = self._tabs(qapp, editor)
        baseline = self._deleted_pixels(bar)
        path.unlink()
        assert _pump(qapp, editor.is_file_deleted, timeout=5.0)

        assert editor.save()
        qapp.processEvents()

        assert self._deleted_pixels(bar) == baseline
        tabs.hide()
