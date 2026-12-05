"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Native ELF inspector hardening tests: the shared library is compiled from source into a temporary
folder and driven through the real ctypes binding with crafted ELF files whose offsets and sizes lie
about the file, so a regression in the bounds checks shows up as a wrong result or a crash.
"""

from __future__ import annotations

import shutil
import struct
import subprocess
import sys
from pathlib import Path

import pytest

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
_SOURCES = {
    "lib": _PROJECT_ROOT / "lib",
    "hex-editor": _PROJECT_ROOT / "hex-editor",
}
_MAX_NAME_LENGTH = 4096


def _compiler() -> str | None:
    """Return the first available C++ compiler driver, or ``None``."""
    for name in ("c++", "g++", "clang++"):
        found = shutil.which(name)
        if found:
            return found
    return None


def _build_library(source_root: Path, out_dir: Path) -> Path:
    """Compile the inspector found under *source_root* into *out_dir*.

    Args:
        source_root: Folder holding ``include/`` and ``src/inspector.cpp``.
        out_dir: Folder receiving the shared library.

    Returns:
        Path of the built shared library.
    """
    compiler = _compiler()
    if compiler is None:
        pytest.skip("blocked: no C++ compiler available to build the inspector")
    library = out_dir / "libinspector.so"
    subprocess.run(
        [
            compiler,
            "-shared",
            "-fPIC",
            "-std=c++17",
            "-O1",
            "-I",
            str(source_root / "include"),
            str(source_root / "src" / "inspector.cpp"),
            "-o",
            str(library),
        ],
        check=True,
        capture_output=True,
        timeout=120,
    )
    return library


def _elf64(section_offset: int, section_size: int, name_offset: int = 0, payload: int = 10_000) -> bytes:
    """Build a little-endian ELF64 whose only section is also its own string table.

    Args:
        section_offset: ``sh_offset`` of the string table.
        section_size: ``sh_size`` of the string table.
        name_offset: ``sh_name`` of the section.
        payload: Number of ``A`` bytes appended after the headers.

    Returns:
        The file contents.
    """
    header = bytearray(64)
    header[0:4] = b"\x7fELF"
    header[4] = 2
    header[5] = 1
    header[6] = 1
    struct.pack_into("<HH", header, 16, 2, 0x3E)
    struct.pack_into("<Q", header, 40, 64)
    struct.pack_into("<HHH", header, 58, 64, 1, 0)
    section = bytearray(64)
    struct.pack_into("<II", section, 0, name_offset, 3)
    struct.pack_into("<Q", section, 24, section_offset)
    struct.pack_into("<Q", section, 32, section_size)
    return bytes(header + section + b"A" * payload)


@pytest.fixture(params=sorted(_SOURCES))
def inspector(request, tmp_path: Path, monkeypatch):
    """Return a binding ``Inspector`` backed by a freshly compiled copy of the native source."""
    if sys.platform == "win32":
        pytest.skip("blocked: the test builds a POSIX shared library")
    from editor.Ironica.inspector import binding

    library = _build_library(_SOURCES[request.param], tmp_path)
    monkeypatch.setattr(binding, "_find_library", lambda: library)
    return binding.Inspector()


class TestInspectorMalformedElf:
    """Offsets and sizes taken from the file never let the reader leave its buffers."""

    def test_wrapping_string_table_size_returns_bounded_name(self, inspector, tmp_path: Path) -> None:
        """A 2^64-1 string-table size no longer wraps the allocation size to zero."""
        target = tmp_path / "wrap.elf"
        target.write_bytes(_elf64(section_offset=128, section_size=0xFFFFFFFFFFFFFFFF))

        header, sections, error = inspector.inspect(str(target))

        assert error == ""
        assert header is not None and len(sections) == 1
        assert sections[0].name == "A" * _MAX_NAME_LENGTH

    def test_string_table_beyond_end_of_file_has_no_name(self, inspector, tmp_path: Path) -> None:
        """A string table starting past the end of the file yields no name."""
        target = tmp_path / "beyond.elf"
        target.write_bytes(_elf64(section_offset=1 << 40, section_size=64, payload=16))

        _header, sections, _error = inspector.inspect(str(target))

        assert [section.name for section in sections] == [""]

    def test_name_offset_overflowing_the_file_has_no_name(self, inspector, tmp_path: Path) -> None:
        """``sh_offset + sh_name`` that points past the end of the file yields no name."""
        target = tmp_path / "overflow.elf"
        target.write_bytes(
            _elf64(section_offset=128, section_size=0xFFFFFFFFFFFFFFFF, name_offset=0xFFFFFFF0, payload=16)
        )

        _header, sections, _error = inspector.inspect(str(target))

        assert [section.name for section in sections] == [""]

    def test_section_headers_beyond_end_of_file_are_skipped(self, inspector, tmp_path: Path) -> None:
        """A section-header table placed past the end of the file produces no sections."""
        data = bytearray(_elf64(section_offset=128, section_size=16, payload=16))
        struct.pack_into("<Q", data, 40, 0xFFFFFFFFFFFFFF00)
        target = tmp_path / "shoff.elf"
        target.write_bytes(bytes(data))

        header, sections, _error = inspector.inspect(str(target))

        assert header is not None
        assert sections == []

    def test_real_shared_library_sections_keep_their_names(self, inspector, tmp_path: Path) -> None:
        """A well-formed ELF (the compiled inspector itself) still reports its section names."""
        library = next(tmp_path.glob("libinspector.so"))

        _header, sections, error = inspector.inspect(str(library))

        names = {section.name for section in sections}
        assert error == ""
        assert {".text", ".shstrtab"} <= names


def test_inspector_sources_are_identical() -> None:
    """``lib/`` and ``hex-editor/`` ship the same inspector, so a fix cannot land in only one copy."""
    for relative in ("src/inspector.cpp", "include/inspector.hpp"):
        first = (_SOURCES["lib"] / relative).read_bytes()
        second = (_SOURCES["hex-editor"] / relative).read_bytes()
        assert first == second, f"{relative} differs between lib/ and hex-editor/"
