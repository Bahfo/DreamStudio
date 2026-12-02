"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Regression tests: saving a document must preserve its on-disk format (line endings, UTF-8 BOM and
encoding) and must write atomically without breaking symlinks, hard links or permissions.
"""

from __future__ import annotations

import os
import stat
import sys
from pathlib import Path

import pytest

pytestmark = [pytest.mark.unit, pytest.mark.regression]


def _load_and_save(path: Path):
    """Load *path* into a fresh CodeEditor and save it without editing.

    Args:
        path: File to round-trip.

    Returns:
        The editor that performed the round trip.
    """
    from editor.Ironica.code_editor import CodeEditor

    editor = CodeEditor(None)
    editor.load_from_file(str(path))
    assert editor.save() is True
    return editor


class TestDecodeDocument:
    """Pure-logic tests for the document codec."""

    @pytest.mark.parametrize(
        ("raw", "eol"),
        [
            (b"a\nb\n", "\n"),
            (b"a\r\nb\r\n", "\r\n"),
            (b"a\rb\r", "\r"),
            (b"a\r\nb\r\nc\n", "\r\n"),
            (b"single line", "\n"),
        ],
    )
    def test_decode_detects_dominant_eol(self, raw: bytes, eol: str) -> None:
        """The dominant line ending is detected and line endings are not translated."""
        from editor.Ironica.document_io import decode_document

        text, fmt = decode_document(raw)

        assert fmt.eol == eol
        assert text.encode("utf-8") == raw

    def test_decode_bom_is_stripped_and_remembered(self) -> None:
        """A UTF-8 BOM is removed from the text but recorded in the format."""
        from editor.Ironica.document_io import decode_document

        text, fmt = decode_document(b"\xef\xbb\xbfx = 1\n")

        assert text == "x = 1\n"
        assert fmt.has_bom is True

    def test_decode_invalid_bytes_never_raise_and_are_flagged_lossy(self) -> None:
        """Undecodable bytes fall back to replacement characters and mark the format lossy."""
        from editor.Ironica import document_io

        original = document_io._platform_encoding
        document_io._platform_encoding = lambda: "utf-8"
        try:
            text, fmt = document_io.decode_document(b"print('\xff\xfe')")
        finally:
            document_io._platform_encoding = original

        assert "�" in text
        assert fmt.lossy is True

    def test_encode_falls_back_to_utf8_when_codec_cannot_represent_text(self) -> None:
        """Text that does not fit the original codec is encoded as UTF-8 instead of failing."""
        from editor.Ironica.document_io import DocumentFormat, encode_document

        data, used = encode_document("snowman ☃\n", DocumentFormat(encoding="latin-1"))

        assert used.encoding == "utf-8"
        assert data == "snowman ☃\n".encode()


class TestCodeEditorRoundTrip:
    """A load followed by a save must leave the file byte-identical."""

    @pytest.mark.parametrize(
        ("name", "raw"),
        [
            ("crlf.py", b"a = 1\r\nb = 2\r\n"),
            ("lf.py", b"a = 1\nb = 2\n"),
            ("cr.txt", b"line1\rline2\r"),
            ("mixed.txt", b"a\nb\r\nc\rd"),
            ("bom_crlf.py", b"\xef\xbb\xbfx = 1\r\n"),
            ("bom_lf.py", b"\xef\xbb\xbfx = 1\n"),
            ("unicode.py", "s = 'é中\U0001f600'\r\n".encode("utf-8")),
        ],
    )
    def test_unedited_save_is_byte_identical(self, qapp, tmp_path: Path, name: str, raw: bytes) -> None:
        """Saving without edits keeps every byte, including CRLF/CR endings and the BOM."""
        path = tmp_path / name
        path.write_bytes(raw)

        _load_and_save(path)

        assert path.read_bytes() == raw

    def test_new_lines_follow_file_eol(self, qapp, tmp_path: Path) -> None:
        """A line typed into a CRLF file is terminated with CRLF, not the platform default."""
        from PyQt6.Qsci import QsciScintilla

        from editor.Ironica.code_editor import CodeEditor

        path = tmp_path / "crlf.py"
        path.write_bytes(b"a = 1\r\nb = 2\r\n")
        editor = CodeEditor(None)
        editor.load_from_file(str(path))

        assert editor.eolMode() == QsciScintilla.EolMode.EolWindows
        editor.setCursorPosition(1, 5)
        editor.SendScintilla(QsciScintilla.SCI_NEWLINE)
        editor.insert("c = 3")
        assert editor.save() is True

        assert path.read_bytes() == b"a = 1\r\nb = 2\r\nc = 3\r\n"

    def test_bom_survives_edit(self, qapp, tmp_path: Path) -> None:
        """An edited BOM file is still written with its BOM."""
        from editor.Ironica.code_editor import CodeEditor

        path = tmp_path / "bom.py"
        path.write_bytes(b"\xef\xbb\xbfx = 1\n")
        editor = CodeEditor(None)
        editor.load_from_file(str(path))
        editor.insertAt("# c\n", 0, 0)
        assert editor.save() is True

        assert path.read_bytes() == b"\xef\xbb\xbf# c\nx = 1\n"

    def test_platform_encoded_file_keeps_its_encoding(self, qapp, tmp_path: Path, monkeypatch) -> None:
        """A file decoded with the platform encoding is written back with that encoding."""
        from editor.Ironica import document_io

        monkeypatch.setattr(document_io, "_platform_encoding", lambda: "latin-1")
        raw = "café = 1\n".encode("latin-1")
        path = tmp_path / "legacy.py"
        path.write_bytes(raw)

        editor = _load_and_save(path)

        assert editor.document_format.encoding == "latin-1"
        assert path.read_bytes() == raw


@pytest.mark.skipif(sys.platform == "win32", reason="blocked: POSIX links and permission bits")
class TestAtomicSave:
    """Atomic writes must not change the identity of the saved file."""

    def test_save_through_symlink_keeps_the_link(self, qapp, tmp_path: Path) -> None:
        """Saving via a symlink updates the target and leaves the link in place."""
        target = tmp_path / "target.py"
        target.write_bytes(b"x = 1\r\n")
        link = tmp_path / "link.py"
        link.symlink_to(target.name)

        _load_and_save(link)

        assert link.is_symlink()
        assert target.read_bytes() == b"x = 1\r\n"

    def test_save_keeps_hard_links_connected(self, qapp, tmp_path: Path) -> None:
        """A hard-linked file is written in place so every link sees the new content."""
        from editor.Ironica.code_editor import CodeEditor

        first = tmp_path / "first.py"
        first.write_bytes(b"x = 1\n")
        second = tmp_path / "second.py"
        os.link(first, second)

        editor = CodeEditor(None)
        editor.load_from_file(str(first))
        editor.insertAt("y = 2\n", 1, 0)
        assert editor.save() is True

        assert second.read_bytes() == b"x = 1\ny = 2\n"
        assert os.stat(first).st_ino == os.stat(second).st_ino

    def test_save_preserves_permission_bits(self, qapp, tmp_path: Path) -> None:
        """The executable bit (and other mode bits) survive an atomic save."""
        path = tmp_path / "tool.sh"
        path.write_bytes(b"#!/bin/sh\necho hi\n")
        path.chmod(0o750)

        _load_and_save(path)

        assert stat.S_IMODE(path.stat().st_mode) == 0o750

    def test_save_leaves_no_temporary_files(self, qapp, tmp_path: Path) -> None:
        """The temporary file used for the atomic swap is never left behind."""
        path = tmp_path / "clean.py"
        path.write_bytes(b"x = 1\n")

        _load_and_save(path)

        assert sorted(p.name for p in tmp_path.iterdir()) == ["clean.py"]

    def test_failed_write_keeps_original_content(self, qapp, tmp_path: Path, monkeypatch) -> None:
        """When the swap fails, the original file is untouched and save reports failure."""
        from editor.Ironica import document_io
        from editor.Ironica.code_editor import CodeEditor

        path = tmp_path / "keep.py"
        path.write_bytes(b"original\n")
        editor = CodeEditor(None)
        editor.load_from_file(str(path))
        editor.insertAt("changed ", 0, 0)

        def _fail(*_args, **_kwargs):
            raise OSError("disk full")

        monkeypatch.setattr(document_io.os, "replace", _fail)

        assert editor.save() is False
        assert path.read_bytes() == b"original\n"
        assert sorted(p.name for p in tmp_path.iterdir()) == ["keep.py"]


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
