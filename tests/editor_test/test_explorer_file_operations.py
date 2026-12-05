"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Explorer file-operation safety tests: pasting a folder into itself must be refused instead of copying
forever, and renaming must stay inside the item's folder and never overwrite another file. Modal dialogs
are replaced by recorders (a mocked collection: only the dialogs are fake, file operations are real).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from editor.utils.explorer import api as explorer_api
from editor.utils.explorer.api import ExplorerAPI
from editor.utils.platform_support import rename_no_replace


class _RecordingConfirm:
    """Stand-in for ``ConfirmDialog`` that records its message and accepts."""

    messages: list[str] = []

    def __init__(self, parent=None, title="", message="", **_kwargs) -> None:
        _RecordingConfirm.messages.append(message)

    def exec(self) -> int:
        return 1


def _rename_dialog(answer: str):
    """Return a ``RenameDialog`` stand-in that answers *answer*."""

    class _Dialog:
        def __init__(self, *_args, **_kwargs) -> None:
            pass

        def get_name(self) -> str:
            return answer

    return _Dialog


@pytest.fixture
def dialogs(monkeypatch):
    """Replace the explorer's modal dialogs and collect error notifications."""
    _RecordingConfirm.messages = []
    errors: list[str] = []

    class _Manager:
        def add_error(self, title, message, source=""):
            errors.append(message)

    monkeypatch.setattr(explorer_api, "ConfirmDialog", _RecordingConfirm)
    monkeypatch.setattr(explorer_api, "get_notification_manager", lambda: _Manager())
    monkeypatch.setattr(ExplorerAPI, "_notify_vcs", staticmethod(lambda reason="": None))
    return errors


@pytest.fixture(autouse=True)
def empty_clipboard():
    """Start and end every test with an empty explorer clipboard."""
    ExplorerAPI._clipboard.clear()
    yield
    ExplorerAPI._clipboard.clear()


class TestPasteFolder:
    """Copying a folder into itself is refused."""

    def test_paste_into_itself_is_refused(self, qapp, tmp_path: Path, dialogs) -> None:
        """Pasting folder ``a`` into ``a`` creates nothing and reports an error."""
        folder = tmp_path / "a"
        (folder / "sub").mkdir(parents=True)
        (folder / "f.txt").write_text("x", encoding="utf-8")
        ExplorerAPI.copy_item(str(folder))

        assert ExplorerAPI.paste_item(None, str(folder)) is None
        assert sorted(p.name for p in folder.iterdir()) == ["f.txt", "sub"]
        assert dialogs and "into itself" in dialogs[0]

    def test_paste_into_a_sub_folder_is_refused(self, qapp, tmp_path: Path, dialogs) -> None:
        """Pasting folder ``a`` into ``a/sub`` creates nothing."""
        folder = tmp_path / "a"
        (folder / "sub").mkdir(parents=True)
        ExplorerAPI.copy_item(str(folder))

        assert ExplorerAPI.paste_item(None, str(folder / "sub")) is None
        assert list((folder / "sub").iterdir()) == []

    def test_paste_into_a_sibling_still_copies(self, qapp, tmp_path: Path, dialogs) -> None:
        """A normal folder copy keeps working."""
        folder = tmp_path / "a"
        folder.mkdir()
        (folder / "f.txt").write_text("x", encoding="utf-8")
        target = tmp_path / "b"
        target.mkdir()
        ExplorerAPI.copy_item(str(folder))

        result = ExplorerAPI.paste_item(None, str(target))

        assert result == str(target / "a")
        assert (target / "a" / "f.txt").read_text(encoding="utf-8") == "x"


class TestRename:
    """Renaming stays in place and never overwrites."""

    @pytest.mark.parametrize("answer", ["../escaped.txt", "sub/inner.txt", "..", "."])
    def test_names_that_leave_the_folder_are_refused(
        self, qapp, tmp_path: Path, dialogs, monkeypatch, answer: str
    ) -> None:
        """Separators and dot names are rejected and nothing moves."""
        folder = tmp_path / "work"
        (folder / "sub").mkdir(parents=True)
        original = folder / "f.txt"
        original.write_text("x", encoding="utf-8")
        monkeypatch.setattr(explorer_api, "RenameDialog", _rename_dialog(answer))

        assert ExplorerAPI.rename_item(None, str(original)) is None
        assert original.exists()
        assert not (tmp_path / "escaped.txt").exists()
        assert not (folder / "sub" / "inner.txt").exists()
        assert "not a valid name" in _RecordingConfirm.messages[-1]

    def test_existing_target_is_not_overwritten(self, qapp, tmp_path: Path, dialogs, monkeypatch) -> None:
        """Renaming onto an existing file keeps both files."""
        first = tmp_path / "a.txt"
        second = tmp_path / "b.txt"
        first.write_text("a", encoding="utf-8")
        second.write_text("b", encoding="utf-8")
        monkeypatch.setattr(explorer_api, "RenameDialog", _rename_dialog("b.txt"))

        assert ExplorerAPI.rename_item(None, str(first)) is None
        assert first.read_text(encoding="utf-8") == "a"
        assert second.read_text(encoding="utf-8") == "b"
        assert "already exists" in _RecordingConfirm.messages[-1]

    def test_plain_rename_still_works(self, qapp, tmp_path: Path, dialogs, monkeypatch) -> None:
        """A valid new name renames the file."""
        original = tmp_path / "a.txt"
        original.write_text("a", encoding="utf-8")
        monkeypatch.setattr(explorer_api, "RenameDialog", _rename_dialog("renamed.txt"))

        assert ExplorerAPI.rename_item(None, str(original)) == str(tmp_path / "renamed.txt")
        assert (tmp_path / "renamed.txt").read_text(encoding="utf-8") == "a"


class TestRenameNoReplace:
    """The low-level rename refuses to replace a file that appeared in the meantime."""

    def test_existing_target_raises_and_is_kept(self, tmp_path: Path) -> None:
        """An existing target raises ``FileExistsError`` and keeps its content."""
        source = tmp_path / "s.txt"
        target = tmp_path / "t.txt"
        source.write_text("s", encoding="utf-8")
        target.write_text("t", encoding="utf-8")

        with pytest.raises(FileExistsError):
            rename_no_replace(str(source), str(target))

        assert source.read_text(encoding="utf-8") == "s"
        assert target.read_text(encoding="utf-8") == "t"

    def test_atomic_primitive_refuses_a_racing_target(self, tmp_path: Path, monkeypatch) -> None:
        """Even when the existence pre-check misses a just-created target, nothing is overwritten."""
        from editor.utils import platform_support

        source = tmp_path / "s.txt"
        target = tmp_path / "t.txt"
        source.write_text("s", encoding="utf-8")
        target.write_text("t", encoding="utf-8")
        monkeypatch.setattr(platform_support.os.path, "lexists", lambda _path: False)

        with pytest.raises(FileExistsError):
            rename_no_replace(str(source), str(target))

        assert target.read_text(encoding="utf-8") == "t"
