"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Spill-file privacy tests: large buffers sent to the analysis server are written to disk. The folder must
be private to the current user, and a symlink planted in place of a spill file must never be followed.
"""

from __future__ import annotations

import os
import stat
import sys
import tempfile
from pathlib import Path

import pytest

from editor.analysis import wire

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="blocked: POSIX permission bits")

_BIG = "x" * wire._SPILL_THRESHOLD_BYTES


@pytest.fixture(autouse=True)
def isolated_tempdir(tmp_path: Path, monkeypatch) -> Path:
    """Point the temp directory at *tmp_path* and forget any cached spill folder."""
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    monkeypatch.setattr(wire, "_private_dir", None)
    return tmp_path


def _expected_dir(tmp_path: Path) -> Path:
    return tmp_path / f"{wire.SPILL_DIR_NAME}-{os.getuid()}"


class TestSpillPrivacy:
    """Spilled sources stay private to the current user."""

    def test_spill_folder_is_private(self, isolated_tempdir: Path) -> None:
        """The folder is created with mode 0700 and owned by the current user."""
        folder = Path(wire.spill_dir())

        info = folder.lstat()
        assert folder == _expected_dir(isolated_tempdir)
        assert stat.S_IMODE(info.st_mode) == 0o700
        assert info.st_uid == os.getuid()

    def test_shared_folder_with_loose_permissions_is_not_used(self, isolated_tempdir: Path) -> None:
        """A pre-created folder that others can enter is ignored."""
        shared = _expected_dir(isolated_tempdir)
        shared.mkdir()
        shared.chmod(0o777)

        folder = Path(wire.spill_dir())

        assert folder != shared
        assert stat.S_IMODE(folder.lstat().st_mode) == 0o700

    def test_symlink_in_place_of_the_folder_is_not_used(self, isolated_tempdir: Path) -> None:
        """A symlink planted at the folder's name is ignored."""
        elsewhere = isolated_tempdir / "elsewhere"
        elsewhere.mkdir(mode=0o700)
        _expected_dir(isolated_tempdir).symlink_to(elsewhere)

        folder = Path(wire.spill_dir())

        assert folder != _expected_dir(isolated_tempdir)
        assert not folder.is_symlink()

    def test_planted_symlink_is_not_followed(self, isolated_tempdir: Path) -> None:
        """A symlink with the next spill file's name leaves its target untouched."""
        victim = isolated_tempdir / "victim.txt"
        victim.write_text("keep me", encoding="utf-8")
        folder = Path(wire.spill_dir())
        number = next(wire._spill_counter) + 1
        (folder / f"src-{os.getpid()}-{number}.txt").symlink_to(victim)

        packed, spilled = wire.spill_large_strings(("analysis", 1, _BIG))

        assert victim.read_text(encoding="utf-8") == "keep me"
        assert spilled == [] and packed[2] == _BIG, "the source must be sent inline instead"

    def test_spilled_source_round_trips_with_private_mode(self) -> None:
        """A spilled file is readable only by its owner and resolves to the original text."""
        packed, spilled = wire.spill_large_strings(("analysis", 1, _BIG))

        assert len(spilled) == 1
        assert stat.S_IMODE(os.stat(spilled[0]).st_mode) == 0o600
        assert wire.resolve_spills(packed) == ("analysis", 1, _BIG)
        wire.discard_spills(spilled)
        assert not os.path.exists(spilled[0])
